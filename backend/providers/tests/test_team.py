"""Inviting somebody onto a workshop, and taking them off again.

The model allows a second person; this is the part that creates one. An invite
is addressed to a phone number and carries no code of its own, because the
ordinary sign-in already proves the number. So the things worth holding down
are the ones that do not come free: it lapses, it can be withdrawn, it is
taken once and once only, and the owner can never be removed.
"""

from datetime import timedelta

import pytest
from django.contrib.gis.geos import Point
from django.db.utils import IntegrityError
from django.utils import timezone

from geography.models import Area, Region
from providers.models import INVITE_VALID_DAYS, Provider, ProviderInvite, ProviderMembership
from providers.team import (
    TeamError,
    accept_invite,
    invite_colleague,
    invites_waiting_for,
    is_owner,
    live_invites_for,
    members_of,
    remove_member,
    revoke_invite,
)
from providers.trainer_auth import account_for_verified_phone

ACCRA = Point(-0.1870, 5.6037, srid=4326)

MABEL = "+233241234567"
KOJO = "+233201112233"
AKUA = "+233555667788"


@pytest.fixture
def area(db):
    region = Region.objects.create(name="Greater Accra", slug="greater-accra")
    return Area.objects.create(region=region, name="Adenta", slug="adenta", centroid=ACCRA)


def workshop(area, name="Nii Armah Metal Works", slug="nii-armah"):
    return Provider.objects.create(
        name=name, slug=slug, area=area, location=ACCRA, contact_phone=MABEL
    )


def person(phone):
    return account_for_verified_phone(phone=phone, verified_at=timezone.now())


def owned(area, **kwargs):
    """A workshop with Mabel owning it, which is the ordinary starting state."""
    provider = workshop(area, **kwargs)
    mabel = person(MABEL)
    ProviderMembership.objects.create(
        provider=provider, trainer=mabel, role=ProviderMembership.Role.OWNER
    )
    return provider, mabel


def test_an_owner_can_invite_a_colleague(area):
    provider, mabel = owned(area)

    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    assert invite.is_live
    assert invite.role == ProviderMembership.Role.MANAGER
    assert list(live_invites_for(provider)) == [invite]


def test_an_invite_lapses_on_its_own(area):
    """A number typed by hand must not be a live key to a workshop for ever."""
    provider, mabel = owned(area)

    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    expected = timezone.now() + timedelta(days=INVITE_VALID_DAYS)
    assert abs((invite.expires_at - expected).total_seconds()) < 60

    invite.expires_at = timezone.now() - timedelta(seconds=1)
    invite.save(update_fields=["expires_at"])

    assert not invite.is_live
    assert list(live_invites_for(provider)) == []
    assert list(invites_waiting_for(KOJO)) == []


def test_accepting_puts_them_on_the_workshop_as_a_manager(area):
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    kojo = person(KOJO)

    membership, created = accept_invite(invite_id=invite.pk, account=kojo)

    assert created
    assert membership.role == ProviderMembership.Role.MANAGER
    assert membership.provider == provider
    assert {m.trainer for m in members_of(provider)} == {mabel, kojo}


def test_the_owner_is_still_the_only_owner_afterwards(area):
    """Everything trainer-facing reads role=OWNER. A manager must not shift it."""
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    kojo = person(KOJO)
    accept_invite(invite_id=invite.pk, account=kojo)

    assert is_owner(mabel, provider)
    assert not is_owner(kojo, provider)
    owners = ProviderMembership.objects.filter(
        provider=provider, role=ProviderMembership.Role.OWNER
    )
    assert owners.count() == 1


def test_an_invite_is_taken_once(area):
    """Two taps on a slow connection are one acceptance, not two memberships."""
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    kojo = person(KOJO)

    accept_invite(invite_id=invite.pk, account=kojo)
    with pytest.raises(TeamError):
        accept_invite(invite_id=invite.pk, account=kojo)

    assert ProviderMembership.objects.filter(provider=provider, trainer=kojo).count() == 1


def test_somebody_elses_invite_cannot_be_taken(area):
    """Addressed to a number, and only that number may answer it."""
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    akua = person(AKUA)

    with pytest.raises(TeamError):
        accept_invite(invite_id=invite.pk, account=akua)

    assert not ProviderMembership.objects.filter(provider=provider, trainer=akua).exists()


