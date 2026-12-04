"""paypal_test and redsys_test management commands, gateway calls patched."""

from decimal import Decimal
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import call_command

from codenerix_payments.models import Currency, PaymentAnswer, PaymentConfirmation, PaymentRequest

APPROVAL = {"url": "https://pay.example/", "form": {"Ds_Order": "1"}}


@pytest.fixture
def pr(payments, db) -> PaymentRequest:
    # On a currency of its own, so that the tests can remove EUR and see the
    # commands create it again
    usd = Currency.objects.create(name="Dollar", symbol="$", iso4217="USD", price=1)
    request = PaymentRequest(
        platform="redsys",
        total=Decimal("12"),
        currency=usd,
        reverse="autorender",
        ip="127.0.0.1",
    )
    request.save()
    Currency.objects.filter(iso4217="EUR").delete()
    return request


@pytest.fixture
def approval():
    with mock.patch.object(PaymentRequest, "get_approval", autospec=True, return_value=APPROVAL):
        yield


def _assert_request(call: mock.call) -> None:
    request = call.args[-1]
    assert request.META["REMOTE_ADDR"] == "127.0.0.1"


@pytest.mark.parametrize("command", ["redsys_test", "paypal_test"])
@pytest.mark.parametrize("action", ["confirm", "cancel"])
def test_confirmation_actions_pass_a_request(pr, approval, command: str, action: str) -> None:
    with mock.patch.object(PaymentConfirmation, action, autospec=True) as method:
        call_command(
            command,
            f"--action={action}",
            f"--id={pr.pk}",
            f"--url=http://testserver/{action}/?a=1&b=x%3D2",
        )
    method.assert_called_once()
    _self, got_pr, data, _request = method.call_args.args
    assert got_pr == pr
    assert data == {"a": "1", "b": "x%3D2"}
    _assert_request(method.call_args)
    assert Currency.objects.get(iso4217="EUR").symbol == "€"


def test_redsys_success_passes_a_request(pr) -> None:
    with mock.patch.object(PaymentAnswer, "success", autospec=True) as method:
        call_command("redsys_test", "--action=success", f"--id={pr.pk}")
    method.assert_called_once()
    _self, got_pr, data, _request = method.call_args.args
    assert got_pr == pr
    assert data["Ds_SignatureVersion"] == ["HMAC_SHA256_V1"]
    _assert_request(method.call_args)


def test_redsys_opens_the_payment_form_in_a_browser(pr, approval) -> None:
    seen = {}

    def browse(uri: str) -> bool:
        path = Path(uri.removeprefix("file://"))
        seen["path"] = path
        seen["html"] = path.read_text()
        return True

    with (
        mock.patch("webbrowser.open", side_effect=browse) as browser,
        mock.patch("builtins.input", side_effect=["", ""]),
        mock.patch.object(PaymentConfirmation, "confirm", autospec=True) as confirm,
    ):
        call_command("redsys_test", "--action=confirm", f"--id={pr.pk}")
    browser.assert_called_once()
    assert browser.call_args.args[0].startswith("file:///")
    assert seen["path"].suffix == ".html"
    assert '<form action="https://pay.example/" method="POST">' in seen["html"]
    assert '<input type="hidden" name="Ds_Order" value="1"/>' in seen["html"]
    # The temporary form is removed, and an empty URL stops the run
    assert not seen["path"].exists()
    confirm.assert_not_called()
