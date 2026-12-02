"""Online learning: the workshops' approved videos, browsed as courses.

A course is a workshop's lessons, in the order they were added. It is not a
separate thing a trainer creates: a workshop that has sent "Lesson 1",
"Lesson 2" and so on already has one, and asking them to build a course
around their uploads would be a form standing between them and teaching.

Only what the listing itself would show: a published workshop, and videos
staff have approved. The same two rules as the profile page, so nothing can
be watched here that could not be watched there.
"""

from datetime import timedelta

from django.db.models import (
    Avg,
    BooleanField,
    Case,
    Count,
    Exists,
    F,
    FilteredRelation,
    IntegerField,
    Max,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Programme
from core.media import public_url

from .models import Provider, ProviderVideo
from .serializers import ProviderVideoSerializer

APPROVED = Q(videos__status=ProviderVideo.Status.APPROVED)


def _of_row(rows):
    """Rows of the online course a listing row stands for: its own, and for a
    centre's first course also rows saved before courses were named."""
    return rows.filter(
        Q(course_id=OuterRef("course_offer_id"))
        | Q(course__isnull=True, provider_id=OuterRef("null_owner"))
    )


def _count(rows, value, how):
    return Subquery(rows.order_by().values("provider_id").annotate(v=how(value)).values("v")[:1])


def _courses(*, listed=True):
    """One row per online course: a published centre (a Provider, with the
    course's fields annotated, `course_offer_id` among them), for each of its
    courses with at least one approved lesson. Newest first.

    `listed`: only courses on show; a paused one still has its page, for
    those who bought it (not for sale, not on any list).

    Counts and sums are subqueries, each over one course's own rows, so the
    join to the courses never counts a lesson twice.
    """
    from courses.models import CourseOffer, CourseReview, LessonPlayDay
    from courses.promotion import running

    now = timezone.now()
    offers = CourseOffer.objects.filter(provider=OuterRef("pk")).order_by("created_at", "pk")
    condition = Q(course_offers__is_active=True) if listed else Q()
    lessons = _of_row(ProviderVideo.objects.filter(status=ProviderVideo.Status.APPROVED))
    reviews = _of_row(CourseReview.objects.filter(is_hidden=False))
    plays = _of_row(
        LessonPlayDay.objects.filter(day__gte=timezone.localdate() - timedelta(days=30))
    )
    zero = {"output_field": IntegerField()}
    return (
        Provider.objects.published()
        .annotate(listed_offer=FilteredRelation("course_offers", condition=condition))
        .annotate(
            course_offer_id=F("listed_offer__pk"),
            course_slug=F("listed_offer__slug"),
            first_offer=Subquery(offers.values("pk")[:1]),
            first_subaccount=Subquery(offers.values("paystack_subaccount")[:1]),
            offer_title=F("listed_offer__title"),
            offer_featured_until=F("listed_offer__featured_until"),
            offer_price=F("listed_offer__price"),
            offer_subaccount=F("listed_offer__paystack_subaccount"),
            offer_summary=F("listed_offer__summary"),
            offer_level=F("listed_offer__level"),
            offer_active=F("listed_offer__is_active"),
        )
        # A centre with lessons but no course row yet: its lessons are its
        # first course's, at its own address.
        .filter(Q(course_offer_id__isnull=False) | Q(first_offer__isnull=True))
        .annotate(
            null_owner=Case(
                When(first_offer__isnull=True, then=F("pk")),
                When(course_offer_id=F("first_offer"), then=F("pk")),
                default=None,
                output_field=IntegerField(),
            )
        )
        .annotate(
            # A boost running now: "Sponsored", in its spots only
            # (courses/promotion.py). "Featured" below is staff's own pick.
            sponsored=Exists(_of_row(running())),
            lesson_count=Coalesce(_count(lessons, "pk", Count), Value(0), **zero),
            total_seconds=_count(lessons, "duration_seconds", Sum),
            last_approved=_count(lessons, "reviewed_at", Max),
            rating_average=_count(reviews, "rating", Avg),
            rating_count=Coalesce(_count(reviews, "pk", Count), Value(0), **zero),
            recent_plays=Coalesce(_count(plays, "plays", Sum), Value(0), **zero),
        )
        .annotate(
            featured=Case(
                When(offer_featured_until__gt=now, sponsored=False, then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            ),
            charges=Case(
                When(
                    Q(offer_price__isnull=False)
                    & (~Q(offer_subaccount="") | ~Q(first_subaccount="")),
                    then=Value(True),
                ),
                default=Value(False),
                output_field=BooleanField(),
            ),
        )
        .filter(lesson_count__gt=0)
        .select_related("area")
        .prefetch_related(
            Prefetch(
                "videos",
                queryset=ProviderVideo.objects.shown()
                .in_course_order()
                .prefetch_related("captions"),
                to_attr="all_shown_videos",
            ),
            Prefetch(
                "programmes",
                queryset=Programme.objects.filter(is_active=True, trade__is_active=True)
                .select_related("trade")
                .order_by("fee", "pk"),
                to_attr="active_programmes",
            ),
        )
        .order_by(
            "-featured",
            F("last_approved").desc(nulls_last=True),
            "pk",
            F("course_offer_id").asc(nulls_first=True),
        )
    )


def course_lessons(course):
    """The approved lessons, in order, of the online course a row stands for."""
    cached = getattr(course, "_course_lessons", None)
    if cached is not None:
        return cached
    everything = getattr(course, "all_shown_videos", None)
    offer_id = getattr(course, "course_offer_id", None)
    if everything is not None and offer_id:
        first = getattr(course, "first_offer", None)
        cached = [
            video
            for video in everything
            if video.course_id == offer_id or (video.course_id is None and offer_id == first)
        ]
    else:
        from courses.models import offer_of

        offer = offer_of(course)
        videos = course.videos.shown()
        if offer is not None:
            videos = videos.in_offer(offer)
        cached = list(videos.in_course_order().prefetch_related("captions"))
    course._course_lessons = cached
    return cached


def find_course(area_slug, slug, course_slug=""):
    """The row for one course page: the centre's first course at the
    centre's address, another at /learn/<area>/<centre>/<course>. Paused
    ones too (for those who bought them). None when there is no such page."""
    rows = _courses(listed=False).filter(area__slug=area_slug, slug=slug)
    if course_slug:
        rows = rows.filter(course_slug=course_slug).exclude(course_offer_id=F("first_offer"))
    else:
        rows = rows.filter(Q(course_offer_id=F("first_offer")) | Q(first_offer__isnull=True))
    return rows.first()


def course_path(course):
    """The address of a row's course page."""
    base = f"/learn/{course.area.slug}/{course.slug}"
    offer_id = getattr(course, "course_offer_id", None)
    if offer_id and offer_id != getattr(course, "first_offer", None):
        slug = getattr(course, "course_slug", "")
        if slug:
            return f"{base}/{slug}"
    return base


def _trade(provider):
    programme = next(iter(provider.active_programmes), None)
    if programme is None:
        return None
    trade = programme.trade
    return {"name": trade.name, "slug": trade.slug, "colour": trade.colour}


def _poster(video, request):
    if video.is_youtube:
        return video.thumbnail_url
    if video.public_poster:
        return public_url(video.public_poster.url, request)
    return None


class CourseCardSerializer(serializers.ModelSerializer):
    area = serializers.CharField(source="area.name", read_only=True)
    area_slug = serializers.CharField(source="area.slug", read_only=True)
    lessons = serializers.IntegerField(source="lesson_count", read_only=True)
    total_seconds = serializers.IntegerField(read_only=True, allow_null=True)
    trade = serializers.SerializerMethodField()
    poster = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    full_price = serializers.SerializerMethodField()
    level = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    rating = serializers.SerializerMethodField()
    reviews = serializers.IntegerField(source="rating_count", read_only=True, default=0)
    # Staff's own pick.
    featured = serializers.BooleanField(read_only=True, default=False)
    # A boost running: labelled "Sponsored", with a button to the free lesson.
    sponsored = serializers.BooleanField(read_only=True, default=False)
    free_lesson = serializers.SerializerMethodField()
    # The course's own name (courses.learner.course_title); "name" stays the
    # workshop's, for "by <workshop>".
    title = serializers.SerializerMethodField()
    # Which of the centre's online courses: "id" and "slug" stay the centre's.
    course_id = serializers.SerializerMethodField()
    course_slug = serializers.SerializerMethodField()
    # Its page: /learn/<area>/<centre>, or .../<course> for the centre's others.
    path = serializers.SerializerMethodField()

    class Meta:
        model = Provider
        fields = [
            "id",
            "name",
            "title",
            "slug",
            "area",
            "area_slug",
            "trade",
            "lessons",
            "total_seconds",
            "poster",
            "price",
            "full_price",
            "level",
            "summary",
            "rating",
            "reviews",
            "featured",
            "sponsored",
            "free_lesson",
            "course_id",
            "course_slug",
            "path",
        ]

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_course_id(self, obj):
        offer = self._offer(obj)
        return offer.pk if offer is not None else None

    @extend_schema_field(serializers.CharField())
    def get_course_slug(self, obj):
        offer = self._offer(obj)
        return offer.slug if offer is not None and not offer.is_first else ""

    @extend_schema_field(serializers.CharField())
    def get_path(self, obj):
        return course_path(obj)

    def _offer(self, obj):
        from courses.access import offer_for

        return offer_for(obj)

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_price(self, obj):
        """Cedis for the whole course today, or null when it is free to watch."""
        offer = self._offer(obj)
        return f"{offer.current_price:.2f}" if offer is not None and offer.is_paid else None

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_full_price(self, obj):
        """The price before a launch sale, while one is on."""
        offer = self._offer(obj)
        return (
            f"{offer.price:.2f}" if offer is not None and offer.is_paid and offer.on_sale else None
        )

    @extend_schema_field(serializers.CharField())
    def get_title(self, obj):
        offer = self._offer(obj)
        if offer is not None and offer.title.strip():
            return offer.title.strip()
        if offer is not None and not offer.is_first:
            return obj.name
        programmes = getattr(obj, "active_programmes", None)
        if programmes is None:
            programmes = list(obj.programmes.filter(is_active=True).order_by("pk")[:1])
        for programme in programmes:
            if programme.title.strip():
                return programme.title.strip()
        return obj.name

    @extend_schema_field(serializers.CharField())
    def get_level(self, obj):
        offer = self._offer(obj)
        return offer.level if offer is not None else ""

    @extend_schema_field(serializers.CharField())
    def get_summary(self, obj):
        offer = self._offer(obj)
        return (offer.summary[:180] if offer is not None else "") or ""

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_rating(self, obj):
        average = getattr(obj, "rating_average", None)
        return round(float(average), 1) if average else None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_trade(self, obj):
        return _trade(obj)

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_poster(self, obj):
        first = next(iter(course_lessons(obj)), None)
        return _poster(first, self.context.get("request")) if first else None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_free_lesson(self, obj):
        """The lesson anybody signed in may watch: the first in course order.

        In a paid course the preview is the first upload and a YouTube lesson
        is never locked (courses/access.py), so the first lesson is free either
        way. {id, seconds}, or null.
        """
        first = next(iter(course_lessons(obj)), None)
        if first is None:
            return None
        return {"id": first.pk, "seconds": first.duration_seconds}


class CourseListView(ListAPIView):
    """Every course, optionally for one trade (?trade=<slug>) or one category
    of trades (?category=<slug>)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CourseCardSerializer

    SORTS = {
        "newest": (F("last_approved").desc(nulls_last=True), "pk"),
        "popular": (
            "-recent_plays",
            "-rating_count",
            F("last_approved").desc(nulls_last=True),
            "pk",
        ),
        "rating": (F("rating_average").desc(nulls_last=True), "-rating_count", "pk"),
        "free": ("charges", "-featured", F("last_approved").desc(nulls_last=True), "pk"),
    }

    def get_queryset(self):
        return browse_courses(self.request.query_params)

    def list(self, request, *args, **kwargs):
        params = request.query_params
        # The default order gives sponsored courses their spots, at most one
        # in every eight (courses/promotion.py). Not for a sort the learner
        # chose, nor for staff's picks (?featured=1, the /learn spotlight).
        if params.get("sort") or params.get("featured"):
            response = super().list(request, *args, **kwargs)
        else:
            response = self._slotted(request)
        if params.get("q") and params.get("page") in (None, "", "1"):
            from search.log import record

            record(params.get("q"), "learn", response.data.get("count", 0), request)
        return response

    def _slotted(self, request):
        from django.conf import settings
        from rest_framework.utils.urls import remove_query_param, replace_query_param

        from courses.promotion import slotted_page

        page_size = self.paginator.get_page_size(request) or settings.REST_FRAMEWORK["PAGE_SIZE"]
        try:
            page = max(1, int(request.query_params.get("page") or 1))
        except ValueError:
            page = 1
        items, count = slotted_page(self.get_queryset(), page, page_size)
        url = request.build_absolute_uri()
        last = max(1, -(-count // page_size))
        if page == 1:
            previous = None
        elif page == 2:
            previous = remove_query_param(url, "page")
        else:
            previous = replace_query_param(url, "page", page - 1)
        return Response(
            {
                "count": count,
                "next": replace_query_param(url, "page", page + 1) if page < last else None,
                "previous": previous,
                "results": self.get_serializer(items, many=True).data,
            }
        )


class CourseSponsoredView(APIView):
    """Sponsored courses for the home page: up to two (?limit=, at most
    four), picked at random from every course with a boost running, so each
    paying trainer gets seen. Always shown labelled "Sponsored"."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request):
        from courses.promotion import HOME_SLOTS, sponsored

        try:
            limit = max(1, min(4, int(request.query_params.get("limit") or HOME_SLOTS)))
        except ValueError:
            limit = HOME_SLOTS
        courses = sponsored(_courses(), limit)
        return Response(
            {"results": CourseCardSerializer(courses, many=True, context={"request": request}).data}
        )


def browse_courses(params):
    """The course list's filters and sort, for the list and for site search."""
    courses = _courses()
    trade = params.get("trade")
    if trade:
        teaching = Programme.objects.filter(
            is_active=True, trade__is_active=True, trade__slug=trade
        ).values("provider_id")
        courses = courses.filter(pk__in=teaching)
    category = params.get("category")
    if category:
        teaching = Programme.objects.filter(
            is_active=True, trade__is_active=True, trade__category__slug=category
        ).values("provider_id")
        courses = courses.filter(pk__in=teaching)
    words = " ".join(str(params.get("q") or "").split())[:80]
    if words:
        trades = Programme.objects.filter(is_active=True).filter(
            Q(trade__name__icontains=words) | Q(title__icontains=words)
        )
        lessons = ProviderVideo.objects.shown().filter(
            Q(title__icontains=words) | Q(description__icontains=words)
        )
        courses = courses.filter(
            Q(name__icontains=words)
            | Q(area__name__icontains=words)
            | Q(offer_title__icontains=words)
            | Q(offer_summary__icontains=words)
            | Q(pk__in=trades.values("provider_id"))
            | Q(course_offer_id__in=lessons.values("course_id"))
            | Q(null_owner__in=lessons.filter(course__isnull=True).values("provider_id"))
        )
    level = params.get("level")
    if level:
        courses = courses.filter(offer_level=level)
    if params.get("featured") in ("1", "true"):
        courses = courses.filter(featured=True)
    if params.get("price") == "free":
        courses = courses.filter(charges=False)
    elif params.get("price") == "paid":
        courses = courses.filter(charges=True)
    sort = CourseListView.SORTS.get(params.get("sort") or "")
    if sort:
        courses = courses.order_by(*sort)
    return courses


class CourseDetailView(APIView):
    """One online course's lessons, in order: at /learn/<area>/<centre> for
    the centre's first, ?course=<slug> for its others."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request, area_slug, slug):
        course = find_course(area_slug, slug, request.query_params.get("course") or "")
        # No approved lessons is a 404 rather than an empty course: an empty
        # page at a public address reads as a broken one.
        if course is None:
            raise NotFound("No such course.")
        # Cached and served to everybody, so always the stranger's view:
        # locked lessons without their files. /access/ adds what this viewer
        # may watch, after the page has loaded.
        from courses.access import gate_for, offer_for
        from courses.learner import rating_summary

        lessons = course_lessons(course)
        context = {"request": request, "gate": gate_for(course, None, videos=lessons)}
        offer = offer_for(course)
        return Response(
            {
                "course": CourseCardSerializer(course, context=context).data,
                "lessons": ProviderVideoSerializer(lessons, many=True, context=context).data,
                "details": {
                    "summary": offer.summary if offer else "",
                    "outcomes": offer.lines("outcomes") if offer else [],
                    "tools": offer.lines("tools") if offer else [],
                    "level": offer.level if offer else "",
                    "sale_ends_at": offer.sale_ends_at if offer and offer.on_sale else None,
                    # Paused by the trainer: its buyers keep it, nobody new buys.
                    "for_sale": bool(offer is None or offer.is_active),
                },
                "ratings": rating_summary(course),
                # The centre's other online courses, for "More from <centre>".
                "other_courses": CourseCardSerializer(
                    [
                        row
                        for row in _courses().filter(pk=course.pk)
                        if row.course_offer_id != course.course_offer_id
                    ],
                    many=True,
                    context={"request": request},
                ).data,
                # Learning it in person: the bundle offered once the videos
                # are done.
                "programmes": [
                    {
                        "id": programme.id,
                        "title": programme.title,
                        "trade": programme.trade.name,
                        "fee": f"{programme.fee:.2f}",
                        "duration_weeks": programme.duration_weeks,
                    }
                    for programme in course.active_programmes
                ],
            }
        )
