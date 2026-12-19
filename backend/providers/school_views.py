"""The school dashboard's endpoints, and the trainer card every trainer keeps.

Each view resolves the workspace first and then asks the seat a question by
name (providers.school), rather than leaning on _listing_for, which refuses a
school's trainer outright. That refusal is the default the rest of the trainer
API relies on; these are the few places a trainer is let in, and each says so.
"""

import logging

from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Programme
from core.images import MAX_AVATAR_EDGE, strip_exif, stripped_name, validate_image_upload
from enquiries.models import Enquiry, EnquiryOutcome

from . import school
from .models import ProviderMembership

logger = logging.getLogger(__name__)


class _SchoolView(APIView):
    authentication_classes = [SessionAuthentication]

    def get_permissions(self):
        from .trainer_views import IsActiveTrainer

        return [IsAuthenticated(), IsActiveTrainer()]

    def account(self, request):
        from .trainer_views import _account

        return _account(request)

    def space(self, request):
        from .workspace import current_workspace

        space = current_workspace(request, self.account(request))
        if space is None:
            raise NotFound(_("Create your workshop details first."))
        return space

    def school_space(self, request):
        """Head or administrator of a school, or a refusal."""
        space = self.space(request)
        if not school.is_institution(space.provider):
            raise NotFound(_("This is not a school's listing."))
        if not school.may_run_school(space):
            raise PermissionDenied(_("Only the head of school or the office can see this."))
        return space


@method_decorator(csrf_protect, name="dispatch")
class SchoolOverviewView(_SchoolView):
    """GET: the head's and the office's whole-school view."""

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(school.school_payload(self.school_space(request)))


@method_decorator(csrf_protect, name="dispatch")
class TeachingView(_SchoolView):
    """GET: the courses this person teaches here, and who asked about them.

    Open to every seat, because a head may teach a class too. It is the whole
    of what a school's trainer sees.
    """

    @extend_schema(responses={200: None})
    def get(self, request):
        account = self.account(request)
        return Response(school.teaching_payload(self.space(request), account))


@method_decorator(csrf_protect, name="dispatch")
class TeachingEnquiryRepliedView(_SchoolView):
    """POST: a trainer says they have answered somebody who asked about their
    course. The same record the office's own button writes."""

    @extend_schema(request=None, responses={200: None})
    def post(self, request, reference_code):
        space = self.space(request)
        account = self.account(request)
        enquiry = Enquiry.objects.filter(
            provider=space.provider,
            reference_code=reference_code,
            programme__taught_by__trainer=account,
            programme__taught_by__provider=space.provider,
        ).first()
        if enquiry is None:
            raise NotFound(_("No enquiry with that reference on your courses."))
        replied = request.data.get("replied", True)
        if not isinstance(replied, bool):
            raise ValidationError({"replied": _("Send true or false.")})
        outcome, _created = EnquiryOutcome.objects.get_or_create(enquiry=enquiry)
        outcome.replied = replied
        outcome.replied_at = timezone.now() if replied else None
        outcome.recorded_by = request.user
        outcome.save(update_fields=["replied", "replied_at", "recorded_by", "updated_at"])
        return Response({"reference_code": reference_code, "replied": outcome.replied})


class CourseTrainersInput(serializers.Serializer):
    membership_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=True, max_length=20
    )


@method_decorator(csrf_protect, name="dispatch")
class CourseTrainersView(_SchoolView):
    """PUT: who teaches this course. The head or the office."""

    @extend_schema(request=CourseTrainersInput, responses={200: None})
    def put(self, request, pk):
        space = self.school_space(request)
        programme = Programme.objects.filter(provider=space.provider, pk=pk).first()
        if programme is None:
            raise NotFound(_("No such course."))
        serializer = CourseTrainersInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        wanted = set(serializer.validated_data["membership_ids"])
        memberships = list(
            ProviderMembership.objects.filter(provider=space.provider, pk__in=wanted)
        )
        if len(memberships) != len(wanted):
            # Somebody not on this school -- or an id from another one, which
            # must not be told apart from a typo.
            raise ValidationError({"membership_ids": _("Choose people who are on your school.")})
        programme.taught_by.set(memberships)
        return Response(
            {
                "id": programme.pk,
                "trainers": [
                    {"membership_id": m.pk, "name": m.trainer.full_name or str(m.trainer.phone)}
                    for m in programme.taught_by.select_related("trainer")
                ],
            }
        )


class CardInput(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False, allow_blank=False)
    bio = serializers.CharField(max_length=300, required=False, allow_blank=True)

    def validate_full_name(self, value):
        return " ".join(value.split())

    def validate_bio(self, value):
        return value.strip()


def _owns_a_listing(account):
    return ProviderMembership.objects.filter(
        trainer=account, role=ProviderMembership.Role.OWNER
    ).exists()


def _card_response(account, request):
    return {
        **school.trainer_card(account, request=request),
        # The owner's name is the one on their ID card and was checked
        # against it, so it is not changed from here.
        "name_editable": not _owns_a_listing(account),
    }


@method_decorator(csrf_protect, name="dispatch")
class TrainerCardView(_SchoolView):
    """GET/PUT: this person's own trainer card -- name, and a line about them.

    The person's, not the school's: they carry it from one school to the next.
    The school only decides whether it is shown (show_on_courses).
    """

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(_card_response(self.account(request), request))

    @extend_schema(request=CardInput, responses={200: None})
    def put(self, request):
        account = self.account(request)
        serializer = CardInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        fields = []
        if "full_name" in data:
            if _owns_a_listing(account):
                raise ValidationError(
                    {"full_name": _("Your name is the one on your ID. Contact us to change it.")}
                )
            account.full_name = data["full_name"]
            fields.append("full_name")
        if "bio" in data:
            account.bio = data["bio"]
            fields.append("bio")
        if fields:
            account.save(update_fields=[*fields, "updated_at"])
        return Response(_card_response(account, request))


@method_decorator(csrf_protect, name="dispatch")
class TrainerCardPhotoView(_SchoolView):
    """POST/DELETE: the photo on the trainer card. Re-encoded, so nothing it
    arrived with -- a location, a camera serial -- is served from the public
    directory."""

    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=None, responses={201: None})
    def post(self, request):
        account = self.account(request)
        upload = request.FILES.get("photo")
        refusal = validate_image_upload(upload)
        if refusal is not None:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)
        content = strip_exif(upload, max_edge=MAX_AVATAR_EDGE)
        if content is None:
            return Response(
                {"detail": _("That file is not a readable image.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        old = account.photo.name if account.photo else None
        with transaction.atomic():
            account.photo.save(stripped_name(upload.name), content, save=False)
            account.save(update_fields=["photo", "updated_at"])
        if old and old != account.photo.name:
            try:
                account.photo.storage.delete(old)
            except Exception:  # noqa: BLE001 -- a stale file is not worth a 500
                logger.warning("Could not delete old trainer photo %s", old)
        return Response(_card_response(account, request), status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={200: None})
    def delete(self, request):
        account = self.account(request)
        if account.photo:
            account.photo.delete(save=False)
            account.photo = ""
            account.save(update_fields=["photo", "updated_at"])
        return Response(_card_response(account, request))
