"""paypal_test and redsys_test management commands, gateway calls patched."""

from decimal import Decimal
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import CommandError, call_command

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
    assert data["Ds_SignatureVersion"] == "HMAC_SHA256_V1"
    _assert_request(method.call_args)


def test_redsys_opens_the_payment_form_in_a_browser(
    pr, approval, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = {}
    monkeypatch.setenv("HOME", str(tmp_path))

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
    # Under the home directory, where a browser packaged as a snap can read it
    assert seen["path"].parent == tmp_path
    assert not seen["path"].name.startswith(".")
    assert seen["path"].suffix == ".html"
    assert '<form action="https://pay.example/" method="POST">' in seen["html"]
    assert '<input type="hidden" name="Ds_Order" value="1"/>' in seen["html"]
    # The temporary form is removed, and an empty URL stops the run
    assert not seen["path"].exists()
    confirm.assert_not_called()


def test_redsys_says_where_the_form_is_without_a_browser(
    pr, approval, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    with (
        mock.patch("webbrowser.open", return_value=False),
        mock.patch("builtins.input", side_effect=["", ""]),
    ):
        call_command("redsys_test", "--action=confirm", f"--id={pr.pk}")
    out = capsys.readouterr().out
    assert "No browser could be started" in out
    assert f"{tmp_path}/pay_" in out


def test_redsys_removes_the_form_when_interrupted(
    pr, approval, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    with (
        mock.patch("webbrowser.open", return_value=True),
        mock.patch("builtins.input", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        call_command("redsys_test", "--action=confirm", f"--id={pr.pk}")
    assert not list(tmp_path.iterdir())


def test_redsys_success_pays_the_request(make_request) -> None:
    request = make_request(total="19.99")
    call_command("redsys_test", "--action=success", f"--id={request.pk}")
    request.refresh_from_db()
    assert request.is_paid()


@pytest.mark.parametrize("real", ["settings", "request"])
def test_redsys_success_is_refused_on_a_real_setup(make_request, payments, real: str) -> None:
    request = make_request()
    if real == "settings":
        payments["meta"]["real"] = True
    else:
        PaymentRequest.objects.filter(pk=request.pk).update(real=True)
    with pytest.raises(CommandError, match="only runs in the test environment"):
        call_command("redsys_test", "--action=success", f"--id={request.pk}")
    assert not request.is_paid()
