"""The people on a workshop, from the trainer's side.

Two audiences, deliberately apart.

An owner manages their workshop's team: who is on it, who has been invited,
and taking either back. Everything here is owner-only, because the line
between an owner and a manager is money and people (providers.team).

Anybody with an account reads their own waiting invitations and accepts one.
That half must work for somebody with no listing at all -- an invited
colleague usually has none, and pushing them into the sign-up wizard before
they can accept would be the wrong way round.
"""

from django.conf import settings
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from phonenumber_field.serializerfields import PhoneNumberField
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import team
from .models import ProviderInvite, ProviderMembership


class InviteInputSerializer(serializers.Serializer):
    phone = PhoneNumberField()


def _member_payload(membership):
    account = membership.trainer
    return {
        "id": membership.pk,
        "name": account.full_name or "",
        "phone": str(account.phone),
        "role": membership.role,
        "role_label": membership.get_role_display(),
        "is_owner": membership.role == ProviderMembership.Role.OWNER,
        "joined_on": membership.created_at.date().isoformat(),
    }


def _sender_name(invite):
    """Who is asking, in words the person reading can weigh up.

    A staff offer says the brand rather than the officer's name. A trainer has
    no way to know who Ama from operations is, whereas "Fliiptech asked you to
    take over your listing" can be checked against the site visit they
    remember.
    """
    if invite.is_from_staff:
        return settings.BRAND_NAME
    return invite.invited_by.full_name or ""


def _invite_payload(invite):
    return {
        "id": invite.pk,
        "phone": str(invite.phone),
        "role": invite.role,
        "invited_by": _sender_name(invite),
        "sent_on": invite.created_at.date().isoformat(),
        "expires_on": invite.expires_at.date().isoformat(),
    }


class _TrainerTeam(APIView):
    authentication_classes = [SessionAuthentication]

    def get_permissions(self):
        from .trainer_views import IsActiveTrainer

        return [IsAuthenticated(), IsActiveTrainer()]

    def account(self, request):
        from .trainer_views import _account

        return _account(request)

    def owned(self, request):
        """The workshop this person owns, or a refusal.

        Resolved through the workspace and then checked for ownership, not by
        an owner-only query. Both matter. A manager reaches their workshop
        through the same dashboard but may not touch its team, so the role is
        checked; and a trainer who owns a yard while helping at a friend's
        must not be shown their own workshop's People list while the rest of
        the screen is the friend's.
        """
        from .trainer_views import _owned_listing_for

        account = self.account(request)
        provider = _owned_listing_for(request)
        if provider is None:
            raise NotFound(_("Create your workshop details first."))
        return account, provider

    def handle_exception(self, exc):
        if isinstance(exc, team.TeamError):
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return super().handle_exception(exc)


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamView(_TrainerTeam):
    """GET: who is on this workshop, and who has been invited."""

    @extend_schema(responses={200: None})
    def get(self, request):
        _account, provider = self.owned(request)
        return Response(
            {
                "workshop": provider.name,
                "members": [_member_payload(m) for m in team.members_of(provider)],
                "invites": [_invite_payload(i) for i in team.live_invites_for(provider)],
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamInvitesView(_TrainerTeam):
    """POST: invite a colleague by phone number."""

    @extend_schema(request=InviteInputSerializer, responses={201: None})
    def post(self, request):
        account, provider = self.owned(request)
        serializer = InviteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invite = team.invite_colleague(
            provider=provider,
            phone=serializer.validated_data["phone"],
            invited_by=account,
        )
        return Response(_invite_payload(invite), status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamInviteView(_TrainerTeam):
    """DELETE: withdraw an invitation that has not been taken."""

    @extend_schema(responses={204: None})
    def delete(self, request, invite_id):
        _account, provider = self.owned(request)
        invite = ProviderInvite.objects.filter(provider=provider, pk=invite_id).first()
        if invite is None:
            raise NotFound(_("No such invitation."))
        team.revoke_invite(invite)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamMemberView(_TrainerTeam):
    """DELETE: take somebody off this workshop. Never the owner."""

    @extend_schema(responses={204: None})
    def delete(self, request, membership_id):
        _account, provider = self.owned(request)
        team.remove_member(provider=provider, membership_id=membership_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class TrainerInvitationsView(_TrainerTeam):
    """GET: invitations waiting for this account's own number.

    No listing required. Somebody invited to help at a workshop usually has
    none, and the sign-up wizard is not the right thing to meet first.
    """

    @extend_schema(responses={200: None})
    def get(self, request):
        account = self.account(request)
        waiting = team.invites_waiting_for(account.phone)
        return Response(
            {
                "results": [
                    {
                        "id": invite.pk,
                        "workshop": invite.provider.name,
                        "invited_by": _sender_name(invite),
                        "role_label": ProviderMembership.Role(invite.role).label,
                        # An offer of the listing itself reads differently from
                        # an offer of a place on it, and the card says so.
                        "is_ownership": invite.role == ProviderMembership.Role.OWNER,
                        "from_staff": invite.is_from_staff,
                        "expires_on": invite.expires_at.date().isoformat(),
                    }
                    for invite in waiting
                ]
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class TrainerInvitationAcceptView(_TrainerTeam):
    """POST: take up an invitation addressed to this number."""

    # request=None because this POST carries no body: the invitation is named
    # in the URL and the signed-in number is the whole of the claim. Without
    # it drf-spectacular tries to guess a request serializer, fails, and drops
    # the view from the schema altogether rather than documenting it as it is.
    @extend_schema(request=None, responses={200: None})
    def post(self, request, invite_id):
        account = self.account(request)
        membership, _created = team.accept_invite(invite_id=invite_id, account=account)
        return Response(
            {
                "workshop": membership.provider.name,
                "workshop_slug": membership.provider.slug,
                "role": membership.role,
            }
        )
