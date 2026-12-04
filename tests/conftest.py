"""Shared fixtures: gateway settings with test values and payment requests."""

import base64
import os
from decimal import Decimal

import pytest

from codenerix_payments.models import Currency, PaymentAnswer, PaymentRequest


@pytest.fixture
def payments(settings):
    # A random Redsys key, generated for each test: no real credential
    settings.PAYMENTS = {
        "meta": {"real": False},
        "redsys": {
            "protocol": "redsys",
            "auth_key": base64.b64encode(os.urandom(24)).decode(),
        },
        "paypalonline": {"protocol": "paypal"},
    }
    return settings.PAYMENTS


@pytest.fixture
def euro(db):
    # The migrations create EUR
    return Currency.objects.get(iso4217="EUR")


@pytest.fixture
def make_request(payments, euro):
    def make(platform: str = "redsys", total: str = "10") -> PaymentRequest:
        pr = PaymentRequest(
            platform=platform,
            total=Decimal(total),
            currency=euro,
            reverse="autorender",
            ip="127.0.0.1",
        )
        pr.save()
        return pr

    return make


@pytest.fixture
def mark_paid():
    def mark(pr: PaymentRequest) -> PaymentAnswer:
        pa = PaymentAnswer(payment=pr, ref="R1", error=False, ip="127.0.0.1")
        pa.save()
        return pa

    return mark
