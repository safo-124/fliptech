"""A trainer's courses: "Your courses" on the dashboard and in the app.

A centre teaches as many courses as it likes: welding by day and in the
evening, plumbing, tiling. Each is a catalog.Programme with its own fee,
length and start dates (catalog.Intake, as many as the trainer plans).

The trainer adds, edits, copies and pauses them here. A course goes live as
soon as it is saved on a published listing; pausing (is_active False) takes
it off every public page together (catalog/listed.py) and keeps its
enquiries and reviews. Staff see every course in the back office and can
pause one there.

The sign-up wizard still asks for one course and edits only the first
(trainer_profiles.first_course); everything else is managed here.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Intake, Programme

from .models import Provider
from .trainer_profiles import EDITABLE_STATUSES
from .trainer_serializers import TrainerProgrammeInputSerializer

# Start dates a course can hold ahead at once: a year of monthly groups.
MAX_DATES = 12

# The fields the form edits, as the wizard's course step names them.
COURSE_FIELDS = [
    "trade",
    "trade_other",
    "title",
    "fee",
    "instalments_allowed",
    "instalment_count",
    "instalment_deposit_percent",
    "instalment_interval",
    "instalment_note",
    "duration_weeks",
    "hours_per_week",
    "weekly_schedule",
    "capacity",
    "fee_includes_tools",
    "fee_includes_materials",
    "fee_includes_ppe",
    "fee_includes_certificate",
    "certificate_awarded",
    "extra_costs",
    "extra_costs_note",
]


class CourseInputSerializer(TrainerProgrammeInputSerializer):
    """The wizard's course step, with every start date instead of one."""

    intake = None
    dates = serializers.ListField(
        child=serializers.DateField(), required=False, default=list, max_length=MAX_DATES
    )

    def validate_dates(self, value):
        today = timezone.localdate()
        if any(day <= today for day in value):
            raise serializers.ValidationError(_("Start dates must be in the future."))
        return sorted(set(value))


def upcoming(programme):
    today = timezone.localdate()
    return [intake for intake in programme.intakes.all() if intake.start_date >= today]


def course_payload(programme):
    dates = upcoming(programme)
    return {
        "id": programme.pk,
        "is_active": programme.is_active,
        "trade": {
            "id": programme.trade_id,
            "name": programme.trade.name,
            "slug": programme.trade.slug,
        },
        "trade_other": programme.trade_other,
        "title": programme.title,
        "fee": format(programme.fee, ".2f"),
        "duration_weeks": programme.duration_weeks,
        "hours_per_week": programme.hours_per_week,
        "weekly_schedule": programme.weekly_schedule,
        "capacity": programme.capacity,
        "instalments_allowed": programme.instalments_allowed,
        "instalment_count": programme.instalment_count,
        "instalment_deposit_percent": programme.instalment_deposit_percent,
        "instalment_interval": programme.instalment_interval,
        "instalment_note": programme.instalment_note,
        "fee_includes_tools": programme.fee_includes_tools,
        "fee_includes_materials": programme.fee_includes_materials,
        "fee_includes_ppe": programme.fee_includes_ppe,
        "fee_includes_certificate": programme.fee_includes_certificate,
        "certificate_awarded": programme.certificate_awarded,
        "extra_costs": (
            format(programme.extra_costs, ".2f") if programme.extra_costs is not None else None
        ),
        "extra_costs_note": programme.extra_costs_note,
        "dates": [
            {
                "start_date": intake.start_date,
                "places_offered": intake.places_offered,
                "places_remaining": intake.places_remaining,
            }
            for intake in dates
        ],
        # "No start date coming up. Add one so trainees can join."
        "needs_date": programme.is_active and not dates,
    }


def set_dates(programme, dates):
    """Make the course's upcoming start dates exactly `dates`.

    A date kept keeps its places count (trainees may already be booked); a
    new one starts with every place free; a future date taken off is
    removed. Dates already past are history and left alone."""
    today = timezone.localdate()
    current = {
        intake.start_date: intake
        for intake in Intake.objects.select_for_update().filter(
            programme=programme, start_date__gte=today
        )
    }
    for day, intake in current.items():
        if day not in dates:
            intake.delete()
    for day in dates:
        intake = current.get(day)
        if intake is None:
            Intake.objects.create(
                programme=programme,
                start_date=day,
                places_offered=programme.capacity,
                places_remaining=programme.capacity,
            )
        elif intake.places_offered != programme.capacity:
            intake.places_offered = programme.capacity
            if intake.places_remaining is not None and programme.capacity is not None:
                intake.places_remaining = min(intake.places_remaining, programme.capacity)
            elif programme.capacity is None:
                intake.places_remaining = None
            else:
                intake.places_remaining = programme.capacity
            intake.save()
    # A new date for a course that had run out: it may be asked about again
    # once this one passes (providers/intake_prompts.py).
    if dates and programme.next_date_asked_at is not None:
        Programme.objects.filter(pk=programme.pk).update(next_date_asked_at=None)


