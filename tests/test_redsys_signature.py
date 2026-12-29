"""The Redsys signature keeps its value and uses no deprecated import."""

import warnings

from codenerix_payments.models import redsys_signature


def test_redsys_signature_uses_no_deprecated_import() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        signature = redsys_signature(bytes(range(24)), "AAAAA1B", "e30=", recode=True)
    assert signature == "cgB1hGRiBo9yN9Vi5R4WJ3X5uwHQdESUSj9hNHMmT1A="
