"""A listing with nobody on it, and how somebody gets on it.

Two of these are live in production. A field officer drafted them from a site
visit, the workshop never signed up, and they are published: trainees are
being sent to them, and there is no account that can correct a fee, answer
through the portal, clear the 90-day check or ask for the listing to come
down. The only fix was database access, because the membership inline is
read-only on purpose -- so that staff cannot move one person's workshop to
another.

What these hold is that the new route keeps that rule rather than spending it.
Staff write an *offer*; the owner claims it by signing in, which is the proof
every other trainer gives. Nothing a staff member does here puts a person on a
workshop.
"""

from datetime import timedelta

import pytest
from django.contrib.gis.geos import Point
from django.db.utils import IntegrityError
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from geography.models import Area, Region
from providers import owner_messages, queues
from providers.models import Provider, ProviderInvite, ProviderMembership
from providers.team import TeamError, accept_invite, offer_ownership
from providers.tests.test_trainer_api import (  # noqa: F401
    authenticated_csrf,
    csrf_client,
    login_trainer,
)
from providers.trainer_auth import account_for_verified_phone

ACCRA = Point(-0.1870, 5.6037, srid=4326)
OWNER_PHONE = "+233241112200"
OTHER_PHONE = "+233241112201"


@pytest.fixture
def area(db):
    region = Region.objects.create(name="Greater Accra", slug="greater-accra")
    return Area.objects.create(region=region, name="Adenta", slug="adenta", centroid=ACCRA)


@pytest.fixture
def officer(django_user_model):
    return django_user_model.objects.create_user("officer", is_staff=True)


def workshop(area, *, name="Nii Armah Metal Works", slug="nii-armah", published=True):
    return Provider.objects.create(
        name=name,
        slug=slug,
        area=area,
        location=ACCRA,
        contact_phone="+233241234567",
        status=Provider.Status.PUBLISHED if published else Provider.Status.DRAFT,
    )


def person(phone):
    return account_for_verified_phone(phone=phone, verified_at=timezone.now())


def put_on(provider, account, role=ProviderMembership.Role.OWNER):
    return ProviderMembership.objects.create(provider=provider, trainer=account, role=role)


# --------------------------------------------------------------------------
# Finding them


@pytest.mark.django_db
def test_the_queue_finds_a_published_listing_nobody_can_reach(area):
    stranded = workshop(area)
    draft = workshop(area, name="Half Written", slug="half-written", published=False)
    claimed = workshop(area, name="Claimed", slug="claimed")
    put_on(claimed, person(OWNER_PHONE))

    found = set(queues.QUEUES_BY_KEY["nobody_on_it"].queryset().values_list("pk", flat=True))

    assert found == {stranded.pk}
    # A draft with nobody on it is an officer still writing, not a problem.
    assert draft.pk not in found
    assert claimed.pk not in found


# --------------------------------------------------------------------------
# Offering


@pytest.mark.django_db
def test_an_offer_names_the_officer_and_not_a_trainer(area, officer):
    stranded = workshop(area)

    offer = offer_ownership(provider=stranded, phone=OWNER_PHONE, staff_user=officer)

    assert offer.role == ProviderMembership.Role.OWNER
    assert offer.offered_by_staff == officer
    assert offer.invited_by is None
    assert offer.is_from_staff is True
    assert offer.is_live is True
    # And nobody is on the workshop yet. That is the whole property.
    assert not ProviderMembership.objects.filter(provider=stranded).exists()


@pytest.mark.django_db
def test_a_listing_that_already_has_an_owner_cannot_be_offered(area, officer):
    claimed = workshop(area)
    put_on(claimed, person(OWNER_PHONE))

    with pytest.raises(TeamError, match="already has an owner"):
        offer_ownership(provider=claimed, phone=OTHER_PHONE, staff_user=officer)

    assert not ProviderInvite.objects.exists()


@pytest.mark.django_db
def test_a_number_already_on_the_workshop_is_not_offered_it_again(area, officer):
    provider = workshop(area)
    put_on(provider, person(OWNER_PHONE), ProviderMembership.Role.MANAGER)

    with pytest.raises(TeamError, match="already on this workshop"):
        offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)


