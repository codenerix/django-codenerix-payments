"""Refunds need a paid payment; an unknown platform is a payment error."""

from decimal import Decimal

import pytest
from django.test import RequestFactory

from codenerix_payments.models import PaymentError, PaymentRequest, PaymentReturn


def _refund(pr: PaymentRequest, amount: str) -> PaymentError:
    with pytest.raises(PaymentError) as exc:
        PaymentReturn().do_return(pr, {"amount": amount}, RequestFactory().get("/"))
    return exc.value


def test_refund_of_an_unpaid_payment_is_refused(make_request) -> None:
    error = _refund(make_request(), "1")
    assert error.args == (4, "Payment is not paid, access denied!")
    assert PaymentReturn.objects.get().error is True


def test_refund_of_a_paid_payment_goes_on(make_request, mark_paid) -> None:
    pr = make_request()
    mark_paid(pr)
    # Past the paid check, Redsys refunds are not supported
    assert _refund(pr, "1").args[0] == 8


def test_unknown_platform_is_a_payment_error(payments, euro) -> None:
    pr = PaymentRequest(platform="nope", total=Decimal("1"), currency=euro, ip="127.0.0.1")
    with pytest.raises(PaymentError) as exc:
        pr.save()
    assert exc.value.args[0] == 8
    assert str(exc.value.args[1]) == "Unknown platform 'nope'"
