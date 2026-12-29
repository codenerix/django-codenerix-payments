"""Paypal confirmations that never reach the gateway."""

import pytest
from django.test import RequestFactory

from codenerix_payments.models import PaymentConfirmation, PaymentError, PaymentRequest


def test_paypal_confirm_without_ids_names_them(make_request) -> None:
    request = make_request()
    PaymentRequest.objects.filter(pk=request.pk).update(protocol="paypal")
    request.refresh_from_db()
    with pytest.raises(PaymentError) as exc:
        PaymentConfirmation().confirm(request, {}, RequestFactory().get("/"))
    assert exc.value.args[0] == 6
    assert "Missing paymentId, Missing PayerId" in exc.value.args[1]