@pytest.mark.django_db
def test_one_listing_is_not_offered_to_two_numbers_at_once(area, officer):
    """Otherwise both could pass the owner check in accept_invite before the
    membership constraint refused the second with a 500 -- to somebody doing
    exactly what they were asked."""
    provider = workshop(area)
    offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)

    with pytest.raises(TeamError, match="Withdraw that offer first"):
        offer_ownership(provider=provider, phone=OTHER_PHONE, staff_user=officer)

    assert ProviderInvite.objects.count() == 1


@pytest.mark.django_db
def test_offering_again_after_one_lapses_is_the_ordinary_thing(area, officer):
    """A fortnight's silence is usually a phone that went unchecked."""
    provider = workshop(area)
    first = offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)
    ProviderInvite.objects.filter(pk=first.pk).update(expires_at=timezone.now() - timedelta(days=1))

    second = offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)

    assert second.pk != first.pk
    assert second.is_live is True
    first.refresh_from_db()
    assert first.revoked_at is not None


@pytest.mark.django_db
def test_every_offer_has_a_sender(area):
    """An invitation from nobody is one a person cannot weigh up, and this one
    offers a whole workshop."""
    provider = workshop(area)

    with pytest.raises(IntegrityError):
        ProviderInvite.objects.create(provider=provider, phone=OWNER_PHONE)


@pytest.mark.django_db
def test_an_offer_cannot_come_from_an_owner_and_the_back_office_at_once(area, officer):
    provider = workshop(area)
    trainer = person(OTHER_PHONE)
    put_on(provider, trainer)

    with pytest.raises(IntegrityError):
        ProviderInvite.objects.create(
            provider=provider,
            phone=OWNER_PHONE,
            invited_by=trainer,
            offered_by_staff=officer,
        )


# --------------------------------------------------------------------------
# Claiming


@pytest.mark.django_db
def test_signing_in_is_the_whole_of_the_proof(area, officer):
    provider = workshop(area)
    offer = offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)
    # The account exists from the moment the number is verified, which is what
    # a sign-in does. Before that there is nothing to attach a workshop to --
    # the reason staff could not simply be given a field to fill in.
    claimant = person(OWNER_PHONE)

    membership, created = accept_invite(invite_id=offer.pk, account=claimant)

    assert created is True
    assert membership.role == ProviderMembership.Role.OWNER
    assert membership.provider == provider
    offer.refresh_from_db()
    assert offer.accepted_at is not None


@pytest.mark.django_db
def test_a_claim_is_refused_if_the_workshop_gained_an_owner_meanwhile(area, officer):
    """A fortnight is long enough for the owner to have signed up the ordinary
    way, and the constraint would otherwise turn that into a 500."""
    provider = workshop(area)
    offer = offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)
    put_on(provider, person(OTHER_PHONE))

    with pytest.raises(TeamError, match="already has an owner"):
        accept_invite(invite_id=offer.pk, account=person(OWNER_PHONE))


@pytest.mark.django_db
def test_somebody_who_already_owns_a_workshop_is_told_why_not(area, officer):
    provider = workshop(area)
    offer = offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)
    claimant = person(OWNER_PHONE)
    put_on(workshop(area, name="Their Own", slug="their-own"), claimant)

    with pytest.raises(TeamError, match="own only one"):
        accept_invite(invite_id=offer.pk, account=claimant)


@pytest.mark.django_db
def test_a_manager_offered_ownership_is_not_quietly_promoted(area, officer):
    """Reachable only by a race, since the offer refuses a number already on
    the workshop -- but a silent promotion is the wrong way to lose it."""
    provider = workshop(area)
    offer = offer_ownership(provider=provider, phone=OWNER_PHONE, staff_user=officer)
    claimant = person(OWNER_PHONE)
    put_on(provider, claimant, ProviderMembership.Role.MANAGER)

    membership, created = accept_invite(invite_id=offer.pk, account=claimant)

    assert created is False
    assert membership.role == ProviderMembership.Role.MANAGER