class _TrainerCourses(APIView):
    authentication_classes = [SessionAuthentication]

    def get_permissions(self):
        from .trainer_views import IsActiveTrainer

        return [IsAuthenticated(), IsActiveTrainer()]

    def provider(self, request, *, editing=False):
        from .trainer_views import _account, _profile_for

        provider = _profile_for(_account(request))
        if provider is None:
            raise NotFound(_("Create your workshop details first."))
        if editing and provider.status not in EDITABLE_STATUSES:
            raise _Locked(provider)
        return provider

    def course(self, request, pk, *, editing=False):
        provider = self.provider(request, editing=editing)
        programme = (
            Programme.objects.select_related("trade")
            .prefetch_related("intakes")
            .filter(provider=provider, pk=pk)
            .first()
        )
        if programme is None:
            raise NotFound(_("No such course."))
        return programme

    def handle_exception(self, exc):
        if isinstance(exc, _Locked):
            return Response({"detail": exc.message}, status=status.HTTP_409_CONFLICT)
        return super().handle_exception(exc)


class _Locked(Exception):
    def __init__(self, provider):
        from django.conf import settings

        self.message = (
            _("Your listing is being reviewed. You can change your courses once it is done.")
            if provider.status == Provider.Status.PENDING_APPROVAL
            else _("This listing has been suspended. Contact %(brand)s.")
            % {"brand": settings.BRAND_NAME}
        )


def _save(programme, data):
    dates = data.pop("dates", [])
    for field in COURSE_FIELDS:
        if field in data:
            setattr(programme, field, data[field])
    programme.full_clean()
    programme.save()
    set_dates(programme, dates)
    return programme


def _fresh(programme):
    return (
        Programme.objects.select_related("trade").prefetch_related("intakes").get(pk=programme.pk)
    )


