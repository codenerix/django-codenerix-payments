"""Confirmation and refund pages: status word and colour."""

import re
from decimal import Decimal

import pytest
from django.template.loader import render_to_string
from django.urls import reverse

from codenerix_payments.models import PaymentReturn


def _status(html: str) -> list[tuple[str, str]]:
    # (colour, word) of every coloured span on the page
    return re.findall(r'<span style="color: (\w+)">([^<]*)</span>', html)


class _Request:
    # Stands in for the PaymentRequest; it has no "refund" attribute, as the
    # real model, so the template must read the view's "refund"
    total = Decimal("10")
    total_returned = Decimal("4")


@pytest.mark.parametrize(
    ("refund", "expected"),
    [
        ("A", [("green", "All")]),
        ("P", [("orange", "Partial")]),
        ("N", [("blue", "None")]),
        ("E", [("red", "ERROR")]),
    ],
)
def test_refund_status(refund: str, expected: list[tuple[str, str]]) -> None:
    html = render_to_string(
        "codenerix_payments/confirmation.html",
        {"action": "return", "request": _Request(), "refund": refund},
    )
    assert _status(html) == expected
    assert "<font" not in html
    assert html.count("All") == (1 if refund == "A" else 0)


@pytest.mark.parametrize(
    ("paid", "expected"), [(True, ("green", "PAID")), (False, ("red", "NOT PAID"))]
)
def test_payment_status(paid: bool, expected: tuple[str, str]) -> None:
    html = render_to_string(
        "codenerix_payments/confirmation.html",
        {"action": "confirm", "request": _Request(), "paid": paid},
    )
    assert _status(html) == [expected]
    assert "<font" not in html


@pytest.mark.parametrize(
    ("refunded", "expected"),
    [(True, ("green", "REFUNDED")), (False, ("red", "NOT REFUNDED"))],
)
def test_refund_page_status(refunded: bool, expected: tuple[str, str]) -> None:
    html = render_to_string(
        "codenerix_payments/payreturn.html",
        {"request": _Request(), "refunded": refunded},
    )
    assert _status(html) == [expected]
    assert "<font" not in html


def test_confirmation_view_shows_the_refund_status(make_request, admin_client) -> None:
    pr = make_request(total="10")
    pret = PaymentReturn(payment=pr, amount=Decimal("4"), ip="127.0.0.1")
    pret.save()
    url = reverse(
        "CNDX_payments_confirmation",
        kwargs={"locator": pr.locator, "action": "return", "error": "0"},
    )
    response = admin_client.get(url)
    assert response.status_code == 200
    assert _status(response.content.decode()) == [("orange", "Partial")]