# --------------------------------------------------------------------------
# End to end, which is the point


@pytest.mark.django_db
def test_an_officer_offers_it_and_the_owner_walks_in(area, officer, csrf_client, monkeypatch):  # noqa: F811
    """Stranded, offered, claimed, reachable.

    Reachable is the part that matters: before the resolver, a membership
    changed nothing anybody could see.
    """
    stranded = workshop(area)
    offer_ownership(provider=stranded, phone=OWNER_PHONE, staff_user=officer)

    login_trainer(csrf_client, monkeypatch, phone=OWNER_PHONE)
    headers = authenticated_csrf(csrf_client)

    waiting = csrf_client.get(reverse("trainer-invitations"), **headers).json()["results"]
    assert len(waiting) == 1
    assert waiting[0]["workshop"] == stranded.name
    assert waiting[0]["is_ownership"] is True
    assert waiting[0]["from_staff"] is True
    # The brand, not the officer's name: a trainer has no way to know who Ama
    # from operations is, but can check "Fliptech visited us" against memory.
    assert waiting[0]["invited_by"] == "Fliptech"

    taken = csrf_client.post(
        reverse("trainer-invitation-accept", args=[waiting[0]["id"]]),
        content_type="application/json",
        **headers,
    )
    assert taken.status_code == 200, taken.content
    assert taken.json()["role"] == ProviderMembership.Role.OWNER

    me = csrf_client.get(reverse("trainer-session-me")).json()
    assert me["profile"]["id"] == stranded.pk
    assert me["role"] == ProviderMembership.Role.OWNER
    # The owner-only half answers to them now, which is what reachable means:
    # they can send it for review, set where money goes, and invite help.
    assert csrf_client.get(reverse("trainer-team"), **headers).status_code == 200
    assert queues.QUEUES_BY_KEY["nobody_on_it"].count() == 0


# --------------------------------------------------------------------------
# The back-office route itself


@pytest.fixture
def staff_groups(db):
    from django.contrib.auth.models import Group
    from django.core.management import call_command

    call_command("setup_groups", verbosity=0)
    return {
        "officer": Group.objects.get(name="Field officer"),
        "lead": Group.objects.get(name="Operations lead"),
    }


@pytest.mark.django_db
def test_the_action_asks_before_it_writes_anything(client, django_user_model, area, staff_groups):
    stranded = workshop(area)
    lead = django_user_model.objects.create_user("lead", is_staff=True)
    lead.groups.add(staff_groups["lead"])
    client.force_login(lead)

    asked = client.post(
        reverse("admin:providers_provider_changelist"),
        {"action": "offer_ownership", "_selected_action": [stranded.pk]},
    )

    assert asked.status_code == 200
    assert b"Send the offer" in asked.content
    assert not ProviderInvite.objects.exists()


@pytest.mark.django_db
def test_a_lead_sends_the_offer_and_nobody_is_put_on_the_workshop(
    client, django_user_model, area, staff_groups
):
    stranded = workshop(area)
    lead = django_user_model.objects.create_user("lead", is_staff=True)
    lead.groups.add(staff_groups["lead"])
    client.force_login(lead)

    client.post(
        reverse("admin:providers_provider_changelist"),
        {
            "action": "offer_ownership",
            "_selected_action": [stranded.pk],
            "apply": "1",
            "phone": OWNER_PHONE,
            "confirm": "on",
        },
    )

    offer = ProviderInvite.objects.get()
    assert offer.provider == stranded
    assert offer.role == ProviderMembership.Role.OWNER
    assert offer.offered_by_staff == lead
    assert not ProviderMembership.objects.exists()


