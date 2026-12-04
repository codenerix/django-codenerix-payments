"""Redsys success callback: only a notification signed for this request's order,
with an authorised response, pays it; a wrong signature learns nothing."""

import base64
import json
import logging
from unittest import mock

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils.crypto import constant_time_compare

from codenerix_payments import models
from codenerix_payments.models import PaymentAnswer, PaymentRequest, redsys_signature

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
    assert not _paid(second)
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
    assert not _paid(pr)


@pytest.mark.parametrize("response", ["0000", "0050", "0099"])
def test_authorised_response_pays(pr, response: str) -> None:
    assert _notify(pr, Ds_Response=response)["json"] == {"result": "OK"}
    assert _paid(pr)


@pytest.mark.parametrize("response", ["0100", "0190", "0400", "0900", "9915"])
def test_denied_response_is_refused(pr, response: str) -> None:
    answer = _notify(pr, Ds_Response=response)
    assert answer["json"]["error"] == 4
    assert answer["json"]["errorcode"] == response
    assert not _paid(pr)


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
    assert not _paid(pr)


def test_authorised_without_authorisation_code(pr) -> None:
    # The field is optional for Redsys: the missing-code error, not a crash
    answer = _notify(pr, Ds_AuthorisationCode=ABSENT)
    assert answer["json"]["error"] == 3
    assert answer["json"]["errortxt"] == "Missing authorisation code in your confirmation request"
    assert not _paid(pr)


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
