"""Redsys success callback: only a notification signed for this request's order,
with an authorised response, pays it; a wrong signature learns nothing."""

import base64
import json
import logging
from unittest import mock

import pytest
from django.apps import apps
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.crypto import constant_time_compare

from codenerix_payments import models
from codenerix_payments.models import (
    PaymentAnswer,
    PaymentError,
    PaymentRequest,
    redsys_signature,
)

ABSENT = object()


def _params(pr: PaymentRequest, **fields: object) -> dict:
    # A notification as Redsys sends it for this request; ABSENT drops a field
    params = {
        "Ds_Order": pr.order_ref,
        "Ds_Amount": str(int(pr.total * 100)),
        "Ds_Response": "0000",
        "Ds_AuthorisationCode": "123456",
    }
    params.update(fields)
    return {k: v for k, v in params.items() if v is not ABSENT}


def _b64(params: dict) -> str:
    return base64.b64encode(json.dumps(params).encode()).decode()


def _sign(pr: PaymentRequest, params: dict) -> str:
    # What the server computes with the merchant key (the test's random one)
    key = base64.b64decode(settings.PAYMENTS[pr.platform]["auth_key"])
    return redsys_signature(key, params.get("Ds_Order", ""), _b64(params), recode=True)


def _post(
    pr: PaymentRequest, params: dict, signature: str, version: str = "HMAC_SHA256_V1"
) -> dict:
    # Anonymous, without a CSRF token, as the gateway calls it
    client = Client(enforce_csrf_checks=True)
    url = reverse("payment_url", kwargs={"locator": pr.locator, "action": "success"})
    response = client.post(
        url,
        {
            "Ds_SignatureVersion": version,
            "Ds_MerchantParameters": _b64(params),
            "Ds_Signature": signature,
        },
    )
    assert response.status_code == 200
    return {"body": response.content.decode(), "json": response.json()}


def _notify(pr: PaymentRequest, signed_for: PaymentRequest | None = None, **fields: object) -> dict:
    # A correctly signed notification, built for signed_for (default: pr)
    params = _params(signed_for or pr, **fields)
    return _post(pr, params, _sign(pr, params))


def _paid(pr: PaymentRequest) -> bool:
    pr.refresh_from_db()
    return pr.is_paid()


def _refused(pr: PaymentRequest, answer: dict) -> None:
    # A refusal says KO, leaves no reference on any answer and does not pay
    assert answer["json"]["result"] == "KO"
    assert not pr.paymentanswers.exclude(ref__isnull=True).exclude(ref="").exists()
    assert not _paid(pr)


def _stored_text() -> str:
    return "\n".join(f"{pa.error_txt} {pa.answer}" for pa in PaymentAnswer.objects.all())


@pytest.fixture
def pr(make_request) -> PaymentRequest:
    return make_request(total="10")


def test_wrong_signature_gets_no_signature_back(pr, caplog) -> None:
    expected = _sign(pr, _params(pr))
    with caplog.at_level(logging.DEBUG):
        answer = _post(pr, _params(pr), "wrong")
    assert answer["json"]["error"] == 9
    assert answer["json"]["errortxt"] == "Invalid signature"
    assert expected not in answer["body"]
    assert expected not in _stored_text()
    assert all(expected not in r.getMessage() for r in caplog.records)
    assert not _paid(pr)


def test_only_the_expected_signature_is_accepted(pr) -> None:
    expected = _sign(pr, _params(pr))
    assert _post(pr, _params(pr), "wrong")["json"]["error"] == 9
    assert not _paid(pr)

    assert _post(pr, _params(pr), expected)["json"] == {"result": "OK"}
    assert _paid(pr)

    # Once paid, a later callback is refused whatever it carries
    again = _post(pr, _params(pr), "wrong")
    assert "result" not in again["json"]
    assert again["json"]["error"]
    assert expected not in again["body"]


def test_notification_for_another_request_is_refused(make_request) -> None:
    first = make_request(total="10")
    second = make_request(total="10")
    answer = _notify(second, signed_for=first)
    assert answer["json"]["error"] == 3
    assert answer["json"]["errortxt"] == "Order doesn't match the payment request"
    _refused(second, answer)
    # The same notification pays the request it was made for
    assert _notify(first)["json"] == {"result": "OK"}
    assert _paid(first)


