"""The listing a trainer resolves, and what their seat on it lets them do.

The invitation in test_team_api gave a colleague a membership. On its own that
membership changed nothing anyone could see: every trainer endpoint resolved
the listing with one owner-only query, so a manager met "create your workshop"
however many invitations they had accepted. These are the tests that the seat
is now real -- and, just as much, that it stops where it is supposed to.

The line is money and people. A manager keeps the workshop current: enquiries,
courses, photographs, "these fees are still right". A manager does not put a
name and an ID card behind the listing, does not send it for review, and does
not invite or remove anybody.
"""

import pytest
from django.urls import reverse

from providers.models import Provider, ProviderMembership
from providers.team import accept_invite, invite_colleague, remove_member
from providers.tests.test_trainer_api import (  # noqa: F401
    authenticated_csrf,
    catalogue,
    csrf_client,
    login_trainer,
    profile_payload,
)
from providers.trainer_auth import account_for_verified_phone
from providers.workspace import SESSION_KEY

JSON = "application/json"
COLLEAGUE = "+233201112233"


def _own_listing(client, catalogue, **overrides):  # noqa: F811
    saved = client.put(
        reverse("trainer-profile"),
        profile_payload(catalogue, **overrides),
        content_type=JSON,
        **authenticated_csrf(client),
    )
    assert saved.status_code == 200, saved.content


@pytest.fixture
def workshop_with_a_manager(csrf_client, monkeypatch, catalogue):  # noqa: F811
    """A published listing, and a colleague signed in as its manager.

    Returns (client, headers) for the colleague's session. The owner has
    signed out by then, so nothing here is reachable by owning anything.
    """
    login_trainer(csrf_client, monkeypatch)
    _own_listing(csrf_client, catalogue)
    Provider.objects.update(status=Provider.Status.PUBLISHED)
    provider = Provider.objects.get()
    owner_account = ProviderMembership.objects.get().trainer

    colleague = account_for_verified_phone(phone=COLLEAGUE, verified_at=provider.created_at)
    invite = invite_colleague(provider=provider, phone=COLLEAGUE, invited_by=owner_account)
    accept_invite(invite_id=invite.pk, account=colleague)

    csrf_client.post(
        reverse("trainer-logout"), content_type=JSON, **authenticated_csrf(csrf_client)
    )
    login_trainer(csrf_client, monkeypatch, phone=COLLEAGUE)
    return csrf_client, authenticated_csrf(csrf_client), provider


# --------------------------------------------------------------------------
# What the seat is for


@pytest.mark.django_db
def test_a_manager_resolves_the_workshop_they_were_invited_to(workshop_with_a_manager):
    """Without this one, nothing else in the file can be true."""
    client, _headers, provider = workshop_with_a_manager

    me = client.get(reverse("trainer-session-me")).json()

    assert me["authenticated"] is True
    assert me["role"] == ProviderMembership.Role.MANAGER
    assert me["profile"] is not None
    assert me["profile"]["id"] == provider.pk
    assert [space["id"] for space in me["workspaces"]] == [provider.pk]


@pytest.mark.django_db
def test_a_manager_reads_the_dashboard_and_the_enquiries(workshop_with_a_manager):
    client, headers, _provider = workshop_with_a_manager

    assert client.get(reverse("trainer-own-dashboard"), **headers).status_code == 200
    assert client.get(reverse("trainer-own-enquiries"), **headers).status_code == 200


@pytest.mark.django_db
def test_a_manager_reads_the_courses(workshop_with_a_manager):
    client, headers, _provider = workshop_with_a_manager

    page = client.get(reverse("trainer-courses"), **headers)

    assert page.status_code == 200, page.content


@pytest.mark.django_db
def test_a_manager_confirms_the_fees_are_still_right(workshop_with_a_manager):
    """The drift Section 09 exists to stop is the whole reason for a second
    person: a colleague who can answer the phone but not clear the prompt
    leaves the listing going stale anyway."""
    client, headers, provider = workshop_with_a_manager
    assert provider.last_confirmed_at is None

    confirmed = client.post(reverse("trainer-confirm-listing"), content_type=JSON, **headers)

    assert confirmed.status_code == 200, confirmed.content
    provider.refresh_from_db()
    assert provider.last_confirmed_at is not None


# --------------------------------------------------------------------------
# Where the seat stops


@pytest.mark.django_db
def test_a_manager_is_not_asked_for_an_ID_card(workshop_with_a_manager):
    """The checklist is the owner's claim, computed against the owner's
    account. Shown to a manager it asks the wrong person for a document and
    calls a published listing unfinished."""
    client, headers, _provider = workshop_with_a_manager

    page = client.get(reverse("trainer-profile"), **headers).json()

    assert page["role"] == ProviderMembership.Role.MANAGER
    assert page["blockers"] is None
    assert page["blockers_without_declarations"] is None
    assert page["declarations_needed"] is None


