"""Public read API for provider search, the map and the profile screen.

Everything here is anonymous and read-only. Ranking is by distance, never by
who paid most, which is what keeps the ordering defensible.
"""

from django.contrib.auth import get_user
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point, Polygon
from django.contrib.gis.measure import D
from django.db.models import Avg, Count, Exists, Max, Min, OuterRef, Prefetch
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from django_ratelimit.core import is_ratelimited
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.listed import listed_course_q, with_a_listed_course
from catalog.models import Programme
from core.money import money
from core.network import canonical_client_ip, ratelimit_client_ip
from geography.models import Area, Region

from .filters import ProviderFilter
from .models import Provider, ProviderPhoto, ProviderVideo
from .profile_views import record_view
from .serializers import ProviderDetailSerializer, ProviderListSerializer, ProviderPinSerializer

# Section 04 warns against thin templates with a place name swapped in. A
# generated page needs real inventory behind it before it is worth indexing.
MIN_LISTINGS_FOR_GENERATED_PAGE = 3

DEFAULT_RADIUS_KM = 10
MAX_RADIUS_KM = 100

# The most pins the home map is sent: far more workshops than are listed today.
MAX_PINS = 2000


def _point_from_query(params):
    """Read lat/lng off the query string, or return None."""
    lat, lng = params.get("lat"), params.get("lng")
    if lat is None and lng is None:
        return None
    if lat is None or lng is None:
        raise ValidationError({"detail": _("Provide both lat and lng, or neither.")})
    try:
        return Point(float(lng), float(lat), srid=4326)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"detail": _("lat and lng must be numbers.")}) from exc


def _radius_from_query(params):
    """Read radius_km off the query string, defaulting to 10.

    Capped because "near me" stops meaning anything long before it reaches the
    far side of the country, and an unbounded radius turns a distance search
    into a full-table scan anyone can ask for.
    """
    raw = params.get("radius_km")
    if raw is None:
        return DEFAULT_RADIUS_KM
    try:
        radius_km = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"detail": _("radius_km must be a number.")}) from exc
    # `not (a < x <= b)` rather than two comparisons, so NaN is refused too.
    if not (0 < radius_km <= MAX_RADIUS_KM):
        raise ValidationError(
            {
                "detail": _("radius_km must be more than 0 and at most %(max)s.")
                % {"max": MAX_RADIUS_KM}
            }
        )
    return radius_km