def test_a_withdrawn_invite_cannot_be_taken(area):
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    revoke_invite(invite)
    kojo = person(KOJO)

    with pytest.raises(TeamError):
        accept_invite(invite_id=invite.pk, account=kojo)


def test_a_lapsed_invite_cannot_be_taken(area):
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    ProviderInvite.objects.filter(pk=invite.pk).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    kojo = person(KOJO)

    with pytest.raises(TeamError):
        accept_invite(invite_id=invite.pk, account=kojo)


def test_inviting_the_same_number_twice_is_refused(area):
    """A double-click is not a second invitation."""
    provider, mabel = owned(area)
    invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    with pytest.raises(TeamError):
        invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    assert live_invites_for(provider).count() == 1


def test_a_lapsed_invite_can_be_sent_again(area):
    """After a fortnight's silence, inviting again is the ordinary thing to do."""
    provider, mabel = owned(area)
    first = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    ProviderInvite.objects.filter(pk=first.pk).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )

    second = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    assert second.pk != first.pk
    assert second.is_live
    assert list(live_invites_for(provider)) == [second]


def test_the_database_refuses_two_live_invites_to_one_number(area):
    """The guard above is a message; this is the thing that actually holds."""
    provider, mabel = owned(area)
    invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    with pytest.raises(IntegrityError):
        ProviderInvite.objects.create(
            provider=provider,
            phone=KOJO,
            role=ProviderMembership.Role.MANAGER,
            invited_by=mabel,
            expires_at=timezone.now() + timedelta(days=1),
        )


def test_somebody_already_on_the_workshop_is_not_invited_again(area):
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    accept_invite(invite_id=invite.pk, account=person(KOJO))

    with pytest.raises(TeamError):
        invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)


def test_the_owner_cannot_be_invited_to_their_own_workshop(area):
    provider, mabel = owned(area)

    with pytest.raises(TeamError):
        invite_colleague(provider=provider, phone=MABEL, invited_by=mabel)


def test_an_invite_is_waiting_when_that_number_signs_in(area):
    """No code of its own: the sign-in already proved the number."""
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)

    waiting = list(invites_waiting_for(KOJO))

    assert waiting == [invite]
    assert waiting[0].provider == provider
    assert list(invites_waiting_for(AKUA)) == []


def test_a_manager_can_be_taken_off(area):
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    membership, _created = accept_invite(invite_id=invite.pk, account=person(KOJO))

    remove_member(provider=provider, membership_id=membership.pk)

    assert {m.trainer for m in members_of(provider)} == {mabel}


def test_the_owner_cannot_be_taken_off(area):
    """Deleting it would strand the listing again, which is the bug being closed."""
    provider, mabel = owned(area)
    owner_membership = ProviderMembership.objects.get(
        provider=provider, role=ProviderMembership.Role.OWNER
    )

    with pytest.raises(TeamError):
        remove_member(provider=provider, membership_id=owner_membership.pk)

    assert ProviderMembership.objects.filter(pk=owner_membership.pk).exists()


def test_a_manager_of_one_workshop_may_own_another(area):
    """Somebody runs their own yard and helps at a relative's. A real case."""
    theirs, mabel = owned(area)
    kojo = person(KOJO)
    own_yard = workshop(area, name="Kojo Welding", slug="kojo-welding")
    ProviderMembership.objects.create(
        provider=own_yard, trainer=kojo, role=ProviderMembership.Role.OWNER
    )

    invite = invite_colleague(provider=theirs, phone=KOJO, invited_by=mabel)
    accept_invite(invite_id=invite.pk, account=kojo)

    assert is_owner(kojo, own_yard)
    assert not is_owner(kojo, theirs)
    assert kojo.memberships.count() == 2


def test_a_taken_invite_cannot_be_withdrawn(area):
    provider, mabel = owned(area)
    invite = invite_colleague(provider=provider, phone=KOJO, invited_by=mabel)
    accept_invite(invite_id=invite.pk, account=person(KOJO))
    invite.refresh_from_db()

    with pytest.raises(TeamError):
        revoke_invite(invite)
