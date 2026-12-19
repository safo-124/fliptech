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
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import school, team
from .models import ProviderInvite, ProviderMembership


class InviteInputSerializer(serializers.Serializer):
    phone = PhoneNumberField()
    # A school also invites trainers. Omitted means a manager, as it always
    # did, so the individual trainer's People card needs no change.
    role = serializers.ChoiceField(
        choices=[ProviderMembership.Role.MANAGER, ProviderMembership.Role.TRAINER],
        default=ProviderMembership.Role.MANAGER,
    )


class MemberUpdateSerializer(serializers.Serializer):
    show_on_courses = serializers.BooleanField()


def _member_payload(membership, *, institution=False):
    account = membership.trainer
    return {
        "id": membership.pk,
        "name": account.full_name or "",
        "phone": str(account.phone),
        "role": membership.role,
        "role_label": school.role_label(membership.role, institution=institution),
        "is_owner": membership.role == ProviderMembership.Role.OWNER,
        "show_on_courses": membership.show_on_courses,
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


def _invite_payload(invite, *, institution=False):
    return {
        "id": invite.pk,
        "phone": str(invite.phone),
        "role": invite.role,
        "role_label": school.role_label(invite.role, institution=institution),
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

    def team_space(self, request):
        """The owner, or at a school the office as well (providers.school).

        What each may then do to whom is may_handle_role's question, asked
        per invite and per person.
        """
        from .workspace import current_workspace

        account = self.account(request)
        space = current_workspace(request, account)
        if space is None:
            raise NotFound(_("Create your workshop details first."))
        if not school.may_manage_team(space):
            raise PermissionDenied(_("Only the owner of this workshop can do that."))
        return account, space

    def check_role(self, space, role):
        if not school.may_handle_role(space, role):
            raise PermissionDenied(
                _("Only the head of school can add or remove administrators.")
                if school.is_institution(space.provider)
                else _("Only the owner of this workshop can do that.")
            )

    def handle_exception(self, exc):
        if isinstance(exc, team.TeamError):
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return super().handle_exception(exc)


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamView(_TrainerTeam):
    """GET: who is on this workshop, and who has been invited."""

    @extend_schema(responses={200: None})
    def get(self, request):
        _account, space = self.team_space(request)
        provider = space.provider
        institution = school.is_institution(provider)
        return Response(
            {
                "workshop": provider.name,
                "is_institution": institution,
                "members": [
                    _member_payload(m, institution=institution) for m in team.members_of(provider)
                ],
                "invites": [
                    _invite_payload(i, institution=institution)
                    for i in team.live_invites_for(provider)
                ],
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamInvitesView(_TrainerTeam):
    """POST: invite a colleague by phone number."""

    @extend_schema(request=InviteInputSerializer, responses={201: None})
    def post(self, request):
        account, space = self.team_space(request)
        serializer = InviteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        institution = school.is_institution(space.provider)
        if role == ProviderMembership.Role.TRAINER and not institution:
            # A workshop is its owner and whoever helps them run it; a
            # trainer seat only means something where there is an office.
            raise ValidationError({"role": _("Trainers are added by schools.")})
        self.check_role(space, role)
        invite = team.invite_colleague(
            provider=space.provider,
            phone=serializer.validated_data["phone"],
            invited_by=account,
            role=role,
        )
        return Response(
            _invite_payload(invite, institution=institution), status=status.HTTP_201_CREATED
        )


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamInviteView(_TrainerTeam):
    """DELETE: withdraw an invitation that has not been taken."""

    @extend_schema(responses={204: None})
    def delete(self, request, invite_id):
        _account, space = self.team_space(request)
        invite = ProviderInvite.objects.filter(provider=space.provider, pk=invite_id).first()
        if invite is None:
            raise NotFound(_("No such invitation."))
        self.check_role(space, invite.role)
        team.revoke_invite(invite)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class TrainerTeamMemberView(_TrainerTeam):
    """DELETE: take somebody off this workshop. Never the owner.
    PATCH: at a school, show or hide their trainer card on its courses."""

    def _membership(self, space, membership_id):
        membership = ProviderMembership.objects.filter(
            provider=space.provider, pk=membership_id
        ).first()
        if membership is None:
            raise team.TeamError(_("That person is not on this workshop."))
        return membership

    @extend_schema(responses={204: None})
    def delete(self, request, membership_id):
        _account, space = self.team_space(request)
        membership = self._membership(space, membership_id)
        if membership.role != ProviderMembership.Role.OWNER:
            self.check_role(space, membership.role)
        team.remove_member(provider=space.provider, membership_id=membership_id)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=MemberUpdateSerializer, responses={200: None})
    def patch(self, request, membership_id):
        _account, space = self.team_space(request)
        if not school.is_institution(space.provider):
            raise NotFound(_("Trainer cards are shown on schools' courses."))
        membership = self._membership(space, membership_id)
        serializer = MemberUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership.show_on_courses = serializer.validated_data["show_on_courses"]
        membership.save(update_fields=["show_on_courses", "updated_at"])
        return Response(_member_payload(membership, institution=True))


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
                        "role_label": school.role_label(
                            invite.role, institution=school.is_institution(invite.provider)
                        ),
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

    @extend_schema(responses={200: None})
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