@extend_schema(
    parameters=[
        OpenApiParameter("lat", OpenApiTypes.NUMBER, description="Search origin latitude"),
        OpenApiParameter("lng", OpenApiTypes.NUMBER, description="Search origin longitude"),
        OpenApiParameter("radius_km", OpenApiTypes.NUMBER, description="Default 10, at most 100"),
        OpenApiParameter("bbox", OpenApiTypes.STR, description="minLng,minLat,maxLng,maxLat"),
        OpenApiParameter("trade", OpenApiTypes.STR),
        OpenApiParameter("area", OpenApiTypes.STR),
        OpenApiParameter("region", OpenApiTypes.STR),
        OpenApiParameter("max_fee", OpenApiTypes.NUMBER),
        OpenApiParameter("verified_only", OpenApiTypes.BOOL),
        OpenApiParameter("q", OpenApiTypes.STR, description="Fuzzy name and trade search"),
        OpenApiParameter(
            "places",
            OpenApiTypes.INT,
            description="Only providers with a course that can seat a group this size",
        ),
        OpenApiParameter(
            "sort",
            OpenApiTypes.STR,
            description="best (default: best match), nearest, cheapest, soonest or rated",
        ),
    ]
)
class ProviderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ProviderListSerializer
    filterset_class = ProviderFilter

    def get_queryset(self):
        queryset = Provider.objects.published().for_card().with_related()
        if getattr(self, "action", "list") != "retrieve":
            # Search and the map list only workshops with something to join:
            # at least one listed course (catalog/listed.py). One with none
            # showed as "Fee not listed / Duration not listed" with no trade.
            # Its own page stays reachable.
            queryset = with_a_listed_course(queryset)

        # Map view: everything inside the visible rectangle.
        bbox = self.request.query_params.get("bbox")
        if bbox:
            try:
                min_lng, min_lat, max_lng, max_lat = (float(v) for v in bbox.split(","))
            except ValueError as exc:
                raise ValidationError(
                    {"detail": _("bbox must be minLng,minLat,maxLng,maxLat.")}
                ) from exc
            queryset = queryset.filter(
                location__within=Polygon.from_bbox((min_lng, min_lat, max_lng, max_lat))
            )

        origin = _point_from_query(self.request.query_params)
        if origin is not None:
            radius_km = _radius_from_query(self.request.query_params)
            return (
                queryset.annotate(distance=Distance("location", origin))
                .filter(distance__lte=D(km=radius_km))
                .order_by("distance", "name", "pk")
            )

        # for_card() annotates aggregates, which introduces a GROUP BY, and
        # Django treats a grouped queryset as unordered even when the model has
        # Meta.ordering. Paginating an unordered queryset silently repeats and
        # drops rows between pages, so the ordering is stated explicitly.
        return queryset.order_by("name", "pk")

    def get_serializer_class(self):
        return ProviderDetailSerializer if self.action == "retrieve" else ProviderListSerializer

    def filter_queryset(self, queryset):
        """The filters, then the order the visitor chose.

        Best match first when there are search words (the trigram similarity
        the search annotates), and otherwise the order get_queryset set:
        nearest when a point was given, else A to Z. "nearest" with no point
        measures from the chosen area's centre.
        """
        queryset = super().filter_queryset(queryset)
        if self.action != "list":
            return queryset
        return sort_providers(queryset, self.request.query_params)

    @extend_schema(responses=ProviderPinSerializer(many=True))
    @action(detail=False, url_path="pins", pagination_class=None)
    def pins(self, request):
        """Every listed workshop as a pin, for the home page's map of Ghana.

        Unpaginated, because a map that showed only page one would be a quiet
        lie about how many workshops there are and where. Capped all the same,
        so the response stays a size a phone can load.
        """
        from marketplace.models import Product

        on_sale = Product.objects.visible().filter(seller__provider=OuterRef("pk"))
        queryset = (
            self.filter_queryset(self.get_queryset())
            .annotate(has_shop=Exists(on_sale))
            .order_by("-created_at", "pk")[:MAX_PINS]
        )
        return Response(
            ProviderPinSerializer(queryset, many=True, context={"request": request}).data
        )

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        params = request.query_params
        if params.get("q") and not params.get("bbox") and params.get("page") in (None, "", "1"):
            from search.log import record

            record(params.get("q"), "training", response.data.get("count", 0), request)
        return response


@extend_schema_view(get=extend_schema(operation_id="providers_retrieve_by_slug"))
class ProviderBySlugView(RetrieveAPIView):
    """The profile at its public address, /<area>/<provider-slug>."""

    serializer_class = ProviderDetailSerializer

    def get_object(self):
        # Videos only here, not in with_related: the search list never shows
        # them, and every list request would pay for the extra query.
        shown_videos = Prefetch(
            "videos",
            queryset=ProviderVideo.objects.shown()
            .in_first_course()
            .in_course_order()
            .prefetch_related("captions"),
            to_attr="shown_videos",
        )
        # The one-of-a-kind photos the profile places itself: the way in, for
        # "find the gate", and the master's portrait.
        single_photos = Prefetch(
            "photos",
            queryset=ProviderPhoto.objects.approved()
            .filter(kind__in=[ProviderPhoto.Kind.ENTRANCE, ProviderPhoto.Kind.PORTRAIT])
            .order_by("-created_at"),
            to_attr="single_photos",
        )
        return get_object_or_404(
            Provider.objects.published()
            .for_card()
            .with_related()
            .prefetch_related(shown_videos, single_photos),
            area__slug=self.kwargs["area_slug"],
            slug=self.kwargs["slug"],
        )


class UpcomingIntakeSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    places_remaining = serializers.IntegerField(allow_null=True)
    course = serializers.CharField(source="programme.title")
    trade = serializers.CharField(source="programme.trade.name")
    trade_colour = serializers.CharField(source="programme.trade.colour")
    provider = serializers.CharField(source="programme.provider.name")
    area = serializers.CharField(source="programme.provider.area.name")
    area_slug = serializers.CharField(source="programme.provider.area.slug")
    slug = serializers.CharField(source="programme.provider.slug")


