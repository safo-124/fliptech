"""Input validation for passwordless trainer profile onboarding."""

import re

from django.utils import timezone
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema_field
from phonenumber_field.serializerfields import PhoneNumberField
from rest_framework import serializers

from catalog.models import OTHER_TRADE_SLUG, Programme, Trade, other_trade
from core.media import public_url
from core.placeholders import (
    is_placeholder,
    is_role_label,
    landmark_problem,
    name_problem,
    placeholder_error,
)
from geography.models import Area

from .models import (
    Business,
    BusinessDocument,
    PremisesTenure,
    ProviderPhoto,
    ProviderVideo,
    TeachingLanguage,
    TrainerAccount,
)
from .serializers import VideoSourceSerializer, video_sources


class RejectUnknownFieldsMixin:
    """Fail closed when a client attempts to mass-assign a server-owned field."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError(
                    dict.fromkeys(sorted(unknown), _("This field is not accepted."))
                )
        return super().to_internal_value(data)


class TrainerOTPVerifySerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    challenge_id = serializers.UUIDField()
    phone = PhoneNumberField()
    code = serializers.CharField(min_length=4, max_length=8, trim_whitespace=True)


class TrainerEmailCodeRequestSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    email = serializers.EmailField()


class TrainerEmailCodeVerifySerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    challenge_id = serializers.UUIDField()
    email = serializers.EmailField()
    code = serializers.CharField(min_length=4, max_length=8, trim_whitespace=True)


class TrainerIntakeInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    """The intake a trainer offers.

    `places_remaining` is deliberately not accepted. It is an operational
    counter that moves as trainees enrol, not a profile field — letting the
    form post it meant every save silently reset it to the number offered.
    It is seeded from `places_offered` when the intake is created and left
    alone afterwards. See save_owned_profile.
    """

    start_date = serializers.DateField()
    places_offered = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    is_open = serializers.BooleanField(required=False, default=True)

    def validate_start_date(self, value):
        if value > timezone.localdate():
            return value
        # A date already stored on this profile is accepted unchanged. A trainer
        # asked for changes months after submitting would otherwise be blocked
        # by an intake date that expired while they were waiting on the review,
        # on a step they were not asked to revisit.
        if value == self.context.get("current_intake_start_date"):
            return value
        raise serializers.ValidationError(_("Choose a future intake date."))


class TrainerProgrammeInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    trade_id = serializers.PrimaryKeyRelatedField(
        source="trade",
        queryset=Trade.objects.filter(is_active=True),
        required=False,
        allow_null=True,
        default=None,
    )
    # "Other (describe)": the trainer's own words for a trade that is not
    # listed. Sent instead of trade_id; the course goes under the Other trade.
    trade_other = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    title = serializers.CharField(max_length=200)
    # A school's department ("Fashion"). Optional, and blank for a workshop.
    department = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    instalments_allowed = serializers.BooleanField(required=False, default=False)
    # Asked as two choices rather than typed. See Programme.instalment_count.
    instalment_count = serializers.IntegerField(
        min_value=2, max_value=12, required=False, allow_null=True, default=None
    )
    instalment_deposit_percent = serializers.IntegerField(
        min_value=0, max_value=90, required=False, allow_null=True, default=None
    )
    # When the payments after the first fall due: a choice, not typed.
    instalment_interval = serializers.ChoiceField(
        choices=Programme.InstalmentInterval.choices,
        required=False,
        allow_blank=True,
        default="",
    )
    instalment_note = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
    )
    duration_weeks = serializers.IntegerField(min_value=1, max_value=520)
    hours_per_week = serializers.IntegerField(
        min_value=1,
        max_value=168,
        required=False,
        allow_null=True,
        default=None,
    )
    weekly_schedule = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
    )
    fee_includes_tools = serializers.BooleanField(required=False, default=False)
    fee_includes_materials = serializers.BooleanField(required=False, default=False)
    fee_includes_ppe = serializers.BooleanField(required=False, default=False)
    fee_includes_certificate = serializers.BooleanField(required=False, default=False)
    certificate_awarded = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )
    extra_costs = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0,
        required=False,
        allow_null=True,
        default=None,
    )
    extra_costs_note = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )
    capacity = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
        default=None,
    )
    intake = TrainerIntakeInputSerializer(required=False, allow_null=True, default=None)

    # What trainees read on the listing, so a stand-in ("To be changed",
    # "tbc") is refused here, beside the field (core/placeholders.py).
    PUBLIC_TEXT = (
        "title",
        "certificate_awarded",
        "extra_costs_note",
        "instalment_note",
        "weekly_schedule",
    )

    def validate(self, attrs):
        errors = {
            field: placeholder_error(attrs[field])
            for field in self.PUBLIC_TEXT
            if is_placeholder(attrs.get(field))
        }
        self._trade(attrs, errors)
        if not attrs.get("instalments_allowed"):
            attrs["instalment_note"] = ""
            attrs["instalment_count"] = None
            attrs["instalment_deposit_percent"] = None
            attrs["instalment_interval"] = ""
            errors.pop("instalment_note", None)
            if errors:
                raise serializers.ValidationError(errors)
            return attrs
        if attrs.get("instalment_count") is None:
            errors["instalment_count"] = _("Choose how many payments a trainee can make.")
        if not attrs.get("instalment_interval"):
            errors["instalment_interval"] = _("Choose when the payments fall due.")
        # No deposit is stored as empty, so a listing never says "0% first".
        if not attrs.get("instalment_deposit_percent"):
            attrs["instalment_deposit_percent"] = None
        note = (attrs.get("instalment_note") or "").strip()
        if note and re.fullmatch(r"[\d\s.,%]+", note):
            # "30" alone: days, cedis, per cent? A trainee cannot tell.
            errors["instalment_note"] = _(
                'Say what the number means, for example "3 payments over 3 months" '
                'or "pay within 30 days".'
            )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    @staticmethod
    def _trade(attrs, errors):
        """A listed trade, or "Other" with the trainer's own words for it."""
        typed = " ".join((attrs.get("trade_other") or "").split())
        trade = attrs.get("trade")
        if trade is not None and trade.slug != OTHER_TRADE_SLUG:
            attrs["trade_other"] = ""
            return
        if trade is None and not typed:
            errors["trade_id"] = _("Choose a trade, or Other and say what it is.")
            return
        if len(typed) < 3 or not any(ch.isalpha() for ch in typed):
            errors["trade_other"] = _("Say what your trade is, for example Shoe making.")
            return
        attrs["trade"] = other_trade()
        attrs["trade_other"] = typed


class TrainerProfileInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    # --- the person, which lives on TrainerAccount rather than on Provider ---
    # Carried on this one form so the wizard saves everything in a single
    # request: on a connection that drops, two round trips is two chances to
    # lose what was typed.
    full_name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(
        choices=TrainerAccount.Role.choices, required=False, allow_blank=True, default=""
    )
    id_document_type = serializers.ChoiceField(
        choices=TrainerAccount.IdentityDocument.choices,
        required=False,
        allow_blank=True,
        default="",
    )
    id_document_number = serializers.CharField(
        max_length=60, required=False, allow_blank=True, default=""
    )

    # --- who is signing up: an individual, or a school or institute ---
    # Asked once, straight after the phone code. Settable only until the first
    # submission (save_owned_profile ignores a change after that): what staff
    # checked depends on it. Left out, it is not changed, so every form from
    # before institutions existed keeps saving as it did.
    kind = serializers.ChoiceField(choices=Business.Kind.choices, required=False)
    institution_kind = serializers.ChoiceField(
        choices=Business.InstitutionKind.choices, required=False, allow_blank=True
    )
    year_founded = serializers.IntegerField(
        min_value=1900, max_value=2100, required=False, allow_null=True
    )
    office_phone = PhoneNumberField(required=False, allow_blank=True)
    office_email = serializers.EmailField(required=False, allow_blank=True)
    # "I am allowed to act for this institution", stored as a timestamp.
    authority_declared = serializers.BooleanField(required=False, default=False)

    def validate_year_founded(self, value):
        if value is not None and value > timezone.localdate().year:
            raise serializers.ValidationError(_("That year has not happened yet."))
        return value

    # --- the workshop ---
    name = serializers.CharField(max_length=200)
    owner_name = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
    )
    contact_phone = PhoneNumberField()
    area_id = serializers.PrimaryKeyRelatedField(source="area", queryset=Area.objects.all())
    address = serializers.CharField(
        max_length=300,
        required=False,
        allow_blank=True,
        default="",
    )
    landmark = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
    )
    # Public, unlike the landmark above. See Provider.directions.
    directions = serializers.CharField(
        max_length=300,
        required=False,
        allow_blank=True,
        default="",
    )

    # The master who teaches, for the listing's portrait strip.
    lead_trainer_name = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )
    in_trade_since = serializers.IntegerField(
        min_value=1940, max_value=2100, required=False, allow_null=True, default=None
    )
    apprentices_trained = serializers.IntegerField(
        min_value=0, max_value=10000, required=False, allow_null=True, default=None
    )
    teaching_languages = serializers.ListField(
        child=serializers.ChoiceField(choices=TeachingLanguage.choices),
        required=False,
        default=list,
        max_length=len(TeachingLanguage.choices),
    )

    def validate_in_trade_since(self, value):
        if value is not None and value > timezone.localdate().year:
            raise serializers.ValidationError(_("That year has not happened yet."))
        return value

    def validate_teaching_languages(self, value):
        # Once each, in the order offered.
        return [code for code in TeachingLanguage.values if code in value]

    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)

    year_established = serializers.IntegerField(
        min_value=1900, max_value=2100, required=False, allow_null=True
    )
    premises_tenure = serializers.ChoiceField(
        choices=PremisesTenure.choices, required=False, allow_blank=True, default=""
    )
    trainer_count = serializers.IntegerField(
        min_value=0, max_value=500, required=False, allow_null=True
    )
    trainee_count = serializers.IntegerField(
        min_value=0, max_value=5000, required=False, allow_null=True
    )

    # Declarations. Sent as booleans and stored as timestamps: when a trainee
    # disputes a fee, "they ticked a box" is not an answer and "they declared
    # it accurate on 14 March" is.
    declared_accurate = serializers.BooleanField(required=False, default=False)
    site_visit_consent = serializers.BooleanField(required=False, default=False)
    data_consent = serializers.BooleanField(required=False, default=False)

    # Null when saved from a step before the course one. The wizard saves the
    # workshop on the way to the photos, which upload against a saved row, and
    # the course step comes after them. Submission still needs a course: see
    # submission_blockers.
    programme = TrainerProgrammeInputSerializer(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        from django.contrib.gis.geos import Point

        from geography.bounds import location_problem

        from .id_numbers import id_number_problem, tidy_id_number

        # What trainees read on the listing: a stand-in ("To be changed",
        # "tbc", "xxx") is refused beside the field (core/placeholders.py).
        errors = {
            field: placeholder_error(attrs[field])
            for field in ("name", "owner_name", "lead_trainer_name", "address", "directions")
            if is_placeholder(attrs.get(field))
        }
        # A role is not a name: "Owner" would be shown as who teaches.
        for field in ("owner_name", "lead_trainer_name"):
            if field not in errors and is_role_label(attrs.get(field)):
                errors[field] = _("Write the person's name, not their role.")
        # Names someone can be known by, and a landmark someone can find.
        for field in ("name", "full_name"):
            if field not in errors:
                problem = name_problem(attrs.get(field))
                if problem:
                    errors[field] = problem
        problem = landmark_problem(attrs.get("landmark"))
        if problem:
            errors["landmark"] = problem

        # The number must have the shape of the ID type chosen, and is stored
        # one way so the same card typed twice is recognised (one card, one
        # account: see TrainerProfileView.put).
        document_type = attrs.get("id_document_type", "")
        number = tidy_id_number(document_type, attrs.get("id_document_number", ""))
        problem = id_number_problem(document_type, number)
        if problem:
            errors["id_document_number"] = problem
        attrs["id_document_number"] = number

        # The pin must be in Ghana and near the area the listing names. A
        # listing went live headed "Accra Central" with its pin in Finland.
        problem = location_problem(
            Point(attrs["longitude"], attrs["latitude"], srid=4326), attrs.get("area")
        )
        if problem:
            errors["latitude"] = problem
            errors["longitude"] = problem

        # The roles on offer depend on who is signing up: "Head or director"
        # means nothing for one person's yard, "Owner" little for a school.
        kind = attrs.get("kind")
        role = attrs.get("role")
        if (
            role
            and kind == Business.Kind.INSTITUTION
            and role not in TrainerAccount.INSTITUTION_ROLES
        ):
            errors["role"] = _("Choose head or director, administrator, or lead trainer.")
        elif (
            role
            and kind != Business.Kind.INSTITUTION
            and role not in TrainerAccount.INDIVIDUAL_ROLES
        ):
            # No kind sent is a save from before institutions existed: one person.
            errors["role"] = _("Choose owner, manager, or lead trainer.")

        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class TrainerBusinessDocumentUploadSerializer(serializers.Serializer):
    """Documentation for the multipart endpoint, like the ones below."""

    document = serializers.ImageField()
    kind = serializers.ChoiceField(choices=BusinessDocument.Kind.choices)
    number = serializers.CharField(max_length=100, required=False, allow_blank=True)


# --- Upload schemas -------------------------------------------------------
#
# These describe the multipart endpoints in trainer_uploads.py for
# drf-spectacular. They are documentation, NOT validation: the views check
# uploads through admin_upload.validate_image_upload, which is shared with the
# staff photograph endpoint so the two cannot drift, and which reports size and
# type problems in words a trainer can act on. Declaring them here is what
# stops the generated schema silently omitting three endpoints.


class TrainerPhotoUploadSerializer(serializers.Serializer):
    image = serializers.ImageField()
    kind = serializers.ChoiceField(
        choices=ProviderPhoto.Kind.choices, required=False, allow_blank=True
    )
    caption = serializers.CharField(max_length=200, required=False, allow_blank=True)
    # For kind=before: the photo of the finished work it pairs with.
    before_of = serializers.IntegerField(required=False)


class TrainerPhotoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.CharField()
    url = serializers.CharField()
    caption = serializers.CharField()
    before_of = serializers.IntegerField(allow_null=True)


class TrainerVideoInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    """What the trainer is about to send, before any of it is sent.

    The size is what lets an upload that would be refused be refused now,
    rather than after an hour of somebody's mobile data. The name is only
    for the trainer: it is how their screen recognises the same file when
    they pick it again to carry on an upload that was interrupted.
    """

    title = serializers.CharField(max_length=100)
    name = serializers.CharField(max_length=255, allow_blank=True, required=False, default="")
    size = serializers.IntegerField(min_value=1)
    # Which of the centre's online courses the lesson is for. Empty: the first.
    course = serializers.IntegerField(required=False, allow_null=True, default=None)
    # What the phone says the file is. Optional for older screens; when sent
    # it has to be a video, and so does the name's extension (a .jpg was
    # once accepted and only failed hours later, at encoding).
    content_type = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    # The trainer's tick: their own video, everyone in it agreed to be
    # filmed, no child without a guardian. Videos go live before staff watch
    # them, so this is asked every time rather than once at sign-up.
    agreed_to_guidelines = serializers.BooleanField(required=False, default=False)

    VIDEO_EXTENSIONS = {
        "mp4",
        "m4v",
        "mov",
        "3gp",
        "3g2",
        "webm",
        "mkv",
        "avi",
        "mpeg",
        "mpg",
        "ts",
        "wmv",
    }

    def validate(self, attrs):
        errors = {}
        not_a_video = _("That file is not a video. Choose a video from your phone or camera.")
        content_type = (attrs.get("content_type") or "").strip().lower()
        name = attrs.get("name") or ""
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if (
            content_type
            and not content_type.startswith("video/")
            or extension
            and extension not in self.VIDEO_EXTENSIONS
        ):
            errors["name"] = not_a_video
        if not attrs.get("agreed_to_guidelines"):
            errors["agreed_to_guidelines"] = _(
                "Tick the box to confirm this video follows the guidelines."
            )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class TrainerVideoSerializer(serializers.ModelSerializer):
    kind = serializers.SerializerMethodField()
    poster = serializers.SerializerMethodField()
    sources = serializers.SerializerMethodField()

    class Meta:
        model = ProviderVideo
        fields = [
            "id",
            "title",
            "kind",
            "youtube_id",
            "status",
            "review_note",
            "failure_reason",
            "upload_name",
            "upload_size",
            "upload_received",
            "duration_seconds",
            "poster",
            "sources",
            "created_at",
        ]

    @extend_schema_field(serializers.ChoiceField(choices=["upload", "youtube"]))
    def get_kind(self, obj):
        return "youtube" if obj.is_youtube else "upload"

    # Approved videos only, for the same reason as on the public listing:
    # before then the files are in private storage, which no trainer-facing
    # response points at.
    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_poster(self, obj):
        if not obj.public_poster:
            return None
        return public_url(obj.public_poster.url, self.context.get("request"))

    @extend_schema_field(VideoSourceSerializer(many=True))
    def get_sources(self, obj):
        return video_sources(obj, self.context.get("request"))


class TrainerLogoUploadSerializer(serializers.Serializer):
    logo = serializers.ImageField()


class TrainerLogoSerializer(serializers.Serializer):
    url = serializers.CharField()


class TrainerIdentityDocumentSerializer(serializers.Serializer):
    document = serializers.ImageField()
    id_document_type = serializers.ChoiceField(
        choices=TrainerAccount.IdentityDocument.choices, required=False, allow_blank=True
    )


class TrainerCardReadingSerializer(serializers.Serializer):
    number = serializers.CharField(allow_blank=True)
    name = serializers.CharField(allow_blank=True)


class TrainerIdentityStoredSerializer(serializers.Serializer):
    """Deliberately carries no URL.

    Section 10 requires identity documents are never publicly served, so the
    trainer is told whether the upload landed and what could be read from it,
    which is only what they are about to see on their own card anyway.
    """

    stored = serializers.BooleanField()
    reading = serializers.ChoiceField(choices=["read", "unreadable", "unavailable"])
    read = TrainerCardReadingSerializer()