@pytest.mark.django_db
def test_the_officer_is_handed_a_way_to_tell_the_owner(
    client, django_user_model, area, staff_groups
):
    """An offer nobody is told about just lapses. Nothing is sent for them --
    business-initiated WhatsApp needs the Cloud API -- so what they get is a
    wa.me link to the number, as enquiry alerts already work."""
    stranded = workshop(area)
    lead = django_user_model.objects.create_user("lead", is_staff=True)
    lead.groups.add(staff_groups["lead"])
    client.force_login(lead)

    sent = client.post(
        reverse("admin:providers_provider_changelist"),
        {
            "action": "offer_ownership",
            "_selected_action": [stranded.pk],
            "apply": "1",
            "phone": OWNER_PHONE,
            "confirm": "on",
        },
        follow=True,
    )

    note = str(list(sent.context["messages"])[0])
    assert "wa.me/233241112200" in note
    # The message itself says what it is for, and does not open with an offer
    # of ownership, which is not a sentence anybody expects about their own
    # yard.
    text = owner_messages.claim_message(stranded)
    assert stranded.name in text
    assert "no account is attached to it yet" in text


@pytest.mark.django_db
def test_a_field_officer_cannot_offer_a_listing_to_a_number(
    client, django_user_model, area, staff_groups
):
    """They can already edit every field on it. Handing it over brings the
    shop, the payouts and the course money, which is a lead's decision -- and
    a number an officer could type is their own."""
    stranded = workshop(area)
    officer = django_user_model.objects.create_user("field", is_staff=True)
    officer.groups.add(staff_groups["officer"])
    client.force_login(officer)

    client.post(
        reverse("admin:providers_provider_changelist"),
        {
            "action": "offer_ownership",
            "_selected_action": [stranded.pk],
            "apply": "1",
            "phone": OWNER_PHONE,
            "confirm": "on",
        },
    )

    assert not ProviderInvite.objects.exists()


@pytest.mark.django_db
def test_several_listings_at_once_is_refused_rather_than_guessed_at(
    client, django_user_model, area, staff_groups
):
    first = workshop(area)
    second = workshop(area, name="Second Yard", slug="second-yard")
    lead = django_user_model.objects.create_user("lead", is_staff=True)
    lead.groups.add(staff_groups["lead"])
    client.force_login(lead)

    client.post(
        reverse("admin:providers_provider_changelist"),
        {"action": "offer_ownership", "_selected_action": [first.pk, second.pk]},
    )

    assert not ProviderInvite.objects.exists()


@pytest.mark.django_db
def test_the_confirmation_tick_is_not_decoration(client, django_user_model, area, staff_groups):
    """Left unticked, the page comes back rather than the offer going out."""
    stranded = workshop(area)
    lead = django_user_model.objects.create_user("lead", is_staff=True)
    lead.groups.add(staff_groups["lead"])
    client.force_login(lead)

    again = client.post(
        reverse("admin:providers_provider_changelist"),
        {
            "action": "offer_ownership",
            "_selected_action": [stranded.pk],
            "apply": "1",
            "phone": OWNER_PHONE,
        },
    )

    assert again.status_code == 200
    assert not ProviderInvite.objects.exists()


@pytest.mark.django_db
def test_staff_still_cannot_put_a_person_on_a_workshop_by_hand(
    client, django_user_model, area, staff_groups
):
    """The read-only inline is the rule this whole route exists to keep."""
    from django.contrib import admin as django_admin

    from providers.admin import ProviderAdmin

    lead = django_user_model.objects.create_user("lead", is_staff=True)
    lead.groups.add(staff_groups["lead"])
    request = RequestFactory().get("/back-office/")
    request.user = lead
    model_admin = ProviderAdmin(Provider, django_admin.site)

    inlines = {
        type(inline).__name__: inline for inline in model_admin.get_inline_instances(request)
    }

    # Visible at all, which until now it was not: neither group held
    # view_providermembership, so the inline the change form describes as the
    # first thing a reviewer wants was shown to superusers only.
    memberships = inlines["ProviderMembershipInline"]
    assert memberships.has_add_permission(request) is False
    assert memberships.has_change_permission(request) is False
    assert memberships.has_delete_permission(request) is False
    # And an offer cannot be typed straight into the table either: that would
    # skip every refusal above.
    assert inlines["ProviderInviteInline"].has_add_permission(request) is False
