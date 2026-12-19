"""Which listing a trainer is acting for.

A trainer used to be exactly one person on exactly one workshop, so "the
listing" needed no resolving: get_owned_profile filtered memberships to
role=OWNER, and the constraints guaranteed at most one answer. A manager
breaks that twice over. A manager owns nothing, so the owner-only query
returns None and they meet "create your workshop" however many invitations
they accepted. And somebody who runs their own yard and helps at a friend's
is on two listings, which is a choice no query can make for them.

This is deliberately a second resolver rather than a widening of
get_owned_profile. The difference is the whole point. Taking money out of the
shop, setting the payout number, inviting and removing colleagues, and putting
a name and an ID card behind a listing are the owner's; those endpoints keep
asking the owner-only question. If role=OWNER were simply dropped from the one
query every trainer endpoint shares, a manager would become an owner in every
respect without a line of code saying so -- including the power to invite
further managers, which is how one borrowed phone quietly becomes the
workshop's.
"""

from dataclasses import dataclass

from .models import Provider, ProviderMembership

# Where the chosen listing is kept. The session, not a header or a path
# segment, because the trainer API is already a session cookie plus a CSRF
# token: one more thing for a caller to carry is one more thing to forget.
#
# What is in here is a preference, never a permission. Every read below checks
# it against this account's memberships again, so an id that is stale, or one
# somebody has had a go at editing, resolves to nothing rather than to another
# person's workshop.
SESSION_KEY = "trainer_provider_id"

_ROLE_ORDER = {
    ProviderMembership.Role.OWNER: 0,
    ProviderMembership.Role.MANAGER: 1,
    ProviderMembership.Role.TRAINER: 2,
}


@dataclass(frozen=True)
class Workspace:
    """A listing and the seat this trainer holds on it."""

    provider: Provider
    role: str

    @property
    def is_owner(self):
        return self.role == ProviderMembership.Role.OWNER

    @property
    def is_trainer(self):
        """A school's teaching staff: their own courses and nothing else."""
        return self.role == ProviderMembership.Role.TRAINER


def workspaces_for(account):
    """Every listing this account may act for, the owned one first.

    Ordered so the default needs no stored choice: a trainer who owns a yard
    lands on their own listing, and somebody who owns none lands on whichever
    invitation they accepted first.

    The prefetches match owned_profile_queryset's, because what comes back
    goes straight to serialize_profile.
    """
    rows = (
        ProviderMembership.objects.filter(trainer=account)
        .select_related("provider", "provider__area", "provider__area__region")
        .prefetch_related("provider__programmes__trade", "provider__programmes__intakes")
        .order_by("created_at", "pk")
    )
    # sorted is stable, so joining order survives inside each role.
    return sorted(
        (Workspace(provider=row.provider, role=row.role) for row in rows),
        key=lambda space: _ROLE_ORDER.get(space.role, len(_ROLE_ORDER)),
    )


def pick_workspace(request, spaces):
    """The one of `spaces` this request is for, or None if there are none.

    A chosen id that no longer matches a membership is forgotten rather than
    refused: being taken off a workshop should land you back on your own, not
    on an error you have no way out of.
    """
    if not spaces:
        forget_workspace(request)
        return None
    chosen = request.session.get(SESSION_KEY)
    if chosen is not None:
        for space in spaces:
            if space.provider.pk == chosen:
                return space
        forget_workspace(request)
    return spaces[0]


def current_workspace(request, account):
    """The listing this request is acting for, or None."""
    return pick_workspace(request, workspaces_for(account))


def choose_workspace(request, account, provider_id):
    """Remember a listing as this trainer's current one.

    Returns the Workspace, or None when the account is not on that listing --
    which the caller reports as not-found, not as refused. An id that is not
    yours should not tell you it exists.
    """
    for space in workspaces_for(account):
        if space.provider.pk == provider_id:
            request.session[SESSION_KEY] = space.provider.pk
            return space
    return None


def forget_workspace(request):
    request.session.pop(SESSION_KEY, None)
