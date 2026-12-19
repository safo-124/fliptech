"""Passwordless trainer session and owned profile API."""

from django.conf import settings
from django.contrib.auth import login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django_ratelimit.core import is_ratelimited
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.network import canonical_client_ip, ratelimit_client_ip
from enquiries.email_otp import may_copy_code_to
from enquiries.models import PhoneVerification
from enquiries.otp import OTPError, request_code, verify_code
from enquiries.serializers import OTPRequestSerializer

from . import school
from .identity import has_id_on_file, repeat_id_refusal
from .lifecycle import ProviderTransitionError, submit_provider
from .models import TrainerAccount
from .trainer_auth import (
    TrainerAccountDisabled,
    account_for_verified_phone,
    code_address_for,
)
from .trainer_profiles import (
    TrainerProfileConflict,
    confirm_listing_is_current,
    current_intake_start_date,
    get_owned_profile,
    missing_declarations,
    save_owned_profile,
    serialize_profile,
    submission_blockers,
)
from .trainer_serializers import TrainerOTPVerifySerializer, TrainerProfileInputSerializer
from .workspace import choose_workspace, current_workspace, pick_workspace, workspaces_for


class IsActiveTrainer(BasePermission):
    message = "A verified trainer session is required."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        try:
            return request.user.trainer_account.is_active
        except TrainerAccount.DoesNotExist:
            return False


def _account(request):
    try:
        account = request.user.trainer_account
    except TrainerAccount.DoesNotExist as exc:
        raise PermissionDenied(_("A verified trainer session is required.")) from exc
    if not account.is_active:
        raise PermissionDenied(_("This trainer account has been disabled."))
    return account


def _profile_for(account):
    """The listing this account OWNS, by account alone.

    For the two things that are the account's own rather than the workshop's:
    registering or editing your own listing, and the payout and seller records
    that hang off it. Everything else inside a request resolves through the
    workspace below, so that a trainer who owns one workshop while managing
    another acts on the one they are actually looking at.
    """
    try:
        return get_owned_profile(account)
    except TrainerProfileConflict as exc:
        raise PermissionDenied(str(exc)) from exc


def _listing_for(request):
    """The listing this request is acting for: owned or managed.

    The day-to-day half. Enquiries, courses, photographs, videos, replies to
    reviews and "these fees are still right" are what a colleague was invited
    to do, so they resolve here. The owner-only half is below.
    """
    space = current_workspace(request, _account(request))
    if space is not None and space.is_trainer:
        # Refused by default rather than allowed by default. Every endpoint
        # that reads through here was written for an owner or a manager, who
        # may see the whole listing; a school's trainer may see the courses
        # they teach and nothing else, and reaches those through
        # providers.school_views, which asks for them by name.
        raise PermissionDenied(_("Trainers can only see the courses they teach."))
    return space.provider if space else None


def _owned_listing_for(request):
    """The same listing, refused unless this account owns it.

    Not _profile_for. Resolving the workspace first and then checking the
    role is what keeps the two halves pointing at the same workshop: a trainer
    who owns a yard and manages a friend's would otherwise submit their own
    listing for review while looking at the friend's.

    None when the account is on no listing at all, which is a trainer who has
    not registered yet rather than a refusal -- that is the sign-up wizard.
    """
    space = current_workspace(request, _account(request))
    if space is None:
        return None
    if not space.is_owner:
        raise PermissionDenied(_("Only the owner of this workshop can do that."))
    return space.provider


def _session_payload(request):
    if not request.user or not request.user.is_authenticated:
        return {"authenticated": False, "profile": None}
    try:
        account = request.user.trainer_account
    except TrainerAccount.DoesNotExist:
        return {"authenticated": False, "profile": None}
    if not account.is_active:
        return {"authenticated": False, "profile": None}
    spaces = workspaces_for(account)
    space = pick_workspace(request, spaces)
    provider = space.provider if space else None
    return {
        "authenticated": True,
        "phone": str(account.phone),
        # Null until the trainer verifies one. The dashboard uses this to show
        # "add an email" or the address already on file.
        "email": account.email or None,
        "account_status": account.approval_status,
        "account_note": account.approval_note,
        # Here as well as in the profile, because the ID photo is taken on the
        # first step, before there is a profile to carry it.
        "has_id_document": has_id_on_file(account, provider),
        # Which seat this trainer holds on the listing below: "owner",
        # "manager", or null when they are on no listing yet. The frontend
        # uses it to stop offering what a manager cannot do; the server
        # refuses either way.
        "role": space.role if space else None,
        # The seat in words: "Head of school", "Administrator", "Trainer" at
        # a school; "Owner" or "Manager" at a workshop.
        "role_label": (
            school.role_label(space.role, institution=school.is_institution(provider))
            if space
            else None
        ),
        # Which dashboard to open: a school's, or the workshop one.
        "is_institution": school.is_institution(provider) if provider else False,
        # Every listing this account may act for. One entry is the ordinary
        # case and the frontend shows no switcher for it. Two appear when
        # somebody runs their own yard and helps at a friend's.
        "workspaces": [
            {"id": s.provider.pk, "name": s.provider.name, "role": s.role} for s in spaces
        ],
        "profile": _profile_for_seat(space, account),
    }


