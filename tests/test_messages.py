"""Payment error messages: built after translation, with their values."""

import ast
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.exceptions import ValidationError
from django.test import RequestFactory

import codenerix_payments
from codenerix_payments.models import PaymentAnswer, PaymentError, PaymentReturn

PACKAGE_DIR = Path(codenerix_payments.__file__).parent
GETTEXT_NAMES = {"_", "__", "gettext", "gettext_lazy"}


def test_refund_over_the_total_names_both_amounts(make_request):
    pr = make_request(total="10")
    with pytest.raises(ValidationError) as exc:
        PaymentReturn(payment=pr, amount=Decimal("11")).clean()
    assert exc.value.messages == ["Total amount of returns (11) exceeds the payment total (10)"]
    assert exc.value.error_list[0].code == "exceeds_payment_total"


def test_refund_request_over_the_total_is_refused(make_request, mark_paid):
    pr = make_request(total="10")
    mark_paid(pr)
    pret = PaymentReturn()
    with pytest.raises(PaymentError) as exc:
        pret.do_return(pr, {"amount": "11"}, RequestFactory().get("/"))
    assert exc.value.args == (
        12,
        "Total amount of returns (11) would exceed the payment total (10) "
        "(already returned: 0, this return: 11)",
    )


def test_wrong_environment_message_is_formatted(make_request, payments):
    pr = make_request()
    payments["meta"]["real"] = True
    with pytest.raises(PaymentError) as exc:
        PaymentAnswer(payment=pr, ip="127.0.0.1").save()
    assert exc.value.args[0] == 2
    assert str(exc.value.args[1]) == (
        "Wrong environment: this transaction is for 'TEST' environment and system is set to 'REAL'"
    )


def _computed_msgids() -> list[str]:
    found = []
    for path in sorted(PACKAGE_DIR.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in GETTEXT_NAMES
                and node.args
                and not isinstance(node.args[0], ast.Constant)
            ):
                found.append(f"{path.relative_to(PACKAGE_DIR)}:{node.lineno}")
    return found


def test_every_msgid_is_a_literal() -> None:
    # An f-string or a .format() inside gettext is looked up already filled
    # in, so it is never translated
    assert _computed_msgids() == []
