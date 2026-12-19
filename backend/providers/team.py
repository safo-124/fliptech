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

Those three properties are why the same row can also carry ownership. A
listing a field officer drafted has nobody on it at all, and until now the
only way to put somebody there was database access -- the inline is read-only
precisely so staff cannot move one person's workshop to another. offer_ownership
keeps that rule rather than spending it: staff write an offer, and the owner
claims it by signing in, which is the proof every other trainer gives.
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
        .select_related("invited_by", "offered_by_staff")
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
        .select_related("provider", "invited_by", "offered_by_staff")
        .order_by("-created_at")
    )


def is_owner(account, provider):
    return ProviderMembership.objects.filter(
        trainer=account, provider=provider, role=ProviderMembership.Role.OWNER
    ).exists()


def has_an_owner(provider):
    return ProviderMembership.objects.filter(
        provider=provider, role=ProviderMembership.Role.OWNER
    ).exists()


def _stand_down_a_lapsed_invite(*, provider, phone):
    """Clear the way for a fresh offer to a number that was offered before.

    The live-invite constraint counts a lapsed row as live, so one has to be
    withdrawn before another can be written. Offering again after a fortnight's
    silence is the ordinary thing to do, not a mistake to refuse.
    """
    live = ProviderInvite.objects.filter(
        provider=provider,
        phone=phone,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
    ).first()
    if live is None:
        return
    if live.is_live:
        raise TeamError(_("That number has already been invited. The invitation is waiting."))
    live.revoked_at = timezone.now()
    live.save(update_fields=["revoked_at"])


def invite_colleague(*, provider, phone, invited_by, role=ProviderMembership.Role.MANAGER):
    """Offer a place on this workshop to a phone number.

    Only the owner may do this; the caller checks that, because it is a
    permission question and this module does not see the request.
    """
    if ProviderMembership.objects.filter(provider=provider, trainer__phone=phone).exists():
        raise TeamError(_("That number is already on this workshop."))

    _stand_down_a_lapsed_invite(provider=provider, phone=phone)

    return ProviderInvite.objects.create(
        provider=provider,
        phone=phone,
        role=role,
        invited_by=invited_by,
    )


def offer_ownership(*, provider, phone, staff_user):
    """Offer a stranded listing to the number that should own it.

    For a listing a field officer drafted and nobody claimed: live on the site,
    and no one who can correct a fee, answer through the portal or take it
    down. The only previous answer was database access, because the
    back-office inline is read-only so that staff cannot move one person's
    workshop to another.

    This keeps that. Nothing is handed over here -- an offer is written, and
    the person it is addressed to claims it by signing in, which is the same
    proof every other trainer gives. A wrong digit produces an offer nobody
    accepts, and it lapses.

    Only a staff member may do this; the caller checks that, because it is a
    permission question and this module does not see the request.
    """
    if has_an_owner(provider):
        # Refused rather than queued. A listing with an owner is not stranded,
        # and handing it elsewhere is not a back-office decision -- it is the
        # thing the read-only inline exists to prevent.
        raise TeamError(_("That listing already has an owner."))
    if ProviderMembership.objects.filter(provider=provider, trainer__phone=phone).exists():
        raise TeamError(_("That number is already on this workshop."))
    # One at a time, to one number. The live-invite constraint is per number,
    # so without this a listing could be offered to two people at once -- and
    # then both could pass the owner check in accept_invite before the
    # membership constraint refused the second one with a 500. Withdraw the
    # first offer if the number was wrong.
    if any(invite.role == ProviderMembership.Role.OWNER for invite in live_invites_for(provider)):
        raise TeamError(
            _("This listing has already been offered to a number. Withdraw that offer first.")
        )

    _stand_down_a_lapsed_invite(provider=provider, phone=phone)

    return ProviderInvite.objects.create(
        provider=provider,
        phone=phone,
        role=ProviderMembership.Role.OWNER,
        offered_by_staff=staff_user,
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
    """Take up an invitation, joining that workshop in the role offered.

    Locked and re-read inside the transaction: two taps on a slow connection
    must not write two memberships, and the row's own state is the only thing
    that says whether it is still going.

    An owner offer is checked against the two membership constraints here
    rather than left to the database, because an IntegrityError at this point
    is a 500 to somebody doing the right thing. Both can come true between the
    offer and the acceptance: a workshop can gain an owner, and the person
    accepting can register a yard of their own in the fortnight they had to
    think about it.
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

    if invite.role == ProviderMembership.Role.OWNER:
        if has_an_owner(invite.provider):
            raise TeamError(_("That workshop already has an owner."))
        if ProviderMembership.objects.filter(
            trainer=account, role=ProviderMembership.Role.OWNER
        ).exists():
            # One workshop owned per person, by constraint. Said plainly,
            # because the alternative reading -- that the offer was a trick --
            # is worse than the truth.
            raise TeamError(
                _("You already own a workshop. One account can own only one. Contact us.")
            )

    existing = ProviderMembership.objects.filter(trainer=account, provider=invite.provider).first()
    if existing is not None:
        # Already on this workshop in some role. The offer is spent either
        # way; quietly changing somebody's role on the strength of it is not
        # something an acceptance should do.
        invite.accepted_at = timezone.now()
        invite.save(update_fields=["accepted_at"])
        return existing, False

    membership = ProviderMembership.objects.create(
        trainer=account,
        provider=invite.provider,
        role=invite.role,
    )
    invite.accepted_at = timezone.now()
    invite.save(update_fields=["accepted_at"])
    return membership, True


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
    "has_an_owner",
    "invite_colleague",
    "offer_ownership",
    "revoke_invite",
    "accept_invite",
    "remove_member",
]