@pytest.mark.parametrize(
    "order",
    [
        pytest.param(lambda o: o[:-1], id="prefix"),
        pytest.param(lambda o: o + "A", id="one-more"),
        pytest.param(lambda o: " " + o, id="space"),
        pytest.param(lambda o: o.lower(), id="lower-case"),
        pytest.param(lambda o: ABSENT, id="absent"),
    ],
)
def test_near_miss_order_is_refused(pr, order) -> None:
    answer = _notify(pr, Ds_Order=order(pr.order_ref))
    assert answer["json"]["error"] == 3
    _refused(pr, answer)


@pytest.mark.parametrize("response", ["0000", "0050", "0099"])
def test_authorised_response_pays(pr, response: str) -> None:
    assert _notify(pr, Ds_Response=response)["json"] == {"result": "OK"}
    assert _paid(pr)


@pytest.mark.parametrize("response", ["0100", "0190", "0400", "0900", "9915"])
def test_denied_response_is_refused(pr, response: str) -> None:
    answer = _notify(pr, Ds_Response=response)
    assert answer["json"]["error"] == 4
    assert answer["json"]["errorcode"] == response
    _refused(pr, answer)


@pytest.mark.parametrize(
    "response",
    [
        ABSENT,
        None,
        "",
        0,
        "0",
        "99",
        " 0000",
        "0000 ",
        "0000\n",
        "+000",
        "-001",
        "00a0",
        chr(0xFF10) * 4,  # full-width digits
    ],
)
def test_malformed_response_is_refused(pr, response) -> None:
    answer = _notify(pr, Ds_Response=response)
    assert answer["json"]["error"] == 3
    assert (
        answer["json"]["errortxt"]
        == "Missing or invalid response code in your confirmation request"
    )
    _refused(pr, answer)


def test_other_amount_is_refused(pr) -> None:
    # Signed for this request's own order and authorised, but another amount
    answer = _notify(pr, Ds_Amount=str(int(pr.total * 100) + 100))
    assert answer["json"]["error"] == 3
    _refused(pr, answer)


def test_authorised_without_authorisation_code(pr) -> None:
    # The field is optional for Redsys: the missing-code error, not a crash
    answer = _notify(pr, Ds_AuthorisationCode=ABSENT)
    assert answer["json"]["error"] == 3
    assert answer["json"]["errortxt"] == "Missing authorisation code in your confirmation request"
    _refused(pr, answer)


def test_signature_is_compared_in_constant_time(pr) -> None:
    params = _params(pr)
    expected = _sign(pr, params)
    with mock.patch.object(models, "constant_time_compare", wraps=constant_time_compare) as compare:
        assert _post(pr, params, expected)["json"] == {"result": "OK"}
    compare.assert_called_once_with(expected, expected)


def test_non_ascii_signature_is_a_wrong_signature(pr) -> None:
    answer = _post(pr, _params(pr), chr(0xF1) + _sign(pr, _params(pr))[1:])
    assert answer["json"]["error"] == 9
    assert not _paid(pr)


def _windows(value: str, size: int = 12) -> set[str]:
    # Any 12 characters of the value in a row count as a leak
    return {value[i : i + size] for i in range(len(value) - size + 1)}


def _everything_stored() -> str:
    # Every field of every row of every installed model
    parts = []
    for model in apps.get_models():
        for row in model._default_manager.all():
            parts.extend(str(getattr(row, f.attname)) for f in model._meta.concrete_fields)
    return "\n".join(parts)


@pytest.mark.parametrize(
    "near",
    [
        pytest.param(lambda s: s[:-1] + ("A" if s[-1] != "A" else "B"), id="last-changed"),
        pytest.param(lambda s: s[:6], id="first-6"),
        pytest.param(lambda s: s[:-1], id="prefix"),
        pytest.param(lambda s: s + "A", id="one-more"),
    ],
)
def test_near_miss_signature_is_refused(pr, near) -> None:
    params = _params(pr)
    answer = _post(pr, params, near(_sign(pr, params)))
    assert answer["json"]["error"] == 9
    assert not _paid(pr)