@method_decorator(csrf_protect, name="dispatch")
class TrainerCoursesView(_TrainerCourses):
    """GET: every course of the trainer's centre, paused ones last.
    POST: add a course."""

    @extend_schema(responses={200: None})
    def get(self, request):
        provider = self.provider(request)
        courses = (
            Programme.objects.filter(provider=provider)
            .select_related("trade")
            .prefetch_related("intakes")
            .order_by("-is_active", "created_at", "pk")
        )
        return Response(
            {
                "editable": provider.status in EDITABLE_STATUSES,
                "listing_live": provider.status == Provider.Status.PUBLISHED,
                "results": [course_payload(course) for course in courses],
                "online": online_courses(provider),
            }
        )

    @extend_schema(request=CourseInputSerializer, responses={201: None})
    def post(self, request):
        provider = self.provider(request, editing=True)
        serializer = CourseInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            programme = _save(
                Programme(provider=provider, is_active=True), dict(serializer.validated_data)
            )
        return Response(course_payload(_fresh(programme)), status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class TrainerCourseView(_TrainerCourses):
    """PUT: change a course (the whole form). PATCH {"is_active": false}:
    pause it; true: show it again."""

    @extend_schema(request=CourseInputSerializer, responses={200: None})
    def put(self, request, pk):
        programme = self.course(request, pk, editing=True)
        serializer = CourseInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            programme = _save(
                Programme.objects.select_for_update().get(pk=programme.pk),
                dict(serializer.validated_data),
            )
        return Response(course_payload(_fresh(programme)))

    @extend_schema(request=None, responses={200: None})
    def patch(self, request, pk):
        programme = self.course(request, pk, editing=True)
        active = request.data.get("is_active")
        if not isinstance(active, bool):
            return Response(
                {"is_active": [_("Say whether the course is shown.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not active and programme.is_active:
            others = Programme.objects.filter(provider=programme.provider, is_active=True).exclude(
                pk=programme.pk
            )
            if not others.exists():
                return Response(
                    {
                        "detail": _(
                            "This is your only course on show. Add another before you pause it."
                        ),
                        "code": "last_course",
                    },
                    status=status.HTTP_409_CONFLICT,
                )
        programme.is_active = active
        programme.save(update_fields=["is_active", "updated_at"])
        return Response(course_payload(_fresh(programme)))


@method_decorator(csrf_protect, name="dispatch")
class TrainerCourseCopyView(_TrainerCourses):
    """A copy of a course to change: an evening or weekend group of the
    same training. Paused until the trainer saves it, so a half-made copy is
    never shown; its start dates are left for the trainer to set."""

    @extend_schema(request=None, responses={201: None})
    def post(self, request, pk):
        programme = self.course(request, pk, editing=True)
        copy = Programme(provider=programme.provider)
        for field in COURSE_FIELDS:
            setattr(copy, field, getattr(programme, field))
        copy.title = (_("%(title)s (copy)") % {"title": programme.title})[:200]
        copy.is_active = False
        copy.full_clean()
        copy.save()
        return Response(course_payload(_fresh(copy)), status=status.HTTP_201_CREATED)


# --------------------------------------------------------------------------
# Online courses: lessons people watch (courses.CourseOffer, several per centre)


def online_payload(offer, first_id):
    from courses.models import LessonProgress
    from courses.studio import lessons_of

    lessons = lessons_of(offer)
    return {
        "id": offer.pk,
        "title": offer.title or offer.provider.name,
        "is_first": offer.pk == first_id,
        "is_active": offer.is_active,
        "price": format(offer.price, ".2f") if offer.price else None,
        "lessons": lessons.count(),
        "lessons_live": lessons.filter(status="approved").count(),
        "learners": LessonProgress.objects.filter(course=offer)
        .values("trainee")
        .distinct()
        .count(),
        # The studio, for this course: details, lessons, price.
        "studio_path": f"/trainer/course?course={offer.pk}",
    }


def online_courses(provider):
    from courses.models import CourseOffer

    offers = list(CourseOffer.objects.filter(provider=provider).order_by("created_at", "pk"))
    if not offers:
        return []
    return [online_payload(offer, offers[0].pk) for offer in offers]


def _unique_slug(provider, title):
    from django.utils.text import slugify

    from courses.models import CourseOffer

    base = (slugify(title) or "course")[:70]
    slug, n = base, 2
    while CourseOffer.objects.filter(provider=provider, slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


@method_decorator(csrf_protect, name="dispatch")
class TrainerOnlineCoursesView(_TrainerCourses):
    """POST {"title"}: a new online course, empty, paid to the same account as
    the centre's others. Its lessons are added in the studio."""

    @extend_schema(request=None, responses={201: None})
    def post(self, request):
        from courses.models import CourseOffer, first_offer_or_create

        provider = self.provider(request, editing=True)
        title = " ".join(str(request.data.get("title") or "").split())[:120]
        if len(title) < 3:
            return Response(
                {"title": [_("Give the course a name people will recognise.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        first = first_offer_or_create(provider)
        if (
            not first.title
            and not CourseOffer.objects.filter(provider=provider).exclude(pk=first.pk).exists()
            and not first.provider.videos.exists()
        ):
            # The centre had no online course yet: this is it.
            offer = first
            offer.title = title
            offer.save(update_fields=["title", "updated_at"])
        else:
            offer = CourseOffer.objects.create(
                provider=provider,
                title=title,
                slug=_unique_slug(provider, title),
                paystack_subaccount=first.paystack_subaccount,
                payout_bank_code=first.payout_bank_code,
                payout_bank_name=first.payout_bank_name,
                payout_account_last4=first.payout_account_last4,
                payout_account_name=first.payout_account_name,
            )
        return Response(online_payload(offer, first.pk), status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class TrainerOnlineCourseView(_TrainerCourses):
    """PATCH {"is_active"}: pause an online course or show it again. The
    centre's first course is its course page, so it is not paused here."""

    @extend_schema(request=None, responses={200: None})
    def patch(self, request, pk):
        from courses.models import CourseOffer, first_offer_or_create

        provider = self.provider(request, editing=True)
        offer = CourseOffer.objects.filter(provider=provider, pk=pk).first()
        if offer is None:
            raise NotFound(_("No such course."))
        active = request.data.get("is_active")
        if not isinstance(active, bool):
            return Response(
                {"is_active": [_("Say whether the course is shown.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        first = first_offer_or_create(provider)
        if offer.pk == first.pk and not active:
            return Response(
                {
                    "detail": _("This is your main online course, so it stays on show."),
                    "code": "first_course",
                },
                status=status.HTTP_409_CONFLICT,
            )
        offer.is_active = active
        offer.save(update_fields=["is_active", "updated_at"])
        return Response(online_payload(offer, first.pk))