class UpcomingIntakesView(APIView):
    """The next courses to start, soonest first: the search page's departures board.

    Only what a trainee could actually join: an open intake, with places left,
    on an active course at a published workshop. Narrowed by the same trade,
    area and region a search uses. Not paginated: the board shows a handful.
    """

    authentication_classes = []
    permission_classes = []

    @extend_schema(
        parameters=[
            OpenApiParameter("trade", str),
            OpenApiParameter("area", str),
            OpenApiParameter("region", str),
            OpenApiParameter("limit", int, description="At most 12. Default 6."),
        ],
        responses={200: UpcomingIntakeSerializer(many=True)},
    )
    def get(self, request):
        from django.db.models import Q
        from django.utils import timezone

        from catalog.models import Intake

        intakes = (
            Intake.objects.filter(
                listed_course_q("programme__"),
                is_open=True,
                start_date__gte=timezone.localdate(),
            )
            .filter(Q(places_remaining__isnull=True) | Q(places_remaining__gt=0))
            .select_related("programme__trade", "programme__provider__area")
            .order_by("start_date", "pk")
        )
        params = request.query_params
        if params.get("trade"):
            intakes = intakes.filter(programme__trade__slug=params["trade"])
        if params.get("area"):
            intakes = intakes.filter(programme__provider__area__slug=params["area"])
        if params.get("region"):
            intakes = intakes.filter(programme__provider__area__region__slug=params["region"])
        try:
            limit = max(1, min(12, int(params.get("limit", 6))))
        except ValueError:
            limit = 6
        return Response(UpcomingIntakeSerializer(intakes[:limit], many=True).data)


class ProfileViewedView(APIView):
    """The profile page saying it was opened. Counts toward Screen 5's views.

    Sent with navigator.sendBeacon, which cannot attach a CSRF header, so DRF
    authentication is switched off here: with it on, a signed-in visitor's
    beacon would be refused for want of a token. Nothing is read or changed on
    anybody's behalf — the worst a forged request can do is add one view,
    once per connection per day — and the signed-in user can still be read
    from the session, which is all the staff and owner exclusions need.

    Always answers 204 for a published listing, counted or not, so the
    response says nothing about who is excluded or already counted.
    """

    authentication_classes = []
    permission_classes = []

    @extend_schema(request=None, responses={204: None})
    def post(self, request, pk):
        provider = get_object_or_404(Provider.objects.published(), pk=pk)
        if is_ratelimited(
            request,
            group="profile-viewed",
            key=ratelimit_client_ip,
            rate="60/m",
            increment=True,
        ):
            return Response(status=429)

        record_view(
            provider,
            client_ip=canonical_client_ip(request) or "",
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
            # From the session directly: with authentication off, DRF sets
            # the request's user to anonymous, including on the Django request.
            user=get_user(request._request),
        )
        return Response(status=204)


class TradeAreaSummarySerializer(serializers.Serializer):
    """Documents the generated-page payload so the frontend is not guessing."""

    provider_count = serializers.IntegerField()
    lowest_fee = serializers.CharField(allow_null=True)
    highest_fee = serializers.CharField(allow_null=True)
    average_fee = serializers.CharField(allow_null=True)
    shortest_weeks = serializers.IntegerField(allow_null=True)
    longest_weeks = serializers.IntegerField(allow_null=True)
    has_enough_inventory_to_index = serializers.BooleanField()
    minimum_for_indexing = serializers.IntegerField()


class IndexableTrainingPagesView(APIView):
    """Every /<place>/<trade>-training page with enough workshops to be listed
    in the sitemap, in one answer.

    The same rule as TradeAreaSummaryView (MIN_LISTINGS_FOR_GENERATED_PAGE
    workshops with a listed course; regions only once launched), worked out in
    two grouped queries. The sitemap used to ask the summary for every trade in
    every place, one request each, and took over a minute: long enough for a
    search engine to give up on it.
    """

    @extend_schema(responses={200: None})
    def get(self, request):
        listed = Programme.objects.filter(listed_course_q())
        regions = (
            listed.filter(provider__area__region__is_launched=True)
            .values("trade__slug", "provider__area__region__slug")
            .annotate(workshops=Count("provider", distinct=True))
            .filter(workshops__gte=MIN_LISTINGS_FOR_GENERATED_PAGE)
            .order_by("trade__slug", "provider__area__region__slug")
        )
        areas = (
            listed.values("trade__slug", "provider__area__slug")
            .annotate(workshops=Count("provider", distinct=True))
            .filter(workshops__gte=MIN_LISTINGS_FOR_GENERATED_PAGE)
            .order_by("trade__slug", "provider__area__slug")
        )
        pages = [
            {
                "trade": row["trade__slug"],
                "place": row["provider__area__region__slug"],
                "scope": "region",
            }
            for row in regions
        ] + [
            {"trade": row["trade__slug"], "place": row["provider__area__slug"], "scope": "area"}
            for row in areas
        ]
        return Response({"results": pages})


