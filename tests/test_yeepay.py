"""Yeepay messages and logs, with the gateway client and the encryptor patched:
no network call and no real key."""

import json
import logging
from unittest import mock

import pytest
from django.test import RequestFactory
from django.urls import reverse
from django.utils import translation

from codenerix_payments import models
from codenerix_payments.models import (
    PaymentAnswer,
    PaymentConfirmation,
    PaymentError,
    PaymentRequest,
    PaymentReturn,
)

FORGED = "x\nPS00: payment confirmed"


@pytest.fixture
def yeepay(payments, make_request) -> PaymentRequest:
    # Created as Redsys (saving a Yeepay request calls the gateway), then
    # switched to Yeepay
    payments["yeepay"] = {
        "protocol": "yeepay",
        "app_key": "app",
        "private_key": "private",
        "public_key": "public",
        "merchant_number": "M1",
    }
    pr = make_request()
    PaymentRequest.objects.filter(pk=pr.pk).update(
        platform="yeepay",
        protocol="yeepay",
        answer=json.dumps({"result": {"uniqueOrderNo": "U1"}}),
    )
    pr.refresh_from_db()
    return pr


@pytest.fixture
def client_answers():
    client = mock.Mock()
    client.post.return_value = {"result": {"code": "E1", "message": "no"}}
    with mock.patch.object(models, "yeepay_client", return_value=client) as factory:
        yield factory


def _refund(pr: PaymentRequest) -> PaymentError:
    with pytest.raises(PaymentError) as exc:
        PaymentReturn().do_return(pr, {"amount": "1"}, RequestFactory().get("/"))
    return exc.value


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "Yeepay refund error: code=E1 message=no"),
        ("es", "Error de devolución de Yeepay: código=E1 mensaje=no"),
    ],
)
def test_refused_refund(yeepay, mark_paid, client_answers, language: str, text: str) -> None:
    mark_paid(yeepay)
    with translation.override(language):
        error = _refund(yeepay)
    assert error.args == (1, text)
    client_answers.assert_called_once()


def test_unpaid_refund_never_calls_the_gateway(yeepay, client_answers) -> None:
    assert _refund(yeepay).args[0] == 4
    client_answers.assert_not_called()


def test_refused_cancel(yeepay, client_answers) -> None:
    with pytest.raises(PaymentError) as exc:
        PaymentConfirmation().cancel(yeepay, {}, RequestFactory().get("/"))
    assert exc.value.args == (1, "Yeepay cancel error: code=E1 message=no")


def _callback(pr: PaymentRequest, decrypt) -> dict:
    encryptor = mock.Mock()
    encryptor.envelope_decrypt.side_effect = decrypt
    with (
        mock.patch.object(models.RSA, "import_key"),
        mock.patch.object(models, "RsaEncryptor", return_value=encryptor),
    ):
        try:
            return PaymentAnswer().success(
                pr,
                {"customerIdentification": "app", "response": FORGED},
                RequestFactory().get("/"),
            )
        except PaymentError as e:
            return {"error": e.args[0], "errortxt": str(e.args[1])}


def test_callback_missing_a_field(yeepay) -> None:
    info = {"orderAmount": "10", "uniqueOrderNo": "U1", "orderId": "1", "status": "SUCCESS"}
    answer = _callback(yeepay, lambda response: json.dumps(info))
    assert answer["error"] == 3
    assert answer["errortxt"] == "Missing merchantNo in your confirmation request"


def test_decryption_error_is_logged_escaped(yeepay, caplog) -> None:
    def fail(response: str) -> str:
        raise ValueError(response)

    with caplog.at_level(logging.ERROR):
        answer = _callback(yeepay, fail)
    assert answer["error"] == 9
    messages = [r.getMessage() for r in caplog.records if r.getMessage().startswith("PS09")]
    assert len(messages) == 1
    assert "\n" not in messages[0]
    assert repr(FORGED) in messages[0]


def test_not_json_answer_does_not_carry_the_decrypted_text(yeepay) -> None:
    # PS11 is reached by a decrypted text that parses to nothing; the caller
    # gets the code and the fixed text, never what was decrypted
    answer = _callback(yeepay, lambda response: " {} ")
    assert answer == {"result": "KO", "error": 11, "errortxt": "Data is not JSON"}
    assert all(json.loads(pa.answer or "{}") == answer for pa in PaymentAnswer.objects.all())


@pytest.mark.parametrize("text", ["not json", "[1]", "5", '"x"'])
def test_decrypted_text_that_is_not_an_object(yeepay, text: str) -> None:
    answer = _callback(yeepay, lambda response: text)
    assert answer == {"result": "KO", "error": 11, "errortxt": "Data is not JSON"}


def _info(pr: PaymentRequest, **fields: object) -> str:
    info = {"merchantNo": "M1", "orderAmount": "10", "uniqueOrderNo": "U1", "status": "SUCCESS"}
    return json.dumps({**info, "orderId": pr.order_ref, **fields})


@pytest.mark.parametrize("amount", [None, [1], {}, "x"])
def test_amount_that_is_not_a_number(yeepay, amount: object) -> None:
    assert _callback(yeepay, lambda response: _info(yeepay, orderAmount=amount))["error"] == 3
    assert not yeepay.is_paid()


def test_config_is_read_by_platform(yeepay, payments) -> None:
    payments["china"] = payments.pop("yeepay")
    PaymentRequest.objects.filter(pk=yeepay.pk).update(platform="china")
    yeepay.refresh_from_db()
    assert _callback(yeepay, lambda response: _info(yeepay)) == {"result": "OK"}
    assert yeepay.is_paid()


@pytest.mark.parametrize("action", ["cancel", "return"])
def test_gateway_exception_keeps_its_text(
    yeepay, mark_paid, client_answers, admin_client, action: str
) -> None:
    client_answers.return_value.post.side_effect = OSError("network down")
    if action == "return":
        mark_paid(yeepay)
    url = reverse("payment_url", kwargs={"locator": yeepay.locator, "action": action})
    response = admin_client.get(url)
    assert response.status_code == 302
    assert response["Location"].rstrip("/").endswith({"cancel": "PC01", "return": "PT01"}[action])
    rows = yeepay.paymentconfirmations if action == "cancel" else yeepay.paymentreturns
    assert json.loads(rows.get().error_txt) == {"error": 1, "errortxt": "network down"}
