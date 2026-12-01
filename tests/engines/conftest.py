"""Fixtures compartidas por las pruebas de los motores."""

from datetime import date

import pytest

from jomai.core.models import DailyContext, User
from tests.mocks import factories as f


@pytest.fixture
def user() -> User:
    return f.make_user()


@pytest.fixture
def ctx(user: User) -> DailyContext:
    """Miércoles 2 de diciembre de 2026, 07:00 en Caracas, energía media."""
    return DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 7),
                        energy_level=3)
