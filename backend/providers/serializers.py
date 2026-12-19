"""Serializers for provider search and the provider profile.

The list card carries fee, duration and next intake, because Section 04 calls
that the single most important layout decision in the product: it lets someone
rule a provider out without a tap. Those three come from annotations set in the
queryset, not from per-row queries.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from catalog.models import Intake, Programme
from core.media import public_url
from core.placeholders import real_name
from geography.models import Area, Region

from .models import GovernmentStatus, Provider, ProviderPhoto, ProviderVideo, Verification


def teacher_name(provider):
    """Who teaches, by name: the master or madam the listing names, else the
    owner's name on the listing, else the full name on the owner's trainer
    account. A role typed into a name box ("Owner") or a stand-in ("tbc") is
    skipped at each step, and "" means nobody is named."""
    from .models import ProviderMembership

    for candidate in (provider.lead_trainer_name, provider.owner_name):
        name = real_name(candidate)
        if name:
            return name
    owner = (
        provider.trainer_memberships.filter(role=ProviderMembership.Role.OWNER)
        .select_related("trainer")
        .order_by("created_at")
        .first()
    )
    return real_name(owner.trainer.full_name) if owner else ""


class RegionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Region
        fields = ["id", "name", "slug"]


class AreaSerializer(serializers.ModelSerializer):
    region = RegionSerializer(read_only=True)

    class Meta:
        model = Area
        fields = ["id", "name", "slug", "region"]


class ProviderPhotoSerializer(serializers.ModelSerializer):
    # Not the plain ImageField: DRF would build the URL from the request, and
    # a server-rendered request arrives on loopback. See core/media.py.
    image = serializers.SerializerMethodField()
    before = serializers.SerializerMethodField()

    class Meta:
        model = ProviderPhoto
        # kind lets the profile show the workshop and the work as two groups.
        # A picture of a tidy yard and a picture of a finished gate answer
        # different questions, and one undifferentiated gallery loses that.
        fields = ["id", "kind", "image", "caption", "before"]

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_image(self, obj):
        return public_url(obj.image.url, self.context.get("request")) if obj.image else None

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_before(self, obj):
        """The same work before it was done, for the before-and-after slider."""
        try:
            before = obj.before
        except ProviderPhoto.DoesNotExist:
            return None
        # Staff approve each photo on its own, the 'before' included.
        if not before.image or not before.is_approved:
            return None
        return public_url(before.image.url, self.context.get("request"))


class VerificationBadgeSerializer(serializers.ModelSerializer):
    """What Fliiptech checked, when, and by whom — in plain words.

    Never merged with government status. Screen 3 states outright that this is
    not a government accreditation, and that disclaimer holds because the two
    are separate objects all the way down to the database.
    """

    officer = serializers.CharField(source="officer.get_full_name", read_only=True)

    class Meta:
        model = Verification
        fields = ["visited_on", "checks_performed", "outcome", "expires_on", "officer"]


class GovernmentStatusSerializer(serializers.ModelSerializer):
    """CTVET status exactly as documented, never inferred.

    Every field here can say no. `registration_status` defaults to "not_claimed"
    and that value is rendered, not hidden — a field that can say no is what
    makes it mean anything when it says yes.
    """

    registration_status_display = serializers.CharField(
        source="get_registration_status_display", read_only=True
    )
    accreditation_status_display = serializers.CharField(
        source="get_accreditation_status_display", read_only=True
    )

    class Meta:
        model = GovernmentStatus
        fields = [
            "registration_status",
            "registration_status_display",
            "registration_number",
            "accreditation_status",
            "accreditation_status_display",
            "documented_on",
            "source_note",
        ]


class IntakeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Intake
        fields = ["id", "start_date", "places_offered", "places_remaining", "is_open"]


class ProgrammeSerializer(serializers.ModelSerializer):
    trade = serializers.SerializerMethodField()
    trade_slug = serializers.CharField(source="trade.slug", read_only=True)
    trade_colour = serializers.CharField(source="trade.colour", read_only=True)
    intakes = serializers.SerializerMethodField()
    trainers = serializers.SerializerMethodField()

    def get_trade(self, obj) -> str:
        # "Other" says nothing; the trainer's own words for it do.
        return obj.trade_other or obj.trade.name

    class Meta:
        model = Programme
        fields = [
            "id",
            "title",
            "trade",
            "trade_slug",
            "trade_colour",
            "fee",
            "instalments_allowed",
            "instalment_count",
            "instalment_deposit_percent",
            "instalment_interval",
            "instalment_note",
            # The receipt on the listing: what the fee covers, and roughly what
            # the rest costs.
            "fee_includes_tools",
            "fee_includes_materials",
            "fee_includes_ppe",
            "fee_includes_certificate",
            "certificate_awarded",
            "extra_costs",
            "extra_costs_note",
            "duration_weeks",
            "hours_per_week",
            "weekly_schedule",
            "capacity",
            "intakes",
            # A school's grouping, and who teaches the course.
            "department",
            "trainers",
        ]

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_trainers(self, obj):
        from .school import public_trainers

        return public_trainers(obj, request=self.context.get("request"))

    @extend_schema_field(IntakeSerializer(many=True))
    def get_intakes(self, obj):
        from django.utils import timezone

        upcoming = sorted(
            (
                intake
                for intake in obj.intakes.all()
                if intake.is_open
                and intake.start_date >= timezone.localdate()
                and (intake.places_remaining is None or intake.places_remaining > 0)
            ),
            key=lambda intake: (intake.start_date, intake.pk),
        )
        return IntakeSerializer(upcoming, many=True).data


class ProviderListSerializer(serializers.ModelSerializer):
    """The search result card."""

    area = serializers.CharField(source="area.name", read_only=True)
    area_slug = serializers.CharField(source="area.slug", read_only=True)
    region = serializers.CharField(source="area.region.name", read_only=True)

    # Annotated on the queryset. See ProviderQuerySet.for_card.
    lowest_fee = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    shortest_duration_weeks = serializers.IntegerField(read_only=True)
    next_intake = serializers.DateField(read_only=True)
    distance_m = serializers.SerializerMethodField()

    # Two badges, never one.
    site_visit = serializers.SerializerMethodField()
    government_status = serializers.SerializerMethodField()

    primary_photo = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField()
    trade = serializers.SerializerMethodField()
    # Screen 2 plots these. Without them the map has nothing to draw, which is
    # why they are on the list serializer rather than only on the detail one.
    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()
    listing_confirmed_on = serializers.DateTimeField(source="last_confirmed_at", read_only=True)
    is_stale = serializers.BooleanField(source="is_listing_stale", read_only=True)
    # Trainees' stars: {"average": 4.6, "count": 23}, average null with none.
    rating = serializers.SerializerMethodField()

    class Meta:
        model = Provider
        fields = [
            "id",
            "name",
            "slug",
            "area",
            "area_slug",
            "region",
            "lowest_fee",
            "shortest_duration_weeks",
            "next_intake",
            "distance_m",
            "site_visit",
            "government_status",
            "primary_photo",
            "logo",
            "trade",
            "lat",
            "lng",
            "listing_confirmed_on",
            "is_stale",
            "rating",
        ]

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_rating(self, obj):
        from .centre_reviews import card_rating

        return card_rating(obj)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_trade(self, obj):
        """The trade the card is marked with: name, slug and colour, or null.

        The one being searched for when the search names a trade, so a welding
        search never shows a workshop's cheaper plumbing course as its label.
        Otherwise the trade of its cheapest course, the one "fee from" quotes.
        Read from the prefetched courses, so it adds no query.
        """
        programmes = [p for p in obj.programmes.all() if p.is_active and p.trade.is_active]
        if not programmes:
            return None
        request = self.context.get("request")
        wanted = request.query_params.get("trade") if request is not None else None
        chosen = next((p for p in programmes if p.trade.slug == wanted), None) or min(
            programmes, key=lambda p: (p.fee, p.pk)
        )
        return {"name": chosen.trade.name, "slug": chosen.trade.slug, "colour": chosen.trade.colour}

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_distance_m(self, obj):
        distance = getattr(obj, "distance", None)
        return round(distance.m) if distance is not None else None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_site_visit(self, obj):
        visit = next(iter(obj.verifications.all()), None)
        if visit is None:
            return None
        return {"visited_on": visit.visited_on, "outcome": visit.outcome}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_government_status(self, obj):
        status = getattr(obj, "government_status", None)
        if status is None:
            # Absent is a real answer and is rendered as such.
            return {"registration_status": "not_claimed", "label": "Not claimed"}
        return {
            "registration_status": status.registration_status,
            "label": status.get_registration_status_display(),
        }

    @extend_schema_field(serializers.FloatField())
    def get_lat(self, obj):
        return obj.location.y

    @extend_schema_field(serializers.FloatField())
    def get_lng(self, obj):
        return obj.location.x

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_logo(self, obj):
        """Absolute, like primary_photo, and null when the workshop has none.

        Most will have none: the target provider is a master craft person in
        the informal sector. The card falls back to initials rather than
        leaving a hole.
        """
        if not obj.logo:
            return None
        return public_url(obj.logo.url, self.context.get("request"))

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_primary_photo(self, obj):
        photo = next(iter(obj.photos.all()), None)
        if photo is None:
            return None
        return public_url(photo.image.url, self.context.get("request"))


class ProviderPinSerializer(ProviderListSerializer):
    """One pin on the home page's map of Ghana: where, who, and what.

    The card's own photo, trade and place, so a pin and a search result never
    disagree, plus two things only the map shows: whether the workshop also
    has a shop with something on sale, and when it joined, for "Just joined".
    """

    region_slug = serializers.CharField(source="area.region.slug", read_only=True)
    has_shop = serializers.BooleanField(read_only=True)
    joined = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta(ProviderListSerializer.Meta):
        fields = [
            "id",
            "name",
            "slug",
            "area",
            "area_slug",
            "region",
            "region_slug",
            "primary_photo",
            "trade",
            "lat",
            "lng",
            "has_shop",
            "joined",
        ]


class VideoSourceSerializer(serializers.Serializer):
    quality = serializers.IntegerField(help_text="Short side in pixels: 360 or 720.")
    url = serializers.URLField()
    bytes = serializers.IntegerField(allow_null=True)


def video_sources(video, request=None):
    """The encoded files a player may choose between, smallest first.

    Public files only. A video still under review has its files in private
    storage, and this never looks there.
    """
    sources = []
    for quality in (360, 720):
        file = getattr(video, f"public_{quality}")
        if file:
            sources.append(
                {
                    "quality": quality,
                    "url": public_url(file.url, request),
                    "bytes": getattr(video, f"size_{quality}"),
                }
            )
    return sources


class ProviderVideoSerializer(serializers.ModelSerializer):
    """An approved video as a listing plays it.

    `kind` says which player: an upload plays from our own files, a "youtube"
    one is a link added before uploads existed and carries only its id, from
    which the page builds every address itself.

    `locked` is a lesson of a paid course this viewer has not bought: it
    comes with its title, length and still, so a trainee can see what they
    would be buying, and without its sources. `sign_in` is a lesson that
    would play once the viewer signs in (courses/access.py: every lesson
    needs an account). Either way there are no sources, no stream and no
    YouTube id. Fails closed: with no gate in the context, one is worked out
    with no viewer, which allows nothing.
    """

    kind = serializers.SerializerMethodField()
    poster = serializers.SerializerMethodField()
    sources = serializers.SerializerMethodField()
    stream = serializers.SerializerMethodField()
    captions = serializers.SerializerMethodField()
    locked = serializers.SerializerMethodField()
    sign_in = serializers.SerializerMethodField()
    youtube_id = serializers.SerializerMethodField()

    class Meta:
        model = ProviderVideo
        fields = [
            "id",
            "title",
            "kind",
            "youtube_id",
            "duration_seconds",
            "poster",
            "sources",
            "stream",
            "captions",
            "locked",
            "sign_in",
            "section",
            "description",
        ]

    def _gate(self, obj):
        from courses.access import course_of, gate_for

        # One course's lessons share the gate their caller made for it.
        if self.context.get("gate") is not None:
            return self.context["gate"]
        gates = self.context.setdefault("gates", {})
        key = (obj.provider_id, obj.course_id)
        if key not in gates:
            gates[key] = gate_for(course_of(obj), self.context.get("viewer"))
        return gates[key]

    @extend_schema_field(serializers.ChoiceField(choices=["upload", "youtube"]))
    def get_kind(self, obj):
        return "youtube" if obj.is_youtube else "upload"

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_poster(self, obj):
        if not obj.public_poster:
            return None
        return public_url(obj.public_poster.url, self.context.get("request"))

    @extend_schema_field(VideoSourceSerializer(many=True))
    def get_sources(self, obj):
        if not self._gate(obj).may_watch(obj):
            return []
        return video_sources(obj, self.context.get("request"))

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_stream(self, obj):
        """The HLS master playlist, for players that can change sharpness."""
        if not self._gate(obj).may_watch(obj):
            return None
        from .video_hls import stream_url

        return stream_url(obj, self.context.get("request"))

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_captions(self, obj):
        """Languages with captions; the words come from the API, behind the
        same lock as the video."""
        return lesson_captions(obj, self.context.get("request"))

    @extend_schema_field(serializers.BooleanField())
    def get_locked(self, obj):
        return self._gate(obj).is_locked(obj)

    @extend_schema_field(serializers.BooleanField())
    def get_sign_in(self, obj):
        return self._gate(obj).needs_sign_in(obj)

    @extend_schema_field(serializers.CharField(allow_blank=True))
    def get_youtube_id(self, obj):
        return obj.youtube_id if self._gate(obj).may_watch(obj) else ""


def lesson_captions(video, request=None):
    from django.urls import reverse

    from core.media import public_url

    return [
        {
            "language": caption.language,
            "label": caption.label,
            "url": public_url(
                reverse("lesson-captions", args=[video.pk, caption.language]), request
            ),
        }
        for caption in video.captions.all()
    ]


class ProviderDetailSerializer(ProviderListSerializer):
    """The profile screen. Everything above the fold answers one question:
    should I trust this workshop with my money."""

    photos = ProviderPhotoSerializer(many=True, read_only=True)
    entrance_photo = serializers.SerializerMethodField()
    master = serializers.SerializerMethodField()
    videos = serializers.SerializerMethodField()
    online_courses = serializers.SerializerMethodField()
    programmes = serializers.SerializerMethodField()
    verifications = VerificationBadgeSerializer(many=True, read_only=True)
    government_status_detail = serializers.SerializerMethodField()
    contact_phone = serializers.SerializerMethodField()

    class Meta(ProviderListSerializer.Meta):
        fields = ProviderListSerializer.Meta.fields + [
            "address",
            # Public directions, never the private landmark: see Provider.directions.
            "directions",
            "entrance_photo",
            "master",
            "owner_name",
            "photos",
            "videos",
            "online_courses",
            "programmes",
            "verifications",
            "government_status_detail",
            "contact_phone",
        ]

    def _single_photo_url(self, obj, kind):
        """The newest photo of a one-per-workshop kind. ProviderBySlugView prefetches them."""
        photos = getattr(obj, "single_photos", None)
        if photos is None:
            photos = obj.photos.approved().filter(kind=kind).order_by("-created_at")
        photo = next((photo for photo in photos if photo.kind == kind), None)
        return public_url(photo.image.url, self.context.get("request")) if photo else None

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_entrance_photo(self, obj):
        """The way in, for the "find the gate" card."""
        return self._single_photo_url(obj, ProviderPhoto.Kind.ENTRANCE)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_master(self, obj):
        """The master or madam who teaches, for the portrait strip; null if unknown.

        Years in the trade are worked out here from the year they started, so
        the figure does not go stale the way a typed "12 years" would.
        """
        from django.utils import timezone

        portrait = self._single_photo_url(obj, ProviderPhoto.Kind.PORTRAIT)
        if not (real_name(obj.lead_trainer_name) or portrait or obj.in_trade_since):
            return None
        years = (
            max(0, timezone.localdate().year - obj.in_trade_since) if obj.in_trade_since else None
        )
        return {
            # The owner when no other master is named: the form asks for the
            # master only if someone other than the owner teaches. Never a
            # role ("Owner") or a stand-in ("tbc"): see teacher_name.
            "name": teacher_name(obj),
            "portrait": portrait,
            "years_in_trade": years,
            "apprentices_trained": obj.apprentices_trained,
            "languages": obj.teaching_languages,
        }

    @extend_schema_field(ProviderVideoSerializer(many=True))
    def get_videos(self, obj):
        """Approved videos only. Anything waiting for review, or turned down, is
        not public. ProviderBySlugView prefetches them; anything else queries."""
        videos = getattr(obj, "shown_videos", None)
        if videos is None:
            videos = obj.videos.shown().in_first_course().in_course_order()
        from courses.access import gate_for

        # The listing is cached and served to everybody, so it is always the
        # stranger's view: locked lessons go without their files. The course
        # page fetches what this viewer may watch separately.
        videos = list(videos)
        context = {**self.context, "gate": gate_for(obj, None, videos=videos)}
        return ProviderVideoSerializer(videos, many=True, context=context).data

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_online_courses(self, obj):
        """Every online course of the centre on show, as /learn lists them."""
        from .learning import CourseCardSerializer, _courses

        rows = _courses().filter(pk=obj.pk).order_by("course_offer_id")
        return CourseCardSerializer(rows, many=True, context=self.context).data

    @extend_schema_field(ProgrammeSerializer(many=True))
    def get_programmes(self, obj):
        # The workshop is the one being shown, so only the course and its
        # trade decide here; the same rule as catalog/listed.py.
        active = [p for p in obj.programmes.all() if p.is_active and p.trade.is_active]
        return ProgrammeSerializer(active, many=True, context=self.context).data

    @extend_schema_field(GovernmentStatusSerializer(allow_null=True))
    def get_government_status_detail(self, obj):
        status = getattr(obj, "government_status", None)
        if status is None:
            return None
        return GovernmentStatusSerializer(status).data

    @extend_schema_field(serializers.CharField())
    def get_contact_phone(self, obj):
        return str(obj.contact_phone)
