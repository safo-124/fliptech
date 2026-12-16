"""The team endpoints, through the HTTP boundary.

The module tests cover what the rules are. These cover who is allowed to ask:
the line between an owner and a manager is money and people, and a manager who
could invite or remove would be an owner by another name.

The second thing held here is that accepting works with no listing of your
own. Somebody invited to help at a workshop usually has none, and meeting the
sign-up wizard first would be the wrong way round.
"""

import pytest
from django.urls import reverse

from providers.models import Provider, ProviderInvite, ProviderMembership
from providers.team import accept_invite, invite_colleague
from providers.tests.test_trainer_api import (  # noqa: F401
    authenticated_csrf,
    catalogue,
    csrf_client,
    login_trainer,
    profile_payload,
)
from providers.trainer_auth import account_for_verified_phone

JSON = "application/json"
COLLEAGUE = "+233201112233"


@pytest.fixture
def owner(csrf_client, monkeypatch, catalogue):  # noqa: F811
    """A signed-in trainer who owns a published listing."""
    login_trainer(csrf_client, monkeypatch)
    headers = authenticated_csrf(csrf_client)
    saved = csrf_client.put(
        reverse("trainer-profile"), profile_payload(catalogue), content_type=JSON, **headers
    )
    assert saved.status_code == 200, saved.content
    Provider.objects.update(status=Provider.Status.PUBLISHED)
    return csrf_client, headers


def test_an_owner_sees_the_team_and_can_invite(owner):
    client, headers = owner

    sent = client.post(
        reverse("trainer-team-invites"), {"phone": COLLEAGUE}, content_type=JSON, **headers
    )

    assert sent.status_code == 201, sent.content
    page = client.get(reverse("trainer-team"), **headers)
    assert page.status_code == 200
    body = page.json()
    assert len(body["members"]) == 1
    assert body["members"][0]["is_owner"] is True
    assert [i["phone"] for i in body["invites"]] == [COLLEAGUE]


def test_an_owner_can_withdraw_an_invitation(owner):
    client, headers = owner
    sent = client.post(
        reverse("trainer-team-invites"), {"phone": COLLEAGUE}, content_type=JSON, **headers
    )
    invite_id = sent.json()["id"]

    gone = client.delete(
        reverse("trainer-team-invite", args=[invite_id]), content_type=JSON, **headers
    )

    assert gone.status_code == 204
    assert client.get(reverse("trainer-team"), **headers).json()["invites"] == []


def test_inviting_the_same_number_twice_is_refused(owner):
    client, headers = owner
    client.post(reverse("trainer-team-invites"), {"phone": COLLEAGUE}, content_type=JSON, **headers)

    again = client.post(
        reverse("trainer-team-invites"), {"phone": COLLEAGUE}, content_type=JSON, **headers
    )

    assert again.status_code == 409, again.content


def test_a_bad_number_is_refused_before_anything_is_written(owner):
    client, headers = owner

    sent = client.post(
        reverse("trainer-team-invites"), {"phone": "not a number"}, content_type=JSON, **headers
    )

    assert sent.status_code == 400
    assert not ProviderInvite.objects.exists()


def test_signed_out_nobody_reads_the_team(owner):
    client, headers = owner
    client.post(reverse("trainer-logout"), content_type=JSON, **headers)

    page = client.get(reverse("trainer-team"))

    assert page.status_code in (401, 403)


def test_an_invited_colleague_accepts_with_no_listing_of_their_own(owner, monkeypatch):
    """The whole point: they have no workshop, and must not need one first."""
    client, headers = owner
    sent = client.post(
        reverse("trainer-team-invites"), {"phone": COLLEAGUE}, content_type=JSON, **headers
    )
    invite_id = sent.json()["id"]
    client.post(reverse("trainer-logout"), content_type=JSON, **headers)

    login_trainer(client, monkeypatch, phone=COLLEAGUE)
    their_headers = authenticated_csrf(client)

    waiting = client.get(reverse("trainer-invitations"), **their_headers)
    assert waiting.status_code == 200, waiting.content
    assert [i["id"] for i in waiting.json()["results"]] == [invite_id]

    taken = client.post(
        reverse("trainer-invitation-accept", args=[invite_id]),
        content_type=JSON,
        **their_headers,
    )

    assert taken.status_code == 200, taken.content
    assert taken.json()["role"] == ProviderMembership.Role.MANAGER
    assert client.get(reverse("trainer-invitations"), **their_headers).json()["results"] == []


