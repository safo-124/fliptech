"""Shared test fixtures.

Note this file cannot be used to choose the env file: pytest-django calls
django.setup() from pytest_load_initial_conftests, which runs before conftest
files are imported. That selection lives in config/settings.py.
"""

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache():
    """Give every test a clean cache.

    Rate limits and DRF throttles are counted in the cache and keyed by client
    IP, which is the same for every test. Without this, counters accumulate
    across a run and a test that passes alone starts failing once enough tests
    run before it — the worst kind of flake to diagnose.
    """
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _texts_stay_local(settings):
    """Every text goes to the log, whatever .env.local chooses.

    A developer testing a gateway keeps its key in .env.local, which pytest
    reads; without this each code a test asks for would go out over the
    internet (slow, offline-fragile, and charged unless the sandbox is on).
    Tests of a gateway set SMS_PROVIDER themselves, after this has run."""
    settings.SMS_PROVIDER = "console"


@pytest.fixture(autouse=True)
def _marketplace_trust_off(settings):
    """The marketplace's trust rules (ID check before payments, holding new
    sellers' and large orders, the new-seller cap) are on in production.
    Tests written before them assume them off; marketplace/tests/test_trust_rules.py
    switches each on where it tests it."""
    settings.MARKETPLACE_REQUIRE_ID = False
    settings.MARKETPLACE_HOLD_FIRST_ORDERS = 0
    settings.MARKETPLACE_HOLD_ABOVE = 0
    settings.MARKETPLACE_NEW_SELLER_LIMIT = 0


@pytest.fixture(autouse=True)
def _marketplace_full_options(settings):
    """Production buys simply (marketplace/rules.py): online only, paid in
    full, collected, every payment held. Tests written before that assume
    every option on; marketplace/tests/test_simple_buying.py tests the
    simple rules."""
    settings.MARKETPLACE_ONLINE_ONLY = False
    settings.MARKETPLACE_EXTRAS = True
    settings.MARKETPLACE_DELIVERY = True
    settings.MARKETPLACE_HOLD_PAYMENTS = False


@pytest.fixture(autouse=True)
def _no_farming_trades(request):
    """catalog 0012 adds the Agriculture category's first trades to every
    database, tests' included. Tests written before it count on an empty
    trade list, so each test starts without them (the category stays, as the
    seven others do); catalog/tests/test_categories.py tests them with
    @pytest.mark.farming_trades."""
    uses_db = request.node.get_closest_marker("django_db") or {"db", "transactional_db"} & set(
        request.fixturenames
    )
    if not uses_db or request.node.get_closest_marker("farming_trades"):
        yield
        return
    import importlib

    request.getfixturevalue(
        "transactional_db" if "transactional_db" in request.fixturenames else "db"
    )
    from catalog.models import Trade

    added = importlib.import_module("catalog.migrations.0012_agriculture_category")
    Trade.objects.filter(slug__in=[slug for slug, _name, _words in added.TRADES]).delete()
    yield
