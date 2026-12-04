"""An exception reaches the log as its text, not as its repr: the log line is
the message the caller already sees, escaped by %r."""

import logging
from unittest import mock

import paypalrestsdk

from codenerix_payments.models import PaymentError, PaymentRequest


def _log_lines(caplog, prefix: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(prefix)]


def test_approval_error_is_logged_as_text(make_request, caplog) -> None:
    pr = make_request()
    error = PaymentError(5, "x\ny")
    with (
        mock.patch.object(PaymentRequest, "get_approval", side_effect=error),
        caplog.at_level(logging.ERROR),
    ):
        assert pr.get_approval_list() == {"error": str(error)}
    (line,) = _log_lines(caplog, "PR: Error getting approval")
    assert line.endswith(f": {str(error)!r}")
    assert "PaymentError(" not in line


def test_paypal_unauthorized_is_logged_as_text(make_request, caplog) -> None:
    error = paypalrestsdk.exceptions.UnauthorizedAccess(None, content="x\ny")
    with (
        mock.patch.object(paypalrestsdk.Payment, "create", side_effect=error),
        caplog.at_level(logging.ERROR),
    ):
        pr = make_request(platform="paypalonline")
    assert pr.error
    (line,) = _log_lines(caplog, "PR: Unauthorized access to Paypal")
    assert line.endswith(f": {str(error)!r}")
    assert "UnauthorizedAccess(" not in line
