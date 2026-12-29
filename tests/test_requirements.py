"""The declared requirements are the packages the code imports, no more, no less."""

import ast
import re
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

import codenerix_payments

PACKAGE_DIR = Path(codenerix_payments.__file__).parent
PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"

# Installed by django-codenerix, which this package extends
FROM_CODENERIX = {"django", "codenerix-lib"}


def _name(requirement: str) -> str:
    return re.sub(r"[-_.]+", "-", re.split(r"[^A-Za-z0-9._-]", requirement)[0]).lower()


def _imported() -> set[str]:
    modules = set()
    for path in PACKAGE_DIR.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                modules |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules.add(node.module.split(".")[0])
    modules -= {*sys.stdlib_module_names, "codenerix_payments"}
    owners = packages_distributions()
    return {_name(owners[module][0]) for module in modules}


def test_requirements_are_what_the_code_imports() -> None:
    declared = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["dependencies"]
    assert {_name(r) for r in declared} == _imported() - FROM_CODENERIX
