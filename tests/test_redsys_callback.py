"""Redsys success callback: a wrong signature learns nothing about the right one."""

import base64
import json
import logging

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse

from codenerix_payments.models import PaymentAnswer, PaymentRequest, redsys_signature

PARAMS = {
    "Ds_Order": "1",
    "Ds_Amount": "1000",
    "Ds_Response": "0000",
    "Ds_AuthorisationCode": "1",
}


def _params_b64() -> str:
    return base64.b64encode(json.dumps(PARAMS).encode()).decode()


def _expected_signature(pr: PaymentRequest) -> str:
    # What the server computes with the merchant key (the test's random one)
    key = base64.b64decode(settings.PAYMENTS[pr.platform]["auth_key"])
    return redsys_signature(key, PARAMS["Ds_Order"], _params_b64(), recode=True)


def _callback(pr: PaymentRequest, signature: str) -> dict:
    # Anonymous, without a CSRF token, as the gateway calls it
    client = Client(enforce_csrf_checks=True)
    url = reverse("payment_url", kwargs={"locator": pr.locator, "action": "success"})
    response = client.post(
        url,
        {
            "Ds_SignatureVersion": "HMAC_SHA256_V1",
            "Ds_MerchantParameters": _params_b64(),
            "Ds_Signature": signature,
        },
    )
    assert response.status_code == 200
    return {"body": response.content.decode(), "json": response.json()}


def _stored_text() -> str:
    return "\n".join(f"{pa.error_txt} {pa.answer}" for pa in PaymentAnswer.objects.all())


@pytest.fixture
def pr(make_request) -> PaymentRequest:
    return make_request(total="10")


def test_wrong_signature_gets_no_signature_back(pr, caplog) -> None:
    expected = _expected_signature(pr)
    with caplog.at_level(logging.DEBUG):
        answer = _callback(pr, "wrong")
    assert answer["json"]["error"] == 9
    assert answer["json"]["errortxt"] == "Invalid signature"
    assert expected not in answer["body"]
    assert expected not in _stored_text()
    assert all(expected not in r.getMessage() for r in caplog.records)
    pr.refresh_from_db()
    assert not pr.is_paid()


def test_only_the_expected_signature_is_accepted(pr) -> None:
    expected = _expected_signature(pr)
    assert _callback(pr, "wrong")["json"]["error"] == 9
    pr.refresh_from_db()
    assert not pr.is_paid()

    assert _callback(pr, expected)["json"] == {"result": "OK"}
    pr.refresh_from_db()
    assert pr.is_paid()

    # Once paid, a later callback is refused whatever it carries
    again = _callback(pr, "wrong")
    assert "result" not in again["json"]
    assert again["json"]["error"]
    assert expected not in again["body"]