@pytest.mark.django_db
def test_a_manager_cannot_send_the_listing_for_review(workshop_with_a_manager):
    client, headers, provider = workshop_with_a_manager
    Provider.objects.update(status=Provider.Status.DRAFT)

    sent = client.post(reverse("trainer-profile-submit"), content_type=JSON, **headers)

    assert sent.status_code == 403, sent.content
    provider.refresh_from_db()
    assert provider.status == Provider.Status.DRAFT


@pytest.mark.django_db
def test_a_manager_cannot_name_the_bank_account(workshop_with_a_manager):
    """Where the money lands is the line, and it is the easiest one to widen
    by accident: the payout endpoint resolves the listing through the same
    helper as the course price, which a manager is welcome to set."""
    client, headers, _provider = workshop_with_a_manager

    refused = client.put(reverse("trainer-course-payout"), {}, content_type=JSON, **headers)

    assert refused.status_code == 403, refused.content


@pytest.mark.django_db
def test_a_manager_cannot_buy_sponsorship(workshop_with_a_manager):
    """Reading what a boost brought is the team's; spending on one is not."""
    client, headers, _provider = workshop_with_a_manager

    refused = client.post(reverse("studio-boost"), {"days": 7}, content_type=JSON, **headers)

    assert refused.status_code == 403, refused.content


@pytest.mark.django_db
def test_a_manager_prices_the_online_course(workshop_with_a_manager):
    """The other side of the same line: what it costs is day-to-day, and fees
    were always the half of a listing that publishes without review.

    Free, because any price above zero needs a payout account on file first --
    and that account is the owner's, which is the test above, not this one.
    """
    client, headers, _provider = workshop_with_a_manager

    priced = client.patch(reverse("trainer-course"), {"price": "0"}, content_type=JSON, **headers)

    assert priced.status_code == 200, priced.content


@pytest.mark.django_db
def test_a_manager_registers_a_yard_of_their_own(workshop_with_a_manager, catalogue):  # noqa: F811
    """The route the sidebar's "Set up your own workshop" link leads down.

    Helping at somebody's workshop and having one of your own are separate
    things, and the membership model has always allowed both at once. What it
    must not do is write the new listing onto the one they help at: the profile
    PUT stays account-scoped for exactly this reason, so a manager resolves no
    listing of their own and the save creates one.
    """
    client, headers, helped_at = workshop_with_a_manager

    saved = client.put(
        reverse("trainer-profile"),
        profile_payload(
            catalogue,
            name="Their Own Yard",
            contact_phone="+233240000009",
            # Their own name and ID card. They are a different person from the
            # owner who invited them, and reusing an ID is what the clash
            # guard exists to catch.
            full_name="Akosua Mensah",
            owner_name="Akosua Mensah",
            id_document_number="GHA-000333444-5",
        ),
        content_type=JSON,
        **headers,
    )

    assert saved.status_code == 200, saved.content
    assert saved.json()["profile"]["name"] == "Their Own Yard"
    # The workshop they help at is untouched, which is the thing that would
    # have been quietly destroyed by resolving the managed listing here.
    helped_at.refresh_from_db()
    assert helped_at.name != "Their Own Yard"

    # And now they are on two: their own first, as the owner seat outranks the
    # manager one.
    me = client.get(reverse("trainer-session-me")).json()
    assert [(space["name"], space["role"]) for space in me["workspaces"]] == [
        ("Their Own Yard", "owner"),
        (helped_at.name, "manager"),
    ]
    assert me["role"] == "owner"
    assert me["profile"]["name"] == "Their Own Yard"


@pytest.mark.django_db
def test_a_manager_cannot_reach_the_team(workshop_with_a_manager):
    """Covered from the team's side too; held here because the resolver is
    what makes it reachable at all now."""
    client, headers, _provider = workshop_with_a_manager

    assert client.get(reverse("trainer-team"), **headers).status_code == 403


# --------------------------------------------------------------------------
# Two listings, and the choice between them


@pytest.fixture
def both_seats(workshop_with_a_manager, catalogue):  # noqa: F811
    """Somebody who manages a relative's workshop and runs their own yard."""
    client, _headers, theirs = workshop_with_a_manager
    _own_listing(
        client,
        catalogue,
        name="Kojo Welding",
        full_name="Kojo Mensah",
        owner_name="Kojo Mensah",
        id_document_number="GHA-000333444-5",
        contact_phone="+233240000002",
    )
    own_yard = Provider.objects.exclude(pk=theirs.pk).get()
    return client, authenticated_csrf(client), theirs, own_yard


@pytest.mark.django_db
def test_both_listings_are_offered_and_the_owned_one_comes_first(both_seats):
    """No stored choice should be needed to land somewhere sensible, and the
    sensible place is the one you are answerable for."""
    client, _headers, theirs, own_yard = both_seats

    me = client.get(reverse("trainer-session-me")).json()

    assert [space["id"] for space in me["workspaces"]] == [own_yard.pk, theirs.pk]
    assert me["role"] == ProviderMembership.Role.OWNER
    assert me["profile"]["id"] == own_yard.pk


