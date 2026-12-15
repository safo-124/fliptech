"""The people on a workshop: inviting them, accepting, and taking them off.

A listing used to hang off one phone number. Lose the SIM, change network or
fall out with a partner and the courses, the shop, the enquiries and the
payouts went with it, recoverable only with database access -- the back-office
inline is read-only, deliberately, so staff cannot hand one person's workshop
to another.

ProviderMembership now allows a manager beside the owner. This module is how
one gets there.

An invite carries no code of its own. The phone number is the identity
everywhere else in the product, and the ordinary sign-in already proves it, so
an invite simply waits for that number to sign in. A second code would be a
second thing to lose for no added proof.

What it does need is a deliberate acceptance, an expiry and a way back out,
because the number is typed by hand and a typo must not quietly give a
stranger somebody's workshop.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import ProviderInvite, ProviderMembership


class TeamError(ValueError):
    """Raised with a message safe to show a trainer."""


def members_of(provider):
    """Everyone on this workshop, the owner first."""
    return (
        ProviderMembership.objects.filter(provider=provider)
        .select_related("trainer")
        .order_by("role", "created_at")
    )


def live_invites_for(provider):
    """Invitations this workshop has sent that are still open."""
    return (
        ProviderInvite.objects.filter(
            provider=provider,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .select_related("invited_by")
        .order_by("-created_at")
    )


def invites_waiting_for(phone):
    """Open invitations addressed to this number, whoever sent them.

    Read after a sign-in. The number has just been proven, which is the whole
    of the proof an invite asks for; accepting is a separate, deliberate act.
    """
    return (
        ProviderInvite.objects.filter(
            phone=phone,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .select_related("provider", "invited_by")
        .order_by("-created_at")
    )


def is_owner(account, provider):
    return ProviderMembership.objects.filter(
        trainer=account, provider=provider, role=ProviderMembership.Role.OWNER
    ).exists()


def invite_colleague(*, provider, phone, invited_by):
    """Offer a place on this workshop to a phone number.

    Only the owner may do this; the caller checks that, because it is a
    permission question and this module does not see the request.
    """
    if ProviderMembership.objects.filter(provider=provider, trainer__phone=phone).exists():
        raise TeamError(_("That number is already on this workshop."))

    live = ProviderInvite.objects.filter(
        provider=provider,
        phone=phone,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
    ).first()
    if live is not None:
        if live.is_live:
            raise TeamError(_("That number has already been invited. The invitation is waiting."))
        # Lapsed rather than taken or withdrawn: the constraint still counts it
        # as live, so stand it down before writing a fresh one. Inviting again
        # after a fortnight's silence is the ordinary thing to do.
        live.revoked_at = timezone.now()
        live.save(update_fields=["revoked_at"])

    return ProviderInvite.objects.create(
        provider=provider,
        phone=phone,
        role=ProviderMembership.Role.MANAGER,
        invited_by=invited_by,
    )


def revoke_invite(invite):
    """Withdraw an invitation that has not been taken."""
    if invite.accepted_at is not None:
        raise TeamError(_("That invitation has already been accepted."))
    if invite.revoked_at is None:
        invite.revoked_at = timezone.now()
        invite.save(update_fields=["revoked_at"])
    return invite


@transaction.atomic
def accept_invite(*, invite_id, account):
    """Take up an invitation, becoming a manager on that workshop.

    Locked and re-read inside the transaction: two taps on a slow connection
    must not write two memberships, and the row's own state is the only thing
    that says whether it is still going.
    """
    invite = (
        ProviderInvite.objects.select_for_update()
        .select_related("provider")
        .filter(pk=invite_id)
        .first()
    )
    if invite is None:
        raise TeamError(_("That invitation no longer exists."))
    if invite.phone != account.phone:
        # Addressed to a different number. Not found rather than refused: the
        # holder of this account has no business learning that it exists.
        raise TeamError(_("That invitation no longer exists."))
    if invite.accepted_at is not None:
        raise TeamError(_("That invitation has already been accepted."))
    if invite.revoked_at is not None:
        raise TeamError(_("That invitation was withdrawn."))
    if invite.expires_at <= timezone.now():
        raise TeamError(_("That invitation has expired. Ask them to send a new one."))

    membership, created = ProviderMembership.objects.get_or_create(
        trainer=account,
        provider=invite.provider,
        defaults={"role": ProviderMembership.Role.MANAGER},
    )
    invite.accepted_at = timezone.now()
    invite.save(update_fields=["accepted_at"])
    return membership, created


@transaction.atomic
def remove_member(*, provider, membership_id):
    """Take somebody off a workshop.

    The owner is not removable here. One owner per workshop is a database
    constraint, and the owner's membership is what every trainer-facing query
    reads -- deleting it would strand the listing again, which is the bug this
    whole piece of work exists to close.
    """
    membership = (
        ProviderMembership.objects.select_for_update()
        .filter(provider=provider, pk=membership_id)
        .first()
    )
    if membership is None:
        raise TeamError(_("That person is not on this workshop."))
    if membership.role == ProviderMembership.Role.OWNER:
        raise TeamError(_("The owner cannot be removed. Contact us to hand a workshop over."))
    membership.delete()
    return membership


__all__ = [
    "TeamError",
    "members_of",
    "live_invites_for",
    "invites_waiting_for",
    "is_owner",
    "invite_colleague",
    "revoke_invite",
    "accept_invite",
    "remove_member",
]