def test_a_manager_cannot_invite_or_remove_anyone(owner, monkeypatch):
    """A manager who could do this would be an owner by another name."""
    client, headers = owner
    provider = Provider.objects.get()
    colleague = account_for_verified_phone(
        phone=COLLEAGUE, verified_at=ProviderMembership.objects.first().created_at
    )
    invite = invite_colleague(
        provider=provider, phone=COLLEAGUE, invited_by=ProviderMembership.objects.first().trainer
    )
    accept_invite(invite_id=invite.pk, account=colleague)
    client.post(reverse("trainer-logout"), content_type=JSON, **headers)

    login_trainer(client, monkeypatch, phone=COLLEAGUE)
    their_headers = authenticated_csrf(client)

    # They now resolve the workshop -- that is the point of the resolver -- and
    # are refused at the role instead. 403, not 404: there is no secret about
    # whether this workshop exists, only about what they may do to it.
    assert client.get(reverse("trainer-team"), **their_headers).status_code == 403
    invited = client.post(
        reverse("trainer-team-invites"),
        {"phone": "+233555667788"},
        content_type=JSON,
        **their_headers,
    )
    assert invited.status_code == 403
    assert ProviderInvite.objects.filter(phone="+233555667788").count() == 0


def test_the_owner_cannot_be_removed_through_the_api(owner):
    client, headers = owner
    membership = ProviderMembership.objects.get()

    refused = client.delete(
        reverse("trainer-team-member", args=[membership.pk]), content_type=JSON, **headers
    )

    assert refused.status_code == 409, refused.content
    assert ProviderMembership.objects.filter(pk=membership.pk).exists()


def test_an_owner_takes_a_manager_off(owner, monkeypatch):
    client, headers = owner
    provider = Provider.objects.get()
    owner_account = ProviderMembership.objects.get().trainer
    colleague = account_for_verified_phone(
        phone=COLLEAGUE, verified_at=ProviderMembership.objects.first().created_at
    )
    invite = invite_colleague(provider=provider, phone=COLLEAGUE, invited_by=owner_account)
    membership, _created = accept_invite(invite_id=invite.pk, account=colleague)

    gone = client.delete(
        reverse("trainer-team-member", args=[membership.pk]), content_type=JSON, **headers
    )

    assert gone.status_code == 204
    assert not ProviderMembership.objects.filter(pk=membership.pk).exists()
    assert ProviderMembership.objects.filter(provider=provider).count() == 1


def test_a_manager_who_owns_their_own_yard_invites_only_to_that_one(owner, monkeypatch, catalogue):  # noqa: F811
    """The interesting case, because they do resolve a workshop -- just not this one.

    Somebody runs their own place and helps at a relative's. Every owner-only
    endpoint resolves the workshop they OWN, so an invite they send lands on
    their own yard and can never reach the one they merely manage.
    """
    client, headers = owner
    theirs = Provider.objects.get()
    owner_account = ProviderMembership.objects.get().trainer
    colleague = account_for_verified_phone(
        phone=COLLEAGUE, verified_at=ProviderMembership.objects.first().created_at
    )
    invite = invite_colleague(provider=theirs, phone=COLLEAGUE, invited_by=owner_account)
    accept_invite(invite_id=invite.pk, account=colleague)
    client.post(reverse("trainer-logout"), content_type=JSON, **headers)

    # Now they build their own listing, so they own one and manage another.
    login_trainer(client, monkeypatch, phone=COLLEAGUE)
    their_headers = authenticated_csrf(client)
    saved = client.put(
        reverse("trainer-profile"),
        profile_payload(
            catalogue,
            name="Kojo Welding",
            full_name="Kojo Mensah",
            owner_name="Kojo Mensah",
            # Their own card. The model refuses one already on another
            # account, which is exactly right and would fail this setup.
            id_document_number="GHA-000333444-5",
            contact_phone="+233240000002",
        ),
        content_type=JSON,
        **their_headers,
    )
    assert saved.status_code == 200, saved.content
    own_yard = Provider.objects.exclude(pk=theirs.pk).get()

    page = client.get(reverse("trainer-team"), **their_headers)
    assert page.status_code == 200, page.content
    assert page.json()["workshop"] == own_yard.name

    client.post(
        reverse("trainer-team-invites"),
        {"phone": "+233555667788"},
        content_type=JSON,
        **their_headers,
    )

    assert ProviderInvite.objects.filter(phone="+233555667788", provider=own_yard).count() == 1
    assert ProviderInvite.objects.filter(phone="+233555667788", provider=theirs).count() == 0
