"""Currency.rate() is deprecated: its API is closed."""

import pytest

from codenerix_payments.models import Currency


def test_rate_warns_and_names_the_closed_api(euro: Currency) -> None:
    with (
        pytest.warns(DeprecationWarning, match=r"Currency\.rate\(\) is deprecated") as record,
        pytest.raises(NotImplementedError, match=r"api\.fixer\.io, was closed in 2018"),
    ):
        euro.rate(euro)
    # The warning points at the caller
    assert record[0].filename == __file__
