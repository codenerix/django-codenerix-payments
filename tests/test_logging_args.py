"""Every log call: a literal format string, one argument per placeholder, and
every value not logged with %r is one the package produces itself."""

import ast
import re
from pathlib import Path

import pytest

import codenerix_payments

PACKAGE_DIR = Path(codenerix_payments.__file__).parent
PLACEHOLDER = re.compile(r"%(?:\([^)]*\))?[-#0 +]*\d*(?:\.\d+)?([a-zA-Z%])")

# Values built by the package (stored fields, settings, literals, sums): safe
# with %s. Anything else is logged with %r, so a newline it carries is escaped.
# A new log argument goes here only after checking where it comes from.
INTERNAL = frozenset(
    {
        "', '.join(missing)",
        "cl",
        "config.get('merchant_number', None)",
        "curcode",
        "envself",
        "envsys",
        "error[0]",
        "field",
        "Decimal(amount) / 100",
        "kindfilter",
        "local_customer_request_no",
        "pr.currency.iso4217.upper()",
        "pr.locator",
        "pr.protocol",
        "pr.total",
        "protocol",
        "rev",
        "self.action",
        "self.locator",
        "self.payment.protocol",
        "self.payment.total",
        "self.platform",
        "self.protocol",
        "self.total",
        "total_returned",
        "total_returned + total_this_return",
        "total_this_return",
    },
)


def _log_calls() -> list[tuple[str, ast.Call]]:
    calls = []
    for name in ("models.py", "views.py"):
        tree = ast.parse((PACKAGE_DIR / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
            ):
                calls.append((f"{name}:{node.lineno}", node))
    return calls


CALLS = _log_calls()


def test_log_calls_are_found() -> None:
    # Guards the parametrization below
    assert len(CALLS) >= 80


@pytest.mark.parametrize(("where", "call"), CALLS, ids=[w for w, _ in CALLS])
def test_log_call_escapes_outside_values(where: str, call: ast.Call) -> None:
    fmt = call.args[0]
    # A literal: logging formats it, not an f-string, .format() or %
    assert isinstance(fmt, ast.Constant), where
    assert isinstance(fmt.value, str), where
    assert not call.keywords, where
    conversions = [c for c in PLACEHOLDER.findall(fmt.value) if c != "%"]
    values = call.args[1:]
    assert len(conversions) == len(values), where
    for conversion, value in zip(conversions, values, strict=True):
        if conversion != "r":
            assert ast.unparse(value) in INTERNAL, (
                f"{where}: {ast.unparse(value)} logged with %{conversion}"
            )