def _profile_for_seat(space, account):
    """The listing as this seat may see it.

    A school's trainer reads the listing's name and status, but not the
    school's registration papers: those are the office's business.
    """
    if space is None:
        return serialize_profile(None, account)
    profile = serialize_profile(space.provider, account)
    if space.is_trainer and profile and profile.get("business"):
        profile["business"] = {**profile["business"], "documents": []}
    return profile


@method_decorator(ensure_csrf_cookie, name="dispatch")
class TrainerSessionView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request):
        # Calling get_token makes the CSRF bootstrap contract explicit even if
        # middleware settings change later.
        get_token(request._request)
        return Response(_session_payload(request))


@method_decorator(csrf_protect, name="dispatch")
class TrainerOTPRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=OTPRequestSerializer, responses={200: None})
    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]

        if is_ratelimited(
            request,
            group="trainer-otp-request",
            key=ratelimit_client_ip,
            rate="5/m",
            increment=True,
        ):
            return Response(
                {"detail": _("Too many requests. Wait a minute and try again.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        copy_to, proven = code_address_for(phone)
        if copy_to and not proven and not may_copy_code_to(copy_to):
            copy_to = None
        try:
            challenge = request_code(
                phone,
                ip_address=canonical_client_ip(request),
                purpose=PhoneVerification.Purpose.TRAINER_ACCESS,
                # See the trainee view: the same code, also delivered to the
                # address on the account, and the response is unchanged so it
                # reveals nothing about whether one exists.
                email=copy_to,
            )
        except OTPError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        return Response(
            {
                "challenge_id": str(challenge.challenge_id),
                "expires_in_seconds": settings.OTP_TTL_SECONDS,
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class TrainerOTPVerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=TrainerOTPVerifySerializer, responses={200: None})
    def post(self, request):
        serializer = TrainerOTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Each challenge caps its own guesses, but nothing stopped a caller
        # burning challenges at the request endpoint's 5/min and taking a fresh
        # allowance of guesses with each one. The two endpoints now have
        # symmetric limits; the per-phone daily cap remains the real backstop.
        if is_ratelimited(
            request,
            group="trainer-otp-verify",
            key=ratelimit_client_ip,
            rate="10/m",
            increment=True,
        ):
            return Response(
                {"detail": _("Too many attempts. Wait a minute and try again.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        try:
            verification = verify_code(
                serializer.validated_data["phone"],
                serializer.validated_data["code"],
                purpose=PhoneVerification.Purpose.TRAINER_ACCESS,
                challenge_id=serializer.validated_data["challenge_id"],
            )
            account = account_for_verified_phone(
                phone=verification.phone,
                verified_at=verification.verified_at,
            )
        except OTPError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except TrainerAccountDisabled as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        # login() cycles the session key, preventing fixation. The sessionid
        # cookie is HttpOnly; rotate/get the CSRF token after login so the
        # frontend can use the new value for its first authenticated write.
        login(
            request._request,
            account.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        request.user = account.user
        get_token(request._request)
        return Response(_session_payload(request))


@method_decorator(csrf_protect, name="dispatch")
class TrainerProfileView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveTrainer]

    @extend_schema(responses={200: None})
    def get(self, request):
        account = _account(request)
        space = pick_workspace(request, workspaces_for(account))
        provider = space.provider if space else None
        # The checklist, the three ticks and the send button are the owner's
        # claim on this workshop: their full name, their ID card, their
        # declaration that the details are right. Computed for a manager they
        # would ask the wrong person for a document and call a finished
        # listing unfinished. Null says "not yours to send", which is what the
        # submit endpoint will say too.
        owns = space is not None and space.is_owner
        return Response(
            {
                "profile": _profile_for_seat(space, account),
                "role": space.role if space else None,
                # Empty list means ready to send. Returned on every read so the
                # wizard shows a live checklist rather than discovering what is
                # missing only when a submit is refused.
                "blockers": submission_blockers(provider, account) if owns else None,
                # The same list without the three ticks, and which ticks are
                # still to give: the review step shows these two so a line
                # goes away the moment its box is ticked.
                "blockers_without_declarations": (
                    submission_blockers(provider, account, declarations=False) if owns else None
                ),
                "declarations_needed": (missing_declarations(provider, account) if owns else None),
            }
        )

    @extend_schema(request=TrainerProfileInputSerializer, responses={200: None})
    def put(self, request):
        account = _account(request)
        # Deliberately account-scoped rather than workspace-scoped, and the
        # only write in the trainer API that is. save_owned_profile resolves
        # this account's own listing for itself and creates one when there is
        # none, so this is both "edit my workshop" and "register a workshop",
        # and a manager is entitled to the second -- somebody who helps at a
        # relative's yard may open their own. It can never reach the listing
        # they merely manage: the owner-only query is inside the save.
        #
        # What that leaves is a dual-role trainer who could save their own
        # listing while looking at the other one. The role in the GET payload
        # is what stops the form being offered; see the frontend dashboard.
        # The intake date the profile already carries is passed to the
        # serializer so re-saving an unchanged one is allowed. Otherwise a
        # trainer returned for changes in May cannot save anything at all until
        # they work out that an April intake date they never touched is the
        # thing blocking them.
        serializer = TrainerProfileInputSerializer(
            data=request.data,
            context={"current_intake_start_date": current_intake_start_date(_profile_for(account))},
        )
        serializer.is_valid(raise_exception=True)
        # One card, one account. Answered here rather than in the serializer so
        # the record of the attempt is kept: a refusal raised as an exception
        # would roll back the transaction it was written in.
        refusal = repeat_id_refusal(
            account,
            serializer.validated_data.get("id_document_type", ""),
            serializer.validated_data.get("id_document_number", ""),
        )
        if refusal:
            return Response({"id_document_number": [refusal]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            profile = save_owned_profile(
                account=account,
                actor=request.user,
                validated_data=dict(serializer.validated_data),
            )
        except TrainerProfileConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response({"profile": serialize_profile(profile, account)})


@method_decorator(csrf_protect, name="dispatch")
class TrainerProfileSubmitView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveTrainer]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        account = _account(request)
        provider = _owned_listing_for(request)
        if provider is None:
            # There is no object identifier in the public contract, and the
            # generic response reveals nothing about another trainer's record.
            raise NotFound(_("No trainer profile exists."))
        # A super admin is about to be asked whether this is a real workshop
        # run by the person who submitted it. Everything that decision rests on
        # has to be present before the queue is worth their time.
        blockers = submission_blockers(provider, account)
        if blockers:
            return Response(
                {"detail": _("This listing is not ready to send."), "blockers": blockers},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            submit_provider(provider, actor=request.user)
        except ProviderTransitionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response({"profile": serialize_profile(_owned_listing_for(request), account)})


@method_decorator(csrf_protect, name="dispatch")
class TrainerConfirmListingView(APIView):
    """One tap: the fees and dates on this listing are still right.

    The other half of Section 09. The prompt and the unconfirmed flag existed
    with nothing that could answer them, so every published listing drifted to
    "unconfirmed" and only staff could clear it.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveTrainer]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        account = _account(request)
        # A manager too: keeping the fees and dates current is the
        # day-to-day work a colleague was invited for, and the alternative is
        # the drift Section 09 exists to stop.
        provider = _listing_for(request)
        if provider is None:
            raise NotFound(_("No trainer profile exists."))

        try:
            confirm_listing_is_current(provider, actor=request.user)
        except TrainerProfileConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response({"profile": serialize_profile(_listing_for(request), account)})


@method_decorator(csrf_protect, name="dispatch")
class TrainerWorkspaceView(APIView):
    """Which of this trainer's listings they are working on.

    Of use only to somebody on more than one -- a trainer who runs their own
    yard and helps at a friend's. The choice lives in the session, so it
    survives a page reload and dies with the sign-out.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveTrainer]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        account = _account(request)
        try:
            provider_id = int(request.data.get("provider"))
        except (TypeError, ValueError):
            raise ValidationError({"provider": _("Send the id of a listing you are on.")}) from None
        if choose_workspace(request, account, provider_id) is None:
            # Not found rather than refused. An id this account is not on
            # should not be told apart from one that does not exist.
            raise NotFound(_("No such listing."))
        return Response(_session_payload(request))


@method_decorator(csrf_protect, name="dispatch")
class TrainerLogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        logout(request._request)
        return Response({"authenticated": False, "profile": None})