class TradeAreaSummaryView(APIView):
    """Numbers for a generated area page: how many workshops, and what they cost.

    Section 04 insists these pages be genuinely useful rather than thin
    templates, and names the computed fee-range paragraph as the example. This
    is the endpoint behind it.
    """

    @extend_schema(
        parameters=[
            OpenApiParameter("trade", OpenApiTypes.STR, required=True),
            OpenApiParameter("area", OpenApiTypes.STR),
            OpenApiParameter("region", OpenApiTypes.STR),
        ],
        responses={200: TradeAreaSummarySerializer},
    )
    def get(self, request):
        trade = request.query_params.get("trade")
        if not trade:
            raise ValidationError({"detail": _("trade is required.")})

        programmes = Programme.objects.filter(listed_course_q(), trade__slug__iexact=trade)
        area = request.query_params.get("area")
        region = request.query_params.get("region")
        if area:
            # Area pages remain available independently of the wider region
            # launch switch. This lets useful town-level inventory surface
            # without accidentally publishing the whole region.
            public_area = get_object_or_404(Area, slug__iexact=area)
            programmes = programmes.filter(provider__area=public_area)
        if region:
            # `is_launched` is the publication boundary for generated region
            # pages. Applying it here matters because a direct URL can call
            # this endpoint without first passing through the region index.
            public_region = get_object_or_404(
                Region,
                slug__iexact=region,
                is_launched=True,
            )
            programmes = programmes.filter(provider__area__region=public_region)

        stats = programmes.aggregate(
            provider_count=Count("provider", distinct=True),
            lowest_fee=Min("fee"),
            highest_fee=Max("fee"),
            average_fee=Avg("fee"),
            shortest_weeks=Min("duration_weeks"),
            longest_weeks=Max("duration_weeks"),
        )
        provider_count = stats["provider_count"] or 0

        return Response(
            {
                **stats,
                "lowest_fee": money(stats["lowest_fee"]),
                "highest_fee": money(stats["highest_fee"]),
                "average_fee": money(stats["average_fee"]),
                # The frontend uses this to decide between rendering a real page
                # and returning noindex. Ninety empty pages for one region is
                # the exact failure Section 04 warns about.
                "has_enough_inventory_to_index": provider_count >= MIN_LISTINGS_FOR_GENERATED_PAGE,
                "minimum_for_indexing": MIN_LISTINGS_FOR_GENERATED_PAGE,
            }
        )


def sort_providers(queryset, params):
    """Order a provider search by params["sort"]; see ProviderViewSet.filter_queryset."""
    from django.db.models import F

    sort = params.get("sort") or "best"
    if sort == "rated":
        # Best rated: the average, then how many reviews back it; centres
        # with none come last.
        return queryset.order_by(
            F("rating_average").desc(nulls_last=True), "-rating_count", "name", "pk"
        )
    if sort == "cheapest":
        return queryset.order_by(F("lowest_fee").asc(nulls_last=True), "name", "pk")
    if sort == "soonest":
        return queryset.order_by(F("next_intake").asc(nulls_last=True), "name", "pk")
    if sort == "nearest":
        if "distance" in queryset.query.annotations:
            return queryset.order_by("distance", "name", "pk")
        origin = _area_origin(params)
        if origin is not None:
            return queryset.annotate(distance=Distance("location", origin)).order_by(
                "distance", "name", "pk"
            )
        return queryset
    if "similarity" in queryset.query.annotations and "distance" not in queryset.query.annotations:
        return queryset.order_by("-similarity", "name", "pk")
    return queryset


def _area_origin(params):
    """The centre of the area searched for, by slug or named in the words."""
    from geography.models import Area
    from search.understand import understand

    slug = params.get("area")
    area = Area.objects.filter(slug=slug).first() if slug else None
    if area is None and params.get("q"):
        area = understand(params.get("q")).area
    return area.centroid if area is not None and area.centroid is not None else None
