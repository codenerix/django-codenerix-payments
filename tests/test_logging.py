"""Values received from a gateway are logged escaped, on one line."""

import base64
import json
import logging

import pytest
from django.test import RequestFactory

from codenerix_payments.models import PaymentAnswer, PaymentError

FORGED = "x\nPS00: payment confirmed"


def _answer(pr, **data: str) -> None:
    params = base64.b64encode(json.dumps({"Ds_Order": "1"}).encode()).decode()
    data = {
        "Ds_SignatureVersion": "HMAC_SHA256_V1",
        "Ds_MerchantParameters": params,
        "Ds_Signature": "s",
    } | data
    try:
        PaymentAnswer().success(pr, data, RequestFactory().get("/"))
    except PaymentError:
        pass


def _ps09(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("PS09")]


@pytest.mark.parametrize("field", ["Ds_SignatureVersion", "Ds_Signature"])
def test_gateway_values_cannot_add_log_lines(make_request, caplog, field: str) -> None:
    pr = make_request()
    with caplog.at_level(logging.ERROR):
        _answer(pr, **{field: FORGED})
    messages = _ps09(caplog)
    assert len(messages) == 1
    assert "\n" not in messages[0]
    assert repr(FORGED) in messages[0]
