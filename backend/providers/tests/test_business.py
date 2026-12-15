"""The business a listing belongs to, and the backfill that gave it one.

The backfill is the part worth holding down. It runs once, inside a deploy,
against listings that already exist and have people and money attached to
them. The cases below are the ones that would be noticed only afterwards.
"""

from importlib import import_module

import pytest
from django.contrib.gis.geos import Point
from django.utils import timezone

from geography.models import Area, Region
from providers.models import Business, Provider, ProviderMembership
from providers.trainer_auth import account_for_verified_phone

ACCRA = Point(-0.1870, 5.6037, srid=4326)


@pytest.fixture
def area(db):
    region = Region.objects.create(name="Greater Accra", slug="greater-accra")
    return Area.objects.create(region=region, name="Adenta", slug="adenta", centroid=ACCRA)


def workshop(area, name="Nii Armah Metal Works", slug="nii-armah"):
    return Provider.objects.create(
        name=name,
        slug=slug,
        area=area,
        location=ACCRA,
        contact_phone="+233241234567",
        business=Business.objects.create(name=name),
    )


@pytest.mark.django_db
def test_a_listing_belongs_to_a_business(area):
    provider = workshop(area)

    assert provider.business.name == "Nii Armah Metal Works"
    assert list(provider.business.providers.all()) == [provider]


@pytest.mark.django_db
def test_a_business_can_hold_more_than_one_workshop(area):
    """The whole point of the box. Two yards, one company."""
    business = Business.objects.create(name="Nii Armah Metal Works Ltd")
    adenta = Provider.objects.create(
        name="Adenta yard",
        slug="adenta-yard",
        area=area,
        location=ACCRA,
        contact_phone="+233241234567",
        business=business,
    )
    tema = Provider.objects.create(
        name="Tema yard",
        slug="tema-yard",
        area=area,
        location=ACCRA,
        contact_phone="+233241234568",
        business=business,
    )

    assert set(business.providers.all()) == {adenta, tema}


@pytest.mark.django_db
def test_a_business_cannot_be_deleted_out_from_under_a_listing(area):
    """PROTECT, not CASCADE. Deleting the box must never silently take the
    courses, the shop and the enquiries with it."""
    from django.db.models import ProtectedError

    provider = workshop(area)

    with pytest.raises(ProtectedError):
        provider.business.delete()


@pytest.mark.django_db
def test_switching_a_business_off_leaves_the_listing_intact(area):
    """Off is not gone. The listing is still there to come back."""
    provider = workshop(area)

    provider.business.is_active = False
    provider.business.save(update_fields=["is_active"])
    provider.refresh_from_db()

    assert provider.business.is_active is False
    assert Provider.objects.filter(pk=provider.pk).exists()


@pytest.mark.django_db
def test_a_workshop_with_a_trainer_keeps_that_trainer(area):
    """The backfill adds a business. It must not disturb who is on the
    listing, which is the one thing people would notice."""
    provider = workshop(area)
    trainer = account_for_verified_phone(phone="+233201110001", verified_at=timezone.now())
    ProviderMembership.objects.create(
        provider=provider, trainer=trainer, role=ProviderMembership.Role.OWNER
    )

    provider.refresh_from_db()

    assert provider.business is not None
    assert provider.trainer_memberships.get().trainer == trainer


@pytest.mark.django_db
def test_a_workshop_a_field_officer_drafted_has_nobody_on_it(area):
    """Membership is only created by a trainer's own first save, so a listing
    drafted in the back office has none. It still needs a business, and the
    business still has nobody on it -- which is what it already was."""
    provider = workshop(area, name="Sunlight Electricals", slug="sunlight")

    assert provider.business is not None
    assert not provider.trainer_memberships.exists()


@pytest.mark.django_db
def test_two_workshops_with_the_same_name_get_their_own_businesses(area):
    """Names are not unique and never were. Two unrelated workshops called
    the same thing must not be merged into one company by a backfill that
    matched on name."""
    first = workshop(area, name="City Welding", slug="city-welding-adenta")
    second = workshop(area, name="City Welding", slug="city-welding-tema")

    assert first.business_id != second.business_id
    assert Business.objects.filter(name="City Welding").count() == 2


# --------------------------------------------------------------------------
# The backfill itself
#
# It runs once, inside a deploy, over listings that already have people and
# money attached. These are the shapes it has to survive.


# 0027_business_record cannot be written as an `import` statement: a module
# name beginning with a digit is not a Python identifier.
link_orphan_listings = import_module(
    "providers.migrations.0027_business_record"
).link_orphan_listings