@pytest.mark.django_db
def test_switching_moves_the_whole_dashboard_and_not_just_the_name(both_seats):
    client, headers, theirs, own_yard = both_seats

    switched = client.post(
        reverse("trainer-workspace"), {"provider": theirs.pk}, content_type=JSON, **headers
    )

    assert switched.status_code == 200, switched.content
    assert switched.json()["profile"]["id"] == theirs.pk
    assert switched.json()["role"] == ProviderMembership.Role.MANAGER
    # The listing follows everywhere, not only in the session payload.
    assert client.get(reverse("trainer-profile"), **headers).json()["profile"]["id"] == theirs.pk
    # And the owner-only half refuses rather than quietly acting on the other
    # listing, which is the failure this resolver exists to prevent: sending a
    # relative's workshop for review while looking at your own, or the reverse.
    assert client.get(reverse("trainer-team"), **headers).status_code == 403


@pytest.mark.django_db
def test_switching_back_restores_the_owner_seat(both_seats):
    client, headers, theirs, own_yard = both_seats
    client.post(reverse("trainer-workspace"), {"provider": theirs.pk}, content_type=JSON, **headers)

    back = client.post(
        reverse("trainer-workspace"), {"provider": own_yard.pk}, content_type=JSON, **headers
    )

    assert back.status_code == 200, back.content
    assert back.json()["role"] == ProviderMembership.Role.OWNER
    page = client.get(reverse("trainer-team"), **headers)
    assert page.status_code == 200
    assert page.json()["workshop"] == own_yard.name


@pytest.mark.django_db
def test_a_listing_this_account_is_not_on_is_not_found(both_seats, catalogue):  # noqa: F811
    """The chosen id is a preference, never a permission. A stranger's id must
    read as not existing, not as refused."""
    client, headers, theirs, own_yard = both_seats
    stranger = Provider.objects.create(
        name="Someone Else",
        slug="someone-else",
        area=catalogue["area"],
        location=theirs.location,
        contact_phone="+233249999999",
    )

    refused = client.post(
        reverse("trainer-workspace"), {"provider": stranger.pk}, content_type=JSON, **headers
    )

    assert refused.status_code == 404, refused.content
    assert client.get(reverse("trainer-session-me")).json()["profile"]["id"] == own_yard.pk


@pytest.mark.django_db
def test_a_forged_id_in_the_session_resolves_to_nothing_of_the_sort(both_seats, catalogue):  # noqa: F811
    """Belt and braces for the one above: even written straight into the
    session, an id this account holds no membership for is not honoured."""
    client, _headers, theirs, own_yard = both_seats
    stranger = Provider.objects.create(
        name="Someone Else",
        slug="someone-else-2",
        area=catalogue["area"],
        location=theirs.location,
        contact_phone="+233249999998",
    )
    session = client.session
    session[SESSION_KEY] = stranger.pk
    session.save()

    me = client.get(reverse("trainer-session-me")).json()

    assert me["profile"]["id"] == own_yard.pk


@pytest.mark.django_db
def test_being_taken_off_a_workshop_lands_you_back_on_your_own(both_seats):
    """Not on an error with no way out of it. The chosen id is forgotten and
    the default takes over."""
    client, headers, theirs, own_yard = both_seats
    client.post(reverse("trainer-workspace"), {"provider": theirs.pk}, content_type=JSON, **headers)
    membership = ProviderMembership.objects.get(
        provider=theirs, role=ProviderMembership.Role.MANAGER
    )

    remove_member(provider=theirs, membership_id=membership.pk)

    me = client.get(reverse("trainer-session-me")).json()
    assert [space["id"] for space in me["workspaces"]] == [own_yard.pk]
    assert me["profile"]["id"] == own_yard.pk
    assert me["role"] == ProviderMembership.Role.OWNER


@pytest.mark.django_db
def test_the_switch_needs_an_id_it_can_read(both_seats):
    client, headers, _theirs, _own_yard = both_seats

    refused = client.post(
        reverse("trainer-workspace"), {"provider": "the other one"}, content_type=JSON, **headers
    )

    assert refused.status_code == 400, refused.content


@pytest.mark.django_db
def test_a_trainer_on_no_listing_still_gets_a_session(csrf_client, monkeypatch):  # noqa: F811
    """A colleague signing in to accept their first invitation has no
    membership yet, and must not meet an error on the way to it."""
    login_trainer(csrf_client, monkeypatch)

    me = csrf_client.get(reverse("trainer-session-me")).json()

    assert me["authenticated"] is True
    assert me["profile"] is None
    assert me["role"] is None
    assert me["workspaces"] == []
