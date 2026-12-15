"""More than one person on a workshop.

The bug this closes is live: a listing hangs off one phone number, and when
that number goes the courses, the shop and the enquiries go with it. Nobody
could add a colleague, and the back office could not reassign.

The constraints are now scoped to owners rather than dropped, so everything
that reads an owner is untouched. These tests hold both halves of that: the
second person is possible, and the owner is still exactly one.
"""

import pytest
from django.contrib.gis.geos import Point
from django.db.utils import IntegrityError
from django.utils import timezone

from geography.models import Area, Region
from providers.models import Provider, ProviderMembership
from providers.trainer_auth import account_for_verified_phone
from providers.trainer_profiles import get_owned_profile

ACCRA = Point(-0.1870, 5.6037, srid=4326)


@pytest.fixture
def area(db):
    region = Region.objects.create(name="Greater Accra", slug="greater-accra")
    return Area.objects.create(region=region, name="Adenta", slug="adenta", centroid=ACCRA)


def workshop(area, name="Nii Armah Metal Works", slug="nii-armah", phone="+233241234567"):
    return Provider.objects.create(
        name=name, slug=slug, area=area, location=ACCRA, contact_phone=phone
    )


def person(phone):
    return account_for_verified_phone(phone=phone, verified_at=timezone.now())


def owner(provider, trainer):
    return ProviderMembership.objects.create(
        provider=provider, trainer=trainer, role=ProviderMembership.Role.OWNER
    )


def manager(provider, trainer):
    return ProviderMembership.objects.create(
        provider=provider, trainer=trainer, role=ProviderMembership.Role.MANAGER
    )


# --------------------------------------------------------------------------
# The bug this closes


@pytest.mark.django_db
def test_a_colleague_can_be_added_to_a_workshop(area):
    """The whole point. Before this the second row was refused."""
    provider = workshop(area)
    kwame = person("+233201110001")
    mabel = person("+233201110002")
    owner(provider, kwame)

    manager(provider, mabel)

    assert provider.trainer_memberships.count() == 2


@pytest.mark.django_db
def test_the_listing_survives_the_owner_losing_their_number(area):
    """What the bug actually costs. With a manager on the workshop, the
    listing is still reachable when the owner's account goes."""
    provider = workshop(area)
    kwame = person("+233201110003")
    mabel = person("+233201110004")
    owner(provider, kwame)
    manager(provider, mabel)

    kwame.is_active = False
    kwame.save(update_fields=["is_active"])

    reachable = ProviderMembership.objects.filter(
        provider=provider, trainer__is_active=True
    )
    assert [m.trainer for m in reachable] == [mabel]


# --------------------------------------------------------------------------
# What must not have changed


@pytest.mark.django_db
def test_a_workshop_still_has_exactly_one_owner(area):
    """Every trainer-facing query reads the owner. Two would make
    get_owned_profile ambiguous and the dashboard arbitrary."""
    provider = workshop(area)
    owner(provider, person("+233201110005"))

    with pytest.raises(IntegrityError):
        owner(provider, person("+233201110006"))


@pytest.mark.django_db
def test_a_person_still_owns_at_most_one_workshop(area):
    """Several yards under one business is phase 1, not this. Until then the
    single-profile assumption in save_owned_profile holds."""
    kwame = person("+233201110007")
    owner(workshop(area), kwame)

    with pytest.raises(IntegrityError):
        owner(workshop(area, name="Second", slug="second", phone="+233241234568"), kwame)


@pytest.mark.django_db
def test_the_owners_dashboard_still_finds_their_one_listing(area):
    """A manager beside them must not make the owner's own profile lookup
    ambiguous: it filters on role, and that is why the constraints were
    scoped rather than dropped."""
    provider = workshop(area)
    kwame = person("+233201110008")
    owner(provider, kwame)
    manager(provider, person("+233201110009"))

    assert get_owned_profile(kwame) == provider


@pytest.mark.django_db
def test_a_manager_has_no_listing_of_their_own(area):
    """Being a manager somewhere is not owning anything. Their trainer
    dashboard shows no profile, which is correct until the invite work gives
    them a way in."""
    provider = workshop(area)
    owner(provider, person("+233201110010"))
    mabel = person("+233201110011")
    manager(provider, mabel)

    assert get_owned_profile(mabel) is None


# --------------------------------------------------------------------------
# What a manager may be elsewhere


@pytest.mark.django_db
def test_a_manager_may_own_their_own_workshop_too(area):
    """A real case: somebody runs their own yard and helps at a relative's.
    The old constraint made that impossible."""
    mine = workshop(area)
    theirs = workshop(area, name="Relative's", slug="relatives", phone="+233241234569")
    mabel = person("+233201110012")

    owner(mine, mabel)
    manager(theirs, mabel)

    assert get_owned_profile(mabel) == mine
    assert mabel.memberships.count() == 2


@pytest.mark.django_db
def test_a_workshop_may_have_several_managers(area):
    provider = workshop(area)
    owner(provider, person("+233201110013"))
    manager(provider, person("+233201110014"))
    manager(provider, person("+233201110015"))

    assert provider.trainer_memberships.filter(
        role=ProviderMembership.Role.MANAGER
    ).count() == 2


@pytest.mark.django_db
def test_one_person_holds_one_role_at_a_workshop(area):
    """Owner and manager at once is not a state anything knows how to read."""
    provider = workshop(area)
    kwame = person("+233201110016")
    owner(provider, kwame)

    with pytest.raises(IntegrityError):
        manager(provider, kwame)