def bare(area, name, slug, phone="+233241234567"):
    """A listing with no business, as every listing was before the migration.

    Provider.save now makes one, so there is no ordinary way to create this
    shape any more. A queryset update reaches past the save hook, which is
    the only honest way to reproduce the rows the backfill will actually meet
    on the server.
    """
    provider = Provider.objects.create(
        name=name, slug=slug, area=area, location=ACCRA, contact_phone=phone
    )
    made = provider.business_id
    Provider.objects.filter(pk=provider.pk).update(business=None)
    # The FK is PROTECT, so the link has to go before the business can.
    Business.objects.filter(pk=made).delete()
    provider.refresh_from_db()
    return provider


@pytest.mark.django_db
def test_the_backfill_gives_every_listing_its_own_business(area):
    first = bare(area, "Nii Armah Metal Works", "nii-armah")
    second = bare(area, "VIS Leather and Silk", "vis-leather", "+233241234568")

    made = link_orphan_listings(Business, Provider)

    first.refresh_from_db()
    second.refresh_from_db()
    assert made == 2
    assert first.business.name == "Nii Armah Metal Works"
    assert second.business.name == "VIS Leather and Silk"
    assert first.business_id != second.business_id


@pytest.mark.django_db
def test_the_backfill_does_not_merge_two_workshops_sharing_a_name(area):
    """The failure that would be found only when one owner saw the other's
    shop. Names are not unique, so grouping by name is not an option."""
    first = bare(area, "City Welding", "city-welding-adenta")
    second = bare(area, "City Welding", "city-welding-tema", "+233241234569")

    link_orphan_listings(Business, Provider)

    first.refresh_from_db()
    second.refresh_from_db()
    assert first.business_id != second.business_id


@pytest.mark.django_db
def test_the_backfill_leaves_listings_that_already_have_one(area):
    """It must be safe to run twice: a deploy that half-applied and was run
    again must not give anybody a second business."""
    settled = workshop(area)
    original = settled.business_id
    fresh = bare(area, "Sunlight Electricals", "sunlight", "+233241234570")

    made = link_orphan_listings(Business, Provider)

    settled.refresh_from_db()
    fresh.refresh_from_db()
    assert made == 1
    assert settled.business_id == original
    assert fresh.business_id is not None

    # And a third run changes nothing at all.
    assert link_orphan_listings(Business, Provider) == 0


@pytest.mark.django_db
def test_the_backfill_keeps_the_trainer_on_the_listing(area):
    """The one thing a workshop owner would notice. The business is added
    beside the membership, never in place of it."""
    provider = bare(area, "Nii Armah Metal Works", "nii-armah")
    trainer = account_for_verified_phone(phone="+233201110002", verified_at=timezone.now())
    ProviderMembership.objects.create(
        provider=provider, trainer=trainer, role=ProviderMembership.Role.OWNER
    )

    link_orphan_listings(Business, Provider)

    provider.refresh_from_db()
    assert provider.business is not None
    assert provider.trainer_memberships.get().trainer == trainer


@pytest.mark.django_db
def test_the_backfill_handles_a_listing_nobody_submitted(area):
    """A field officer's draft has no membership at all. It still gets a
    business, with nobody on it."""
    provider = bare(area, "Sunlight Electricals", "sunlight")

    link_orphan_listings(Business, Provider)

    provider.refresh_from_db()
    assert provider.business is not None
    assert not provider.trainer_memberships.exists()


@pytest.mark.django_db
def test_the_backfill_does_nothing_on_an_empty_database(db):
    assert link_orphan_listings(Business, Provider) == 0


@pytest.mark.django_db
def test_a_listing_made_after_the_migration_still_gets_one(area):
    """The backfill only covers what existed. Without this, every listing
    created afterwards -- by the wizard, the back office, a command -- would
    have no business, and would be unreachable once people move onto it."""
    provider = Provider.objects.create(
        name="Fresh Workshop",
        slug="fresh-workshop",
        area=area,
        location=ACCRA,
        contact_phone="+233241234567",
    )

    assert provider.business is not None
    assert provider.business.name == "Fresh Workshop"


@pytest.mark.django_db
def test_an_ordinary_edit_does_not_make_a_second_business(area):
    provider = workshop(area)
    original = provider.business_id

    provider.name = "Renamed"
    provider.save(update_fields=["name", "updated_at"])
    provider.refresh_from_db()

    assert provider.business_id == original
    assert Business.objects.count() == 1
