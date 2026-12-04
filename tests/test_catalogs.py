"""The shipped compiled catalogs match their sources; Spanish is complete."""

import gettext
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.exceptions import ValidationError
from django.test import RequestFactory
from django.utils import translation

import codenerix_payments
from codenerix_payments.models import (
    Currency,
    PaymentAnswer,
    PaymentError,
    PaymentRequest,
    PaymentReturn,
)

PACKAGE_DIR = Path(codenerix_payments.__file__).parent
ES_PO = PACKAGE_DIR / "locale/es/LC_MESSAGES/django.po"

needs_gettext = pytest.mark.skipif(
    shutil.which("msgfmt") is None or shutil.which("msgunfmt") is None,
    reason="gettext (msgfmt, msgunfmt) not installed",
)


def _unfmt(mo: Path) -> str:
    return subprocess.run(["msgunfmt", str(mo)], check=True, capture_output=True, text=True).stdout


def test_es_catalog_is_shipped_compiled() -> None:
    assert sorted(
        p.relative_to(PACKAGE_DIR).as_posix() for p in PACKAGE_DIR.glob("locale/*/LC_MESSAGES/*.mo")
    ) == [
        "locale/es/LC_MESSAGES/django.mo",
    ]


@needs_gettext
@pytest.mark.parametrize(
    "mo", sorted(PACKAGE_DIR.glob("locale/*/LC_MESSAGES/*.mo")), ids=lambda p: p.parts[-3]
)
def test_shipped_mo_matches_its_po(mo: Path, tmp_path: Path) -> None:
    # A .po edited without rebuilding its .mo changes nothing at run time
    fresh = tmp_path / "django.mo"
    subprocess.run(["msgfmt", "-o", str(fresh), str(mo.with_suffix(".po"))], check=True)
    assert _unfmt(mo) == _unfmt(fresh)


@needs_gettext
def test_es_catalog_has_no_fuzzy_or_empty_entry() -> None:
    result = subprocess.run(
        ["msgfmt", "--statistics", "-o", "/dev/null", str(ES_PO)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "fuzzy" not in result.stderr
    assert "untranslated" not in result.stderr


def test_refund_validation_in_spanish(make_request) -> None:
    pr = make_request(total="10")
    with translation.override("es"):
        with pytest.raises(ValidationError) as exc:
            PaymentReturn(payment=pr, amount=Decimal("11")).clean()
        # The message is lazy: read it while Spanish is active
        messages = exc.value.messages
    assert messages == ["El total de las devoluciones (11) supera el total del pago (10)"]


def test_refund_over_the_total_in_spanish(make_request, mark_paid) -> None:
    pr = make_request(total="10")
    mark_paid(pr)
    with translation.override("es"), pytest.raises(PaymentError) as exc:
        PaymentReturn().do_return(pr, {"amount": "11"}, RequestFactory().get("/"))
    assert exc.value.args[1] == (
        "El total de las devoluciones (11) superaría el total del pago (10) "
        "(ya devuelto: 0, esta devolución: 11)"
    )


def test_wrong_environment_in_spanish(make_request, payments) -> None:
    pr = make_request()
    payments["meta"]["real"] = True
    with translation.override("es"), pytest.raises(PaymentError) as exc:
        PaymentAnswer(payment=pr, ip="127.0.0.1").save()
    assert str(exc.value.args[1]) == (
        "Entorno incorrecto: esta transacción es para el entorno 'TEST' y el "
        "sistema está configurado en 'REAL'"
    )


def test_es_spelling() -> None:
    with translation.override("es"):
        assert str(Currency._meta.get_field("symbol").verbose_name) == "Símbolo"
        assert str(PaymentRequest._meta.get_field("error_txt").verbose_name) == "Texto del error"
    # Read from the package catalog itself: at run time an app listed
    # earlier (codenerix) answers "Yes" first
    with (PACKAGE_DIR / "locale/es/LC_MESSAGES/django.mo").open("rb") as mo:
        assert gettext.GNUTranslations(mo).gettext("Yes") == "Sí"
