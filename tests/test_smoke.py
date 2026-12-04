"""Smoke tests: the app loads, the checks pass, every module imports and the
catalogs compile."""

import importlib
import pkgutil
import shutil
import subprocess
from pathlib import Path

import pytest
from django.apps import apps
from django.core.management import call_command

import codenerix_payments

PACKAGE_DIR = Path(codenerix_payments.__file__).parent

# Imports the Python 2 module `commands`, so it cannot be imported on Python 3.
# strict: the day it imports, this test fails and the entry must go.
BROKEN_MODULES = {"codenerix_payments.management.commands.redsys_test"}


def _modules() -> list[str]:
    infos = pkgutil.walk_packages([str(PACKAGE_DIR)], prefix="codenerix_payments.")
    return sorted(info.name for info in infos)


def _catalogs() -> list[Path]:
    return sorted(PACKAGE_DIR.glob("locale/*/LC_MESSAGES/*.po"))


def test_app_is_installed() -> None:
    assert apps.get_app_config("codenerix_payments").name == "codenerix_payments"


# Django 6.1's model checks query the database backend
@pytest.mark.django_db
def test_system_checks_are_clean() -> None:
    call_command("check", fail_level="WARNING")


@pytest.mark.django_db
def test_no_missing_migrations() -> None:
    call_command("makemigrations", "codenerix_payments", "--check", "--dry-run", verbosity=0)


def test_every_module_is_found() -> None:
    # Guards the parametrization below against walking the wrong directory
    modules = _modules()
    assert "codenerix_payments.models" in modules
    assert "codenerix_payments.management.commands.paypal_test" in modules
    assert BROKEN_MODULES <= set(modules)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(
            name,
            marks=pytest.mark.xfail(raises=ModuleNotFoundError, strict=True),
        )
        if name in BROKEN_MODULES
        else name
        for name in _modules()
    ],
)
def test_module_imports(name: str) -> None:
    importlib.import_module(name)


def test_every_catalog_is_found() -> None:
    # Guards the parametrization below: a deleted catalog would drop its case
    assert [po.parts[-3] for po in _catalogs()] == ["en", "es"]


@pytest.mark.skipif(shutil.which("msgfmt") is None, reason="gettext (msgfmt) not installed")
@pytest.mark.parametrize("po", _catalogs(), ids=lambda p: p.parts[-3])
def test_catalog_compiles(po: Path, tmp_path: Path) -> None:
    subprocess.run(
        ["msgfmt", "--check", "-o", str(tmp_path / "django.mo"), str(po)],
        check=True,
    )