def test_expected_signature_is_nowhere(pr, capsys, caplog) -> None:
    params = _params(pr)
    expected = _sign(pr, params)
    bodies = []
    # Only wrong values are sent: what the caller sends is stored as sent
    with caplog.at_level(logging.DEBUG):
        bodies.append(_post(pr, params, "wrong")["body"])
        unknown = _post(pr, params, "wrong", version="HMAC_SHA512_V2")
        bodies.append(unknown["body"])
    assert unknown["json"]["error"] == 9
    assert not _paid(pr)
    captured = capsys.readouterr()
    places = {
        "body": "\n".join(bodies),
        "rows": _everything_stored(),
        "stdout": captured.out,
        "stderr": captured.err,
        "logs": "\n".join(r.getMessage() for r in caplog.records),
    }
    for where, text in places.items():
        assert not [w for w in _windows(expected) if w in text], where


def test_wrong_signature_in_spanish(pr) -> None:
    with translation.override("es"):
        answer = _post(pr, _params(pr), "wrong")
        order = _notify(pr, Ds_Order=ABSENT)
        response = _notify(pr, Ds_Response=ABSENT)
    assert answer["json"]["errortxt"] == "Firma no válida"
    assert order["json"]["errortxt"] == "El pedido no coincide con la solicitud de pago"
    assert (
        response["json"]["errortxt"]
        == "Falta el código de respuesta o no es válido en su solicitud de confirmación"
    )


VERSION = {"Ds_SignatureVersion": "HMAC_SHA256_V1"}


def _encode(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


@pytest.mark.parametrize(
    ("data", "error", "text"),
    [
        ({"other": "1"}, 6, "Missing Ds_Signature, Missing Ds_SignatureVersion"),
        ({**VERSION, "Ds_Signature": "x"}, 6, "Missing Ds_MerchantParameters"),
        ({**VERSION, "Ds_MerchantParameters": "%%", "Ds_Signature": "x"}, 6, "wrong encoding"),
        ({**VERSION, "Ds_MerchantParameters": _encode("[1]"), "Ds_Signature": "x"}, 6, "wrong enc"),
        ({**VERSION, "Ds_MerchantParameters": _encode("5"), "Ds_Signature": "x"}, 6, "wrong enc"),
        *(
            (
                {
                    **VERSION,
                    "Ds_MerchantParameters": _encode(f'{{"Ds_Order": {order}}}'),
                    "Ds_Signature": "x",
                },
                9,
                "Invalid signature",
            )
            for order in ("5", "[1]", "null", chr(34) + chr(92) + "ud800" + chr(34))
        ),
    ],
)
def test_malformed_notification_is_an_error_not_a_crash(pr, data, error: int, text: str) -> None:
    url = reverse("payment_url", kwargs={"locator": pr.locator, "action": "success"})
    response = Client().post(url, data)
    assert response.status_code == 200
    assert response.json()["error"] == error
    assert text in response.json()["errortxt"]
    assert not _paid(pr)


@pytest.mark.parametrize("code", [629178, ["1"], True, {"a": 1}])
def test_authorisation_code_that_is_not_text(pr, code: object) -> None:
    answer = _notify(pr, Ds_AuthorisationCode=code)
    assert answer["json"]["error"] == 3
    _refused(pr, answer)


@pytest.mark.parametrize("amount", ["abc", ["1"], "1e3", " 1000", 1000.0, "-1000", "nan", "1000\n"])
def test_malformed_amount_is_refused(pr, amount: object) -> None:
    answer = _notify(pr, Ds_Amount=amount)
    assert answer["json"]["error"] == 3
    _refused(pr, answer)


def _form_amount(pr: PaymentRequest) -> str:
    form = pr.get_approval()["form"]
    return json.loads(base64.b64decode(form["Ds_MerchantParameters"]))["DS_MERCHANT_AMOUNT"]


@pytest.mark.parametrize(
    ("total", "cents"),
    [("10", "1000"), ("19.99", "1999"), ("49.90", "4990"), ("0.07", "7"), ("0.29", "29")],
)
def test_any_total_in_cents_is_charged_and_paid(make_request, total: str, cents: str) -> None:
    pr = make_request(total=total)
    pr.refresh_from_db()
    assert _form_amount(pr) == cents
    assert _notify(pr, Ds_Amount=cents)["json"] == {"result": "OK"}
    assert _paid(pr)


def test_float_total_before_it_is_read_back(pr) -> None:
    pr.total = 19.99
    assert _form_amount(pr) == "1999"


def test_total_below_a_cent_is_refused(make_request) -> None:
    pr = make_request(total="10.005")
    with pytest.raises(PaymentError) as exc:
        pr.get_approval()
    assert exc.value.args[0] == 11
