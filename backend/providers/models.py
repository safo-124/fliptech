"""Provider and everything attached to it.

Two rules from DATA_MODEL.md shape this module and should survive refactoring:

1. Verification and GovernmentStatus are separate tables and are never joined
   into one displayed field. There is deliberately no `is_verified` boolean on
   Provider. A provider can be visited by Fliiptech with no CTVET record, or
   hold a CTVET registration and never have been visited, and both states must
   render honestly. Collapsing them is the change most likely to create a legal
   problem later.

2. Public photographs and private evidence never share a bucket. They are two
   models bound to two storages rather than one model with a visibility flag —
   see the note on ProviderEvidence.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.core.files.storage import storages
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from phonenumber_field.modelfields import PhoneNumberField
from simple_history.models import HistoricalRecords

from core.images import prepare_logo, strip_exif, stripped_name
from core.models import TimeStampedModel


def private_storage():
    """Second R2 bucket, signed URLs only. Configured in settings.STORAGES."""
    return storages["private"]


class ProviderQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Provider.Status.PUBLISHED)

    def for_card(self):
        """Annotate the three numbers Screen 1 puts on the card.

        Computed in one query rather than per row: at forty providers the
        difference is invisible, but the page-weight and first-paint budgets in
        Section 10 leave no room for an N+1 once the list grows.
        """
        from django.utils import timezone

        active = models.Q(
            programmes__is_active=True,
            programmes__trade__is_active=True,
        )
        available_places = models.Q(programmes__intakes__places_remaining__isnull=True) | models.Q(
            programmes__intakes__places_remaining__gt=0
        )
        upcoming = (
            models.Q(
                programmes__is_active=True,
                programmes__trade__is_active=True,
                programmes__intakes__is_open=True,
                programmes__intakes__start_date__gte=timezone.localdate(),
            )
            & available_places
        )
        from .centre_reviews import with_rating

        # Stars and the number of reviews, by subquery (centre_reviews.py).
        return with_rating(
            self.annotate(
                lowest_fee=models.Min("programmes__fee", filter=active),
                shortest_duration_weeks=models.Min("programmes__duration_weeks", filter=active),
                next_intake=models.Min("programmes__intakes__start_date", filter=upcoming),
            )
        )

    def with_related(self):
        """Everything the card and profile serializers touch."""
        from django.db.models import Prefetch
        from django.utils import timezone

        from catalog.models import Intake, Programme

        public_intakes = (
            Intake.objects.filter(
                is_open=True,
                start_date__gte=timezone.localdate(),
            )
            .filter(models.Q(places_remaining__isnull=True) | models.Q(places_remaining__gt=0))
            .order_by("start_date", "pk")
        )

        # The gallery and the card's picture: the workshop and the work. A
        # 'before' rides on the work photo it belongs to, and the entrance
        # photo is the profile's own (ProviderBySlugView), so neither turns up
        # as a card's picture or loose in a gallery.
        # Approved photos only: see ProviderPhoto.approved_at.
        gallery = (
            ProviderPhoto.objects.approved()
            .filter(kind__in=[ProviderPhoto.Kind.WORKSHOP, ProviderPhoto.Kind.WORK])
            .select_related("before")
        )

        return self.select_related("area", "area__region", "government_status").prefetch_related(
            Prefetch("photos", queryset=gallery),
            "verifications",
            Prefetch(
                "programmes",
                queryset=Programme.objects.filter(is_active=True, trade__is_active=True)
                .select_related("trade")
                .prefetch_related(
                    Prefetch("intakes", queryset=public_intakes),
                    # The trainer cards on a school's course (providers.school).
                    "taught_by__trainer",
                ),
            ),
        )


class TeachingLanguage(models.TextChoices):
    """The languages a workshop teaches in, by their ISO 639 codes.

    A trainee who left school early may follow Twi far better than English,
    and a workshop that teaches in Ewe or Hausa is worth finding for someone
    who speaks it. Ghana's widely spoken languages, not an exhaustive list.
    """

    ENGLISH = "en", "English"
    TWI = "tw", "Twi"
    FANTE = "fat", "Fante"
    GA = "gaa", "Ga"
    EWE = "ee", "Ewe"
    HAUSA = "ha", "Hausa"
    DAGBANI = "dag", "Dagbani"


class PremisesTenure(models.TextChoices):
    """How the workshop holds its premises.

    A rented or shared yard is not a problem in itself, but it changes what a
    site visit should check and how durable the listing's address is.
    """

    OWNED = "owned", "Owned"
    RENTED = "rented", "Rented"
    SHARED = "shared", "Shared or family premises"


class Business(TimeStampedModel):
    """The business a listing belongs to. One workshop or several.

    Until this existed a listing hung off one TrainerAccount, through a
    ProviderMembership constrained to exactly one person per workshop and one
    workshop per person. That made a phone number the only key to a listing:
    lose the SIM, change network, fall out with a partner, and the courses,
    the shop and the enquiries were all unreachable. Not even staff could move
    it — ProviderMembershipInline is read-only on purpose.

    So the things that belong to a business rather than to a yard move here,
    and people are attached to the business rather than to one workshop.

    Every listing that existed when this was added became a business of one,
    named the same. A workshop with no trainer on it — one a field officer
    drafted in the back office — became a business with nobody on it, which is
    what it already was.
    """

    class Kind(models.TextChoices):
        INDIVIDUAL = "individual", "An individual who trains on their own"
        INSTITUTION = "institution", "A school or training institute"

    class InstitutionKind(models.TextChoices):
        PRIVATE_VOCATIONAL = "private_vocational", "Private vocational school"
        PUBLIC_TECHNICAL = "public_technical", "Public technical institute"
        NGO_OR_FAITH = "ngo_or_faith", "NGO, church or community training centre"
        COMPANY = "company", "Company training centre"

    name = models.CharField(max_length=200)

    # Who signed up, and so what they were asked for. Every business that
    # existed before this was added is an individual's, which is what each of
    # them was: one person, one yard, one ID. An institution is asked for
    # registration documents as well as the ID of the person signing for it
    # (BusinessDocument, submission_blockers).
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.INDIVIDUAL)
    institution_kind = models.CharField(max_length=30, choices=InstitutionKind.choices, blank=True)
    year_founded = models.PositiveSmallIntegerField(null=True, blank=True)
    office_phone = PhoneNumberField(blank=True)
    office_email = models.EmailField(blank=True)

    # Switched off rather than deleted, so a listing that must come down takes
    # its shop and its courses with it in one action and can come back the
    # same way.
    is_active = models.BooleanField(default=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "businesses"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def is_institution(self):
        return self.kind == self.Kind.INSTITUTION


class BusinessDocument(TimeStampedModel):
    """A registration document an institution sends with its sign-up.

    Private, like the ID photo: written to private storage, never served
    publicly, opened in the back office through a permission-checked view.
    Only the outcome of the check is ever shown to the public ("Registered
    business", "CTVET registered"), never the document.

    Many per business, because a school can have several (its company
    registration and its CTVET certificate), and each is checked on its own.
    """

    class Kind(models.TextChoices):
        ORC_REGISTRATION = "orc_registration", "Business registration (ORC)"
        CTVET_REGISTRATION = "ctvet_registration", "CTVET registration"
        MINISTRY_LETTER = "ministry_letter", "Letter from the ministry or GES"
        TIN = "tin", "Tax identification number (TIN)"
        AUTHORITY_LETTER = "authority_letter", "Letter from the head allowing sign-up"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting to be checked"
        ACCEPTED = "accepted", "Checked and accepted"
        REJECTED = "rejected", "Not accepted"

    # Any one of these is enough to sign up as an institution. TIN and the
    # head's letter help a reviewer but do not show the institution exists.
    PROOF_KINDS = (Kind.ORC_REGISTRATION, Kind.CTVET_REGISTRATION, Kind.MINISTRY_LETTER)

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    number = models.CharField(max_length=100, blank=True)
    file = models.FileField(upload_to="business-documents/%Y/%m/", storage=private_storage)
    uploaded_by = models.ForeignKey(
        "TrainerAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="business_documents",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=300, blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["business", "kind", "-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} for {self.business}"


class Provider(TimeStampedModel):
    """A workshop or training centre."""

    objects = ProviderQuerySet.as_manager()

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        PENDING_APPROVAL = "pending_approval", "Pending approval"
        PUBLISHED = "published", "Published"
        SUSPENDED = "suspended", "Suspended"

    # Null only between this column being added and the backfill in the same
    # migration finishing. Nothing creates a Provider without one.
    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="providers",
        null=True,
        blank=True,
    )

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)

    owner_name = models.CharField(max_length=200, blank=True)
    owner_phone = PhoneNumberField(blank=True)
    contact_phone = PhoneNumberField(
        help_text="The number a trainee is handed over to on WhatsApp."
    )

    area = models.ForeignKey("geography.Area", on_delete=models.PROTECT, related_name="providers")
    address = models.CharField(max_length=300, blank=True)
    # A street address does not find a workshop in Accra and a GPS pin dropped
    # from a phone can be tens of metres out. The landmark is what the field
    # officer actually navigates by on the site visit, so it is asked for
    # separately rather than hoped for inside `address`.
    # The workshop's own mark, if it has one.
    #
    # Optional, and that is a product decision rather than laziness: the target
    # provider is a master craft person in the informal sector, and most have
    # no logo at all. Requiring one would keep real workshops off the site,
    # which Section 03 names as the failure that matters. The card falls back
    # to the provider's initials.
    logo = models.ImageField(upload_to="logos/%Y/%m/", blank=True)

    landmark = models.CharField(
        max_length=200,
        blank=True,
        help_text="The nearest well-known place. For example: behind Tema Community 1 market.",
    )
    # The public counterpart of `landmark`, written by the workshop for
    # trainees. Separate on purpose: trainers were told the landmark is how a
    # field officer finds them, not that it would be published, so it never
    # is. This one is asked for as public, and leads the listing's "find the
    # gate" card, above the map, because people here navigate by landmarks.
    directions = models.CharField(
        max_length=300,
        blank=True,
        help_text=(
            "Public. How a trainee finds the gate. For example: opposite the lorry "
            "station, blue gate with a painted comb."
        ),
    )

    # The master. In Ghanaian apprenticeship a trainee chooses the master or
    # madam as much as the shop, and the person who teaches is not always the
    # owner on the record above. All optional and all public: the listing
    # shows them as a portrait strip, beside a portrait photo (ProviderPhoto
    # of kind PORTRAIT).
    lead_trainer_name = models.CharField(
        max_length=120, blank=True, help_text="The master or madam who does the teaching."
    )
    in_trade_since = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="The year they started working in the trade."
    )
    apprentices_trained = models.PositiveIntegerField(
        null=True, blank=True, help_text="Roughly how many apprentices they have trained."
    )
    teaching_languages = ArrayField(
        models.CharField(max_length=4, choices=TeachingLanguage.choices),
        default=list,
        blank=True,
        help_text="The languages the teaching is done in.",
    )

    # Asked because they are the questions a workshop that does not exist
    # cannot answer consistently, and because they cost one tap each.
    year_established = models.PositiveSmallIntegerField(null=True, blank=True)
    premises_tenure = models.CharField(
        max_length=20,
        choices=PremisesTenure.choices,
        blank=True,
    )
    trainer_count = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="People who teach at this workshop, including the owner."
    )
    trainee_count = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Trainees enrolled when the listing was submitted."
    )

    # Section 09 puts a site visit at the centre of onboarding, so a
    # self-submitted listing has to carry consent for one. Timestamps rather
    # than booleans: when a trainee disputes a fee, the answer is what was
    # declared and when, which a boolean cannot answer.
    declared_accurate_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the trainer last attested that fees and dates are current.",
    )
    site_visit_consent_at = models.DateTimeField(null=True, blank=True)

    # geography=True so distance comes back in metres over the spheroid, which
    # is what "within 10 kilometres of a point" in Section 05 means.
    location = gis_models.PointField(geography=True, srid=4326)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    # Section 09: prompted every 90 days, marked unconfirmed after 30 days
    # without a reply, and the date last checked is shown on the listing.
    last_confirmed_at = models.DateTimeField(null=True, blank=True)

    # Teaching videos staff have blocked on this listing, deleted ones
    # included. At settings.VIDEO_BLOCKS_BEFORE_REVIEW its new videos wait for
    # staff instead of going straight on (providers/videos.py). Staff can set
    # it back to 0 to give the workshop another chance.
    videos_blocked = models.PositiveIntegerField(
        "videos blocked",
        default=0,
        help_text="Videos staff have blocked. At 2, new videos wait for review "
        "before they show. Set to 0 to let them publish straight away again.",
    )

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["area", "slug"], name="unique_provider_slug_per_area")
        ]
        indexes = [
            GinIndex(name="provider_name_trgm", fields=["name"], opclasses=["gin_trgm_ops"]),
            models.Index(fields=["status", "area"]),
        ]
        # Section 09 requires a second pair of eyes before a listing goes live.
        # Publishing is therefore its own permission, not implied by change:
        # a field officer can draft and edit, only an operations lead can
        # publish. See the setup_groups management command.
        permissions = [("publish_provider", "Can publish a provider listing")]

    def __str__(self):
        return self.name

    def clean(self):
        """The pin is in Ghana and near the listing's area. See geography/bounds.py."""
        super().clean()
        from geography.bounds import location_problem

        problem = location_problem(self.location, self.area if self.area_id else None)
        if problem:
            raise ValidationError({"location": problem})

    def save(self, *args, **kwargs):
        # Every listing belongs to a business, whichever path made it: the
        # trainer's wizard, a field officer in the back office, a management
        # command. One is created on first save when none was given, named
        # after the listing -- exactly what the backfill did for the listings
        # that already existed. The alternative is a listing that works until
        # the day people move onto the business, and is then unreachable.
        if self.business_id is None:
            self.business = Business.objects.create(name=self.name)
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "business"}

        # Same contract as ProviderPhoto: `_committed` is False only for a
        # freshly assigned upload, so an ordinary edit does not re-encode the
        # logo on every save.
        if self.logo and not self.logo._committed:
            content, is_png = prepare_logo(self.logo)
            if content is not None:
                self.logo.save(stripped_name(self.logo.name, png=is_png), content, save=False)
        super().save(*args, **kwargs)

    @property
    def is_listing_stale(self):
        """True once the 90-day confirmation has lapsed by a further 30 days."""
        from datetime import timedelta

        from django.utils import timezone

        if self.last_confirmed_at is None:
            return self.published_at is not None
        return timezone.now() - self.last_confirmed_at > timedelta(days=120)


class TrainerAccount(TimeStampedModel):
    """A passwordless, non-staff trainer identity verified by phone.

    Anyone can sign up as a trainer, so a sign-up is not trusted until someone
    with the confirm permission (the super admin by default) confirms it. An
    unconfirmed trainer can still draft and submit a listing, so nobody waits
    on staff to start typing, but that listing cannot be published until the
    account is confirmed.
    """

    class Approval(models.TextChoices):
        PENDING = "pending", "Waiting for confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        LEAD_TRAINER = "lead_trainer", "Lead trainer"
        # The person signing up for an institution.
        HEAD = "head", "Head or director"
        ADMINISTRATOR = "administrator", "Administrator"

    INSTITUTION_ROLES = (Role.HEAD, Role.ADMINISTRATOR, Role.LEAD_TRAINER)
    INDIVIDUAL_ROLES = (Role.OWNER, Role.MANAGER, Role.LEAD_TRAINER)

    class IdentityDocument(models.TextChoices):
        GHANA_CARD = "ghana_card", "Ghana Card"
        PASSPORT = "passport", "Passport"
        VOTER_ID = "voter_id", "Voter ID"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trainer_account",
    )
    phone = PhoneNumberField(unique=True)
    # Empty until the number is proven with a code. An account made with a
    # password (while SMS codes cannot be relied on) starts without it.
    phone_verified_at = models.DateTimeField(null=True, blank=True)

    # A second way into the same account, not a second account.
    #
    # The phone stays the identity: it is what a workshop replies to on
    # WhatsApp, so an account without one has nowhere for an enquiry to go.
    # Email is an added, separately verified route for signing in — useful for
    # someone whose SMS is unreliable, which on a prepaid Ghanaian network is
    # common.
    #
    # Unique, so one address cannot open two accounts, and null rather than
    # blank so the uniqueness constraint ignores every account that has not
    # added one. A blank string would collide on the second account.
    email = models.EmailField(unique=True, null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    # A verified phone proves someone holds a SIM, not that they are who they
    # say or that they speak for the workshop. These are what the confirming
    # admin is actually deciding on.
    full_name = models.CharField(max_length=200, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, blank=True)

    # The document itself is NOT here. It is a ProviderEvidence row of kind
    # ID_DOCUMENT, which already writes to private storage that the web server
    # is never pointed at — Section 10 requires identity documents are never
    # publicly served. Only the type and number live on the account, so the
    # queue is reviewable without opening a file.
    id_document_type = models.CharField(max_length=20, choices=IdentityDocument.choices, blank=True)
    id_document_number = models.CharField(max_length=60, blank=True)

    # Section 10: the platform holds personal data and needs a lawful basis
    # recorded, not assumed.
    data_consent_at = models.DateTimeField(null=True, blank=True)
    # "I am allowed to act for this institution": asked only of someone
    # signing up a school, and stored as the moment it was said.
    authority_declared_at = models.DateTimeField(null=True, blank=True)

    # The trainer card: shown on the public page of a course this person is
    # named on at a school, unless the school hides it. Both optional. Public
    # storage, unlike the ID photo above, because it is meant to be seen.
    photo = models.ImageField(upload_to="trainers/%Y/%m/", blank=True)
    bio = models.CharField(max_length=300, blank=True)

    approval_status = models.CharField(
        max_length=20,
        choices=Approval.choices,
        default=Approval.PENDING,
        db_index=True,
    )
    approval_decided_at = models.DateTimeField(null=True, blank=True)
    approval_decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    approval_note = models.CharField(
        max_length=300,
        blank=True,
        help_text="Shown to the trainer when a sign-up is declined.",
    )

    class Meta:
        ordering = ["phone"]
        permissions = [
            ("confirm_trainer", "Can confirm or decline trainer sign-ups"),
        ]

    @property
    def is_confirmed(self):
        return self.approval_status == self.Approval.CONFIRMED

    def __str__(self):
        return str(self.phone)


class TrainerIdPhoto(TimeStampedModel):
    """The photo of a trainer's ID, and what could be read from it. Never publicly served.

    On the person's account rather than on the workshop: it is their ID, and it
    is taken on the first step of sign-up, before any workshop exists. Earlier
    sign-ups have theirs as a ProviderEvidence row of kind ID_DOCUMENT instead;
    providers/identity.py looks in both.

    Private storage for the same reason as ProviderEvidence: Section 10
    requires identity documents are never publicly served. Staff open it
    through a permission-checked view on the trainer's back-office page.

    What was read is kept beside the photo so the back office can show it next
    to what the person typed. The reading is a help for the person filling the
    form, never a check: a fake card reads as well as a real one.
    """

    class Reading(models.TextChoices):
        READ = "read", "Read"
        UNREADABLE = "unreadable", "Could not be read"
        UNAVAILABLE = "unavailable", "Card reader not available"

    account = models.ForeignKey(TrainerAccount, on_delete=models.CASCADE, related_name="id_photos")
    document_type = models.CharField(
        max_length=20, choices=TrainerAccount.IdentityDocument.choices, blank=True
    )
    file = models.FileField(upload_to="identity/%Y/%m/", storage=private_storage)
    exif_stripped = models.BooleanField(default=False)
    reading = models.CharField(max_length=20, choices=Reading.choices, default=Reading.UNAVAILABLE)
    read_number = models.CharField(max_length=60, blank=True)
    read_name = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "trainer ID photo"

    def __str__(self):
        return f"ID photo for {self.account}"

    def save(self, *args, **kwargs):
        # A phone photo carries the GPS of wherever it was taken, which for an
        # ID photographed at home is the person's home.
        if self.file and not self.file._committed and not self.exif_stripped:
            cleaned = strip_exif(self.file)
            if cleaned is not None:
                self.file.save(stripped_name(self.file.name), cleaned, save=False)
                self.exif_stripped = True
        super().save(*args, **kwargs)


class IdNumberClash(TimeStampedModel):
    """A save refused because its ID number is already on another account.

    One card, one account: the second account is refused, and this row tells
    staff it happened. It may be the same person who lost the phone they signed
    up with, or someone using another person's card. Both accounts' back-office
    pages show it.
    """

    account = models.ForeignKey(
        TrainerAccount,
        on_delete=models.CASCADE,
        related_name="id_clashes",
        help_text="The account that tried to use the number.",
    )
    other_account = models.ForeignKey(
        TrainerAccount,
        on_delete=models.CASCADE,
        related_name="id_clashes_against",
        help_text="The account the number is already on.",
    )
    document_type = models.CharField(max_length=20, choices=TrainerAccount.IdentityDocument.choices)
    number = models.CharField(max_length=60)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "ID number tried twice"
        verbose_name_plural = "ID numbers tried twice"

    def __str__(self):
        return f"{self.number} tried by {self.account}, already on {self.other_account}"


class ProviderMembership(TimeStampedModel):
    """Who may act for a workshop, and in what capacity.

    One owner, and any number of managers beside them.

    It used to be one person per workshop and one workshop per person, both
    unconditionally. That made a phone number the only key to a listing: lose
    the SIM, change network or fall out with a partner, and nobody could reach
    the courses, the shop or the enquiries -- not the owner, not a colleague,
    not staff, since the back-office inline is read-only. The fix is a second
    person, so the two constraints are now scoped to owners instead of
    dropped: exactly one owner per workshop, and nobody owns two.

    That keeps every query that reads an owner working unchanged, which is
    all of them, while letting a manager exist at all.
    """

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        # Everything an owner does day to day. Not the payout number, not
        # inviting or removing people, not taking the listing down: the line
        # is money and people. See the roles table in the design.
        MANAGER = "manager", "Manager"
        # A school's teaching staff. They see the courses they are named on
        # and the people who asked about those courses -- nothing else of the
        # school's: not its other courses, its papers, its team or its money.
        # Offered only on an institution's listing. The school vouches for
        # them, so there is no ID check of their own.
        TRAINER = "trainer", "Trainer"

    # The seats that run the listing as a whole: its chats, its notices, its
    # other courses. A school's trainer is not one of them.
    RUNS_LISTING = (Role.OWNER, Role.MANAGER)

    trainer = models.ForeignKey(
        TrainerAccount,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    provider = models.ForeignKey(
        Provider,
        on_delete=models.CASCADE,
        related_name="trainer_memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.OWNER)
    # Whether this person's trainer card shows on the public pages of the
    # courses they teach. The person writes the card; the school decides
    # whether it is shown under the school's name.
    show_on_courses = models.BooleanField(default=True)

    class Meta:
        constraints = [
            # Scoped to owners, not to everybody. A manager may be a second
            # person on a workshop, and may be a manager somewhere else as
            # well as owning their own.
            models.UniqueConstraint(
                fields=["trainer"],
                condition=models.Q(role="owner"),
                name="one_owned_provider_per_trainer",
            ),
            models.UniqueConstraint(
                fields=["provider"],
                condition=models.Q(role="owner"),
                name="one_owner_per_provider",
            ),
            # A person holds one role at a workshop, not two.
            models.UniqueConstraint(
                fields=["trainer", "provider"],
                name="one_membership_per_trainer_and_provider",
            ),
        ]

    def __str__(self):
        return f"{self.trainer} is {self.get_role_display().lower()} of {self.provider}"


# How long an invite stands before it lapses. Long enough that somebody who
# checks their phone once a week still catches it, short enough that a number
# typed wrongly today is not a live key to a workshop next year.
INVITE_VALID_DAYS = 14


class ProviderInvite(TimeStampedModel):
    """An offer of a place on a workshop, addressed to a phone number.

    It carries no code of its own. The number is the identity here as it is
    everywhere else, so an invite simply waits until that number signs in the
    ordinary way: the existing sign-in already proves the number, and a second
    code to prove the same thing would only be one more thing to lose.

    It must still be claimed deliberately. A mistyped number must not quietly
    hand a stranger somebody's workshop, so the invite is shown and accepted,
    lapses on its own, and can be withdrawn before it does. That property is
    what lets the same row carry ownership as well as help.

    Two kinds, and the second matters more than it looks.

    A MANAGER offer comes from the workshop's own owner. It is the ordinary
    case, so it stays the default.

    An OWNER offer exists because a listing a field officer drafted has nobody
    on it at all: it is live on the site and no one can correct a fee, answer
    through the portal, or take it down. Staff could only fix that with
    database access, because the back-office inline is read-only on purpose --
    so that staff cannot hand one person's workshop to another. This keeps that
    property rather than spending it. Staff do not create the ownership; they
    offer it to a number, and the person it belongs to claims it by signing in,
    the same way everybody else does. If the digits were wrong, nothing has
    happened and the offer lapses.

    Who made the offer is one of two fields rather than one nullable one. An
    owner inviting a colleague and an officer handing over a whole workshop are
    different acts with different accountability, and a single column meaning
    either would have to be read alongside the history to tell them apart.
    """

    provider = models.ForeignKey(
        Provider,
        on_delete=models.CASCADE,
        related_name="invites",
    )
    phone = PhoneNumberField(db_index=True)
    role = models.CharField(
        max_length=20,
        choices=[
            (ProviderMembership.Role.MANAGER, ProviderMembership.Role.MANAGER.label),
            (ProviderMembership.Role.TRAINER, ProviderMembership.Role.TRAINER.label),
            (ProviderMembership.Role.OWNER, ProviderMembership.Role.OWNER.label),
        ],
        default=ProviderMembership.Role.MANAGER,
    )
    # Set when the workshop's own owner invited a colleague.
    invited_by = models.ForeignKey(
        TrainerAccount,
        on_delete=models.PROTECT,
        related_name="invites_sent",
        null=True,
        blank=True,
    )
    # Set instead when a staff member offered a stranded listing to its owner.
    # PROTECT, as on Suspension.raised_by: handing over a workshop is a
    # decision that may have to be produced later, so the name must not vanish
    # with the account.
    offered_by_staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="listing_offers_made",
        null=True,
        blank=True,
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One live offer per number per workshop. Inviting the same person
            # twice is a double-click, not a second invitation, and two live
            # rows would leave the second one dangling after the first is
            # taken. Spent and withdrawn ones are left out so the same number
            # can be invited again later.
            models.UniqueConstraint(
                fields=["provider", "phone"],
                condition=models.Q(accepted_at__isnull=True, revoked_at__isnull=True),
                name="one_live_invite_per_phone_and_provider",
            ),
            # Every offer has somebody behind it. An invitation that arrived
            # from nobody is one a person cannot weigh up, and this is an offer
            # of a whole workshop -- "who is asking" is the first thing to
            # answer. Exactly one of the two, never both: an officer acting as
            # an owner would be the read-only inline all over again.
            models.CheckConstraint(
                condition=(
                    models.Q(invited_by__isnull=False, offered_by_staff__isnull=True)
                    | models.Q(invited_by__isnull=True, offered_by_staff__isnull=False)
                ),
                name="invite_has_exactly_one_sender",
            ),
        ]

    def __str__(self):
        return f"{self.phone} invited to {self.provider}"

    @property
    def is_live(self):
        """Still open: not taken, not withdrawn, not lapsed."""
        return (
            self.accepted_at is None
            and self.revoked_at is None
            and self.expires_at > timezone.now()
        )

    @property
    def is_from_staff(self):
        """Offered by the back office rather than by the workshop's owner."""
        return self.offered_by_staff_id is not None

    def save(self, *args, **kwargs):
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(days=INVITE_VALID_DAYS)
        super().save(*args, **kwargs)


class ProviderPhotoQuerySet(models.QuerySet):
    def approved(self):
        """Photos staff have looked at and allowed on public pages."""
        return self.filter(approved_at__isnull=False)


class ProviderPhoto(TimeStampedModel):
    """A public photograph, served from the public bucket.

    Shown on public pages only once staff have approved it (approved_at). A
    listing once carried a job-scam flyer as its photo, and it reached the
    home page. Photos staff upload themselves are approved as they upload.
    """

    objects = ProviderPhotoQuerySet.as_manager()

    class Kind(models.TextChoices):
        """What the photograph shows.

        Two questions a trainee asks are different: "is this a real place I can
        get to" and "is the work any good". A picture of a tidy yard answers
        the first and says nothing about the second, and a close-up of a welded
        gate answers the second and says nothing about the first. Storing which
        is which lets the profile show both rather than a single undifferentiated
        gallery, and lets the submission check ask for one of each.
        """

        WORKSHOP = "workshop", "The workshop"
        WORK = "work", "Work they have done"
        # The same piece before the work, paired with a WORK photo through
        # shows_before_of. A braid next to the hair it started as, a gate next
        # to the rust it replaced: the pair shows skill in a way two unrelated
        # photographs cannot. Shown only as half of that pair, never alone.
        BEFORE = "before", "The same work, before"
        # The gate or door a trainee walks through, for the "find the gate"
        # card. One per workshop; a new one replaces the old.
        ENTRANCE = "entrance", "The way in"
        # The master or madam who teaches, for the listing's portrait strip.
        # One per workshop; a new one replaces the old.
        PORTRAIT = "portrait", "The lead trainer"

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="photos")
    kind = models.CharField(
        max_length=20,
        choices=Kind.choices,
        default=Kind.WORKSHOP,
        db_index=True,
    )
    shows_before_of = models.OneToOneField(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="before",
        help_text="For a 'before' photo: the photo of the finished work it goes with.",
    )
    image = models.ImageField(upload_to="providers/%Y/%m/")
    caption = models.CharField(max_length=200, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    # Phone photographs carry GPS coordinates. Section 10 commits to minimal
    # collection, and an un-stripped photo can expose an owner's home address.
    exif_stripped = models.BooleanField(default=False)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    approved_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="When staff allowed this photo on public pages. Empty: not shown yet.",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["display_order", "created_at"]

    def __str__(self):
        return f"Photo of {self.provider.name}"

    @property
    def is_approved(self):
        return self.approved_at is not None

    def approve(self, user=None):
        from django.utils import timezone

        self.approved_at = timezone.now()
        self.approved_by = user

    def clean(self):
        """A 'before' belongs to one photo of this workshop's finished work; nothing else pairs."""
        super().clean()
        if self.kind != self.Kind.BEFORE:
            if self.shows_before_of_id is not None:
                raise ValidationError({"shows_before_of": "Only a 'before' photo is paired."})
            return
        paired = self.shows_before_of
        if paired is None:
            raise ValidationError(
                {"shows_before_of": "Choose the finished work this comes before."}
            )
        if paired.kind != self.Kind.WORK or paired.provider_id != self.provider_id:
            raise ValidationError(
                {"shows_before_of": "Pair it with a photo of this workshop's finished work."}
            )

    def save(self, *args, **kwargs):
        # `_committed` is False only for a freshly assigned upload, so editing a
        # caption does not re-encode the photograph on every save.
        if self.image and not self.image._committed and not self.exif_stripped:
            cleaned = strip_exif(self.image)
            if cleaned is not None:
                self.image.save(stripped_name(self.image.name), cleaned, save=False)
                self.exif_stripped = True
        super().save(*args, **kwargs)


class ProviderVideoQuerySet(models.QuerySet):
    def approved(self):
        return self.filter(status=ProviderVideo.Status.APPROVED)

    def shown(self):
        """What learners may see: approved lessons, of any of the centre's
        online courses. A listing of one course narrows it (in_offer)."""
        return self.approved()

    def in_offer(self, offer):
        """One online course's lessons (courses.CourseOffer)."""
        from courses.models import offer_rows

        return self.filter(offer_rows(offer))

    def in_first_course(self):
        """The lessons of each centre's first online course: the course its
        own profile page shows."""
        from courses.models import CourseOffer

        first = (
            CourseOffer.objects.filter(provider_id=models.OuterRef("provider_id"))
            .order_by("created_at", "pk")
            .values("pk")[:1]
        )
        return self.filter(
            models.Q(course__isnull=True) | models.Q(course_id=models.Subquery(first))
        )

    def unwatched(self):
        """On a listing, but no member of staff has watched it yet."""
        return self.approved().filter(reviewed_at__isnull=True, youtube_id="")

    def _open_reports(self):
        return models.Exists(
            VideoReport.objects.filter(video=models.OuterRef("pk"), resolved_at__isnull=True)
        )

    def reported(self):
        """With a viewer's report staff have not dealt with yet."""
        return self.filter(self._open_reports())

    def needing_staff(self):
        """Waiting for review, live and not yet watched, or reported."""
        return self.filter(
            models.Q(status=ProviderVideo.Status.PENDING)
            | models.Q(
                status=ProviderVideo.Status.APPROVED, reviewed_at__isnull=True, youtube_id=""
            )
            | self._open_reports()
        )

    def in_course_order(self):
        return self.order_by(*LESSON_ORDER)


# The order a course plays its lessons: the trainer's, then the order they
# were sent for any the trainer has not placed.
LESSON_ORDER = ("position", "created_at", "pk")


def _video_path(folder, filename):
    # A random name per file rather than the trainer's own: "IMG_2024..." says
    # nothing useful, and a public address that can be guessed from another is
    # a way to find a video before it is approved.
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"videos/{folder}/{timezone.now():%Y/%m}/{secrets.token_urlsafe(12)}.{extension}"


# Module-level functions rather than lambdas, so migrations can import them.
def video_upload_to_review(instance, filename):
    return _video_path("review", filename)


def video_upload_to_public(instance, filename):
    return _video_path("public", filename)


class ProviderVideo(TimeStampedModel):
    """A video of the workshop teaching, uploaded here and served from here.

    A photograph of a finished braid says the work is good; a minute of the
    trainer doing it says whether they can teach, which is what a trainee is
    paying for. A course can be many of these: thirteen hours of teaching goes
    up as lessons, one upload each, and each lesson is reviewed on its own.

    The trainer uploads the file from their phone in small pieces (see
    providers/video_uploads.py) and ffmpeg makes it small enough for 3G (see
    providers/video_encoding.py). Then it goes straight on the listing, and
    staff watch it afterwards and block it if it breaks the guidelines; with
    settings.VIDEO_PUBLISH_WITHOUT_REVIEW off, or for a workshop with videos
    blocked before, it waits for review instead. See providers/videos.py.

    Two sets of file fields, bound to two storages, for the reason
    ProviderEvidence and ProviderPhoto are two models: a video that is not
    shown must not be reachable at a public address. The `review_*` files live
    in private storage and are shown to staff through a permission-checked
    view. Publishing copies them to the `public_*` fields and deletes the
    private copies; blocking a video does the reverse. At no point does one
    field hold a file in the wrong bucket.

    Shown and `reviewed_at` empty means live but not yet watched by staff.

    Older rows carry a `youtube_id` instead, from when videos were YouTube
    links. Nothing new is added that way, but those already approved keep
    playing until the workshop replaces them.
    """

    class Status(models.TextChoices):
        UPLOADING = "uploading", "Uploading"
        QUEUED = "queued", "Waiting to be prepared"
        PROCESSING = "processing", "Being prepared"
        FAILED = "failed", "Could not be prepared"
        PENDING = "pending", "Waiting for review"
        APPROVED = "approved", "Shown on the listing"
        REJECTED = "rejected", "Blocked"

    class HlsState(models.TextChoices):
        NONE = "", "Not made"
        PROCESSING = "processing", "Being made"
        READY = "ready", "Ready"
        FAILED = "failed", "Could not be made"

    # The states a reviewer can decide on. Anything earlier has nothing to
    # watch yet; approving it would publish an empty player.
    REVIEWABLE = (Status.PENDING, Status.APPROVED, Status.REJECTED)

    # The online course it is a lesson of. Empty: the centre's first.
    course = models.ForeignKey(
        "courses.CourseOffer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="videos",
    )
    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="videos")
    title = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )

    # Legacy: the YouTube id of a video added before uploads existed.
    youtube_id = models.CharField("YouTube video id", max_length=11, blank=True)

    # The upload as it arrives. Its bytes are in settings.VIDEO_WORK_DIR, never
    # in media storage: the worker needs a local file to read, and the
    # original is deleted once it has been encoded.
    upload_name = models.CharField(max_length=255, blank=True)
    upload_size = models.BigIntegerField(null=True, blank=True)
    upload_received = models.BigIntegerField(default=0)

    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    # Worded for the trainer: it is shown to them as is.
    failure_reason = models.CharField(max_length=300, blank=True)

    review_360 = models.FileField(
        upload_to=video_upload_to_review, storage=private_storage, blank=True
    )
    review_720 = models.FileField(
        upload_to=video_upload_to_review, storage=private_storage, blank=True
    )
    review_poster = models.FileField(
        upload_to=video_upload_to_review, storage=private_storage, blank=True
    )
    public_360 = models.FileField(upload_to=video_upload_to_public, blank=True)
    public_720 = models.FileField(upload_to=video_upload_to_public, blank=True)
    public_poster = models.FileField(upload_to=video_upload_to_public, blank=True)

    # Bytes of each encoded file, wherever it currently lives. Shown to a
    # trainee before they spend data on it, and the measure pricing will use.
    size_360 = models.BigIntegerField(null=True, blank=True)
    size_720 = models.BigIntegerField(null=True, blank=True)

    # The lesson as a course shows it: where it comes, the section heading it
    # sits under (lessons sharing one are grouped), and what it covers.
    position = models.PositiveIntegerField(default=0, db_index=True)
    section = models.CharField(max_length=80, blank=True)
    description = models.TextField(max_length=2000, blank=True)

    # Streaming copies (HLS), made from the public files once approved, so a
    # player can change sharpness as the signal comes and goes. `hls_dir` is
    # the folder in public storage holding master.m3u8 and its pieces.
    hls_state = models.CharField(max_length=12, choices=HlsState.choices, blank=True, default="")
    hls_dir = models.CharField(max_length=200, blank=True)

    # When the trainer ticked that it is their own video, everyone in it
    # agreed to be filmed, and no child is in it without a guardian.
    guidelines_agreed_at = models.DateTimeField(null=True, blank=True)

    # Shown to the trainer when a video is blocked, so it says what to fix.
    review_note = models.CharField(max_length=300, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    objects = ProviderVideoQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "youtube_id"],
                condition=~models.Q(youtube_id=""),
                name="one_link_per_video_per_provider",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.provider.name})"

    @property
    def is_youtube(self):
        return bool(self.youtube_id)

    @property
    def stored_bytes(self):
        return (self.size_360 or 0) + (self.size_720 or 0)

    @property
    def watch_url(self):
        return f"https://www.youtube.com/watch?v={self.youtube_id}"

    @property
    def embed_url(self):
        # The no-cookie domain: YouTube sets nothing in the visitor's browser
        # until they actually press play.
        return f"https://www.youtube-nocookie.com/embed/{self.youtube_id}"

    @property
    def thumbnail_url(self):
        return f"https://i.ytimg.com/vi/{self.youtube_id}/hqdefault.jpg"

    def save(self, *args, **kwargs):
        # A lesson saved without a course is one of the centre's first course
        # (courses.models.CourseLinked), as every lesson was before.
        if self.course_id is None and self.provider_id:
            from courses.models import primary_offer_id

            self.course_id = primary_offer_id(self.provider_id)
        super().save(*args, **kwargs)


class VideoReport(TimeStampedModel):
    """Someone watching a lesson says it breaks the guidelines.

    Videos go live before staff have watched them, so the people watching
    are the other pair of eyes. A report puts the video in front of staff
    (ProviderVideoQuerySet.needing_staff) until they keep or block it, which
    resolves every open report on it. One per person per video: reporting
    again updates the reason rather than adding weight.
    """

    class Reason(models.TextChoices):
        NOT_THEIRS = "not_theirs", "It is not their own video"
        NO_CONSENT = "no_consent", "Someone in it did not agree to be filmed"
        CHILD = "child", "A child appears without a guardian"
        UNSAFE = "unsafe", "Unsafe use of chemicals, heat or tools"
        OFFENSIVE = "offensive", "Sexual, violent or abusive"
        ADVERTISING = "advertising", "It only advertises, it does not teach"
        OTHER = "other", "Something else"

    video = models.ForeignKey(ProviderVideo, on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="video_reports"
    )
    reason = models.CharField(max_length=20, choices=Reason.choices)
    note = models.CharField(max_length=500, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["video", "reporter"], name="one_report_per_person"),
        ]

    def __str__(self):
        return f"{self.get_reason_display()}: {self.video.title}"


class ProviderEvidence(TimeStampedModel):
    """Verification evidence and owner identification. Never publicly served.

    This is a separate model from ProviderPhoto rather than one media table with
    a visibility flag, because Django binds storage at the field, not the
    instance: a single FileField cannot route to two buckets per row. Splitting
    the models makes the separation structural — a mis-set boolean cannot leak
    an identity document, because private files physically cannot be written to
    the public bucket.
    """

    class Kind(models.TextChoices):
        VERIFICATION_EVIDENCE = "verification_evidence", "Verification evidence"
        ID_DOCUMENT = "id_document", "Owner identification"

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="evidence")
    verification = models.ForeignKey(
        "providers.Verification",
        on_delete=models.CASCADE,
        related_name="evidence",
        null=True,
        blank=True,
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    file = models.FileField(upload_to="evidence/%Y/%m/", storage=private_storage)
    note = models.CharField(max_length=200, blank=True)
    exif_stripped = models.BooleanField(default=False)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "provider evidence"

    def __str__(self):
        return f"{self.get_kind_display()} for {self.provider.name}"

    def save(self, *args, **kwargs):
        # Evidence is often a photograph of a certificate taken on a phone, so
        # it carries GPS too. Scanned PDFs pass through untouched: strip_exif
        # returns None for anything Pillow cannot read, and exif_stripped stays
        # False rather than claiming a strip that never happened.
        if self.file and not self.file._committed and not self.exif_stripped:
            cleaned = strip_exif(self.file)
            if cleaned is not None:
                self.file.save(stripped_name(self.file.name), cleaned, save=False)
                self.exif_stripped = True
        super().save(*args, **kwargs)


class Verification(TimeStampedModel):
    """One completed Fliiptech site visit. History is retained, never overwritten."""

    class Outcome(models.TextChoices):
        PASSED = "passed", "Passed"
        PASSED_WITH_NOTES = "passed_with_notes", "Passed with notes"
        FAILED = "failed", "Failed"

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="verifications")
    visited_on = models.DateField()
    officer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="verifications"
    )

    # Stated in plain words on the profile screen, because Screen 3 says outright
    # what was checked and that it is not a government accreditation.
    checks_performed = models.TextField(
        help_text="What was actually checked, in plain words. Shown to trainees verbatim."
    )
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    notes = models.TextField(blank=True)

    # Section 09 flags a verification older than 12 months for a repeat visit.
    expires_on = models.DateField(null=True, blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-visited_on"]
        get_latest_by = "visited_on"

    def __str__(self):
        return f"{self.provider.name} verified {self.visited_on:%d %b %Y}"


class GovernmentStatus(TimeStampedModel):
    """CTVET registration as documented. Kept apart from Verification by design.

    Every status field can say no. A field that can say no is what makes the
    field mean anything when it says yes.
    """

    class Status(models.TextChoices):
        REGISTERED = "registered", "Registered"
        NOT_REGISTERED = "not_registered", "Not registered"
        NOT_CLAIMED = "not_claimed", "Not claimed"
        CLAIMED_NOT_VERIFIED = "claimed_not_verified", "Claimed, not independently verified"

    provider = models.OneToOneField(
        Provider, on_delete=models.CASCADE, related_name="government_status"
    )
    registration_status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.NOT_CLAIMED
    )
    registration_number = models.CharField(max_length=100, blank=True)
    accreditation_status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.NOT_CLAIMED
    )
    documented_on = models.DateField(null=True, blank=True)
    source_note = models.CharField(
        max_length=300,
        blank=True,
        help_text="Where this came from. Displayed exactly as documented, never inferred.",
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "government statuses"

    def __str__(self):
        return f"{self.provider.name}: {self.get_registration_status_display()}"


# Module-level alias so drf-spectacular can import it for ENUM_NAME_OVERRIDES.
# registration_status and accreditation_status draw on the same choice set, and
# without a name for it the generated schema invents two.
GOVERNMENT_RECORD_STATUS_CHOICES = GovernmentStatus.Status.choices


class ListingConfirmation(TimeStampedModel):
    """One prompt-and-response in the Section 09 freshness cycle.

    A log rather than a timestamp, so "confirmed last week" can be told apart
    from "never prompted".

    A row moves through three states. The nightly queue_freshness_prompts
    command creates it with no prompted_at: waiting for staff to send. Sending
    it from the back office stamps prompted_at and prompted_by. The owner's
    answer fills responded_at. See providers/freshness.py.
    """

    class Channel(models.TextChoices):
        WHATSAPP = "whatsapp", "WhatsApp"
        SMS = "sms", "SMS"
        PHONE = "phone", "Phone call"
        VISIT = "visit", "Site visit"

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="confirmations")
    prompted_at = models.DateTimeField(null=True, blank=True)
    prompted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    responded_at = models.DateTimeField(null=True, blank=True)
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.WHATSAPP)
    fees_confirmed = models.BooleanField(default=False)
    intakes_confirmed = models.BooleanField(default=False)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-prompted_at"]

    def __str__(self):
        return f"Confirmation for {self.provider.name}"


class ProfileViewDay(models.Model):
    """How many people opened a provider's public profile on one day.

    One of the four numbers Section 04 puts on the workshop dashboard. Stored
    as a daily count rather than one row per view: the dashboard only ever
    asks "how many in the last 30 days", and a row per view would keep a
    record of individual visits that nothing needs. No IP address, cookie or
    account is stored — see providers/profile_views.py for how a visitor is
    counted once a day without keeping who they were.
    """

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="view_days")
    day = models.DateField()
    views = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "day"], name="one_view_count_per_day")
        ]
        indexes = [models.Index(fields=["day"])]

    def __str__(self):
        return f"{self.provider.name} on {self.day}: {self.views}"


class OwnerNotice(TimeStampedModel):
    """A WhatsApp message the system asks staff to send to a workshop owner.

    Section 09 sends the owner a link to review their own listing when it
    goes live, and Section 09 again has the workshop told when a trainee
    enquires. A business-initiated WhatsApp message needs Cloud API
    credentials nobody has yet, so the system queues the notice and an
    officer sends it from the back office with a wa.me link, the same way
    as the 90-day prompts. See providers/owner_messages.py.

    The row is the record that the owner was told, by whom and when.
    """

    class Kind(models.TextChoices):
        LISTING_LIVE = "listing_live", "Listing is live"
        NEW_ENQUIRY = "new_enquiry", "New enquiry"

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="owner_notices")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    # The enquiry a NEW_ENQUIRY notice is about. One notice per enquiry, so
    # a retried request cannot have the workshop told twice.
    enquiry = models.ForeignKey(
        "enquiries.Enquiry",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="owner_alerts",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["enquiry"],
                condition=models.Q(enquiry__isnull=False),
                name="one_owner_alert_per_enquiry",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.provider.name}"


class Suspension(TimeStampedModel):
    """A listing suspended by staff, with the reason logged.

    Section 09 requires the reason. Suspension follows a complaint about a real
    business, so this is the record to produce if the decision is challenged.
    """

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="suspensions")
    reason = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    raised_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="suspensions_raised"
    )
    started_at = models.DateTimeField()
    lifted_at = models.DateTimeField(null=True, blank=True)
    lifted_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        state = "active" if self.lifted_at is None else "lifted"
        return f"{self.provider.name} suspension ({state})"


def complaint_reference():
    """Quotable over the phone, like an enquiry reference, and told apart by its prefix."""
    alphabet = "23456789BCDFGHJKLMNPQRSTVWXYZ"
    return "RP-" + "".join(secrets.choice(alphabet) for _ in range(6))


class Complaint(TimeStampedModel):
    """Somebody telling us a listing is wrong, or worse.

    Section 09 suspends a listing on a complaint, with the reason logged. This
    is the complaint itself, kept in the words it arrived in, so a suspension
    can be traced back to what a person actually said and a workshop
    challenging one can be shown it. A suspension raised from a complaint
    points back here.

    It arrives from the "Report a problem" link on every listing. The
    reporter's name and number are optional, and never shown to the workshop.
    Staff decide what follows: a public form that suspended a listing by
    itself would let anyone take a competitor off the site.
    """

    class Category(models.TextChoices):
        WRONG_DETAILS = "wrong_details", "The fees, dates or details are wrong"
        NOT_THERE = "not_there", "The workshop is closed or not at this place"
        MONEY = "money", "They asked for money that was not agreed"
        UNSAFE = "unsafe", "Unsafe, abusive or exploiting trainees"
        OTHER = "other", "Something else"

    # A trainee's safety, or their money, before a wrong intake date.
    URGENT = {Category.MONEY, Category.UNSAFE}

    class Status(models.TextChoices):
        NEW = "new", "New"
        RESOLVED = "resolved", "Resolved with the workshop"
        NO_ACTION = "no_action", "Looked into, no action needed"
        SUSPENDED = "suspended", "Listing suspended"

    reference = models.CharField(
        max_length=12, unique=True, default=complaint_reference, editable=False
    )
    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="complaints")
    category = models.CharField(max_length=20, choices=Category.choices)
    detail = models.TextField()
    reporter_name = models.CharField(max_length=120, blank=True)
    reporter_phone = PhoneNumberField(blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    resolution_note = models.CharField(max_length=300, blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    suspension = models.ForeignKey(
        Suspension,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="complaints",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]

    def __str__(self):
        return f"{self.reference} about {self.provider.name}"

    @property
    def is_urgent(self):
        return self.category in self.URGENT


class CentreReview(TimeStampedModel):
    """A trainee's stars and words about a training centre, and its reply.

    Only somebody who contacted the centre through Fliiptech (an enquiry from
    their own, signed-in phone number) can leave one, from a week after the
    enquiry, one per person per centre (providers/centre_reviews.py). That is
    what keeps a centre from reviewing itself from ten phones.
    """

    class Praise(models.TextChoices):
        """The chips under the stars: what was good, in a tap."""

        TEACHER = "teacher", "Good teacher"
        HANDS_ON = "hands_on", "Hands-on practice"
        GOT_WORK = "got_work", "Got work after"
        FAIR_PRICE = "fair_price", "Fair price"
        SAFE = "safe", "Safe workshop"
        TOOLS = "tools", "Good tools"

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE, related_name="centre_reviews")
    # The person who wrote it. Removing their account removes their review.
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="centre_reviews"
    )
    # The enquiry that let them review: "Contacted through Fliiptech".
    enquiry = models.ForeignKey(
        "enquiries.Enquiry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="centre_reviews",
    )
    # Shown as "Kwame A.": never the phone number.
    name = models.CharField(max_length=60)
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    praise = models.JSONField(default=list, blank=True)
    body = models.TextField(max_length=1000, blank=True)
    # One public reply from the centre.
    reply = models.TextField(max_length=1000, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    # The centre asked staff to look at it; staff decide whether to hide it.
    reported_at = models.DateTimeField(null=True, blank=True)
    report_reason = models.CharField(max_length=300, blank=True)
    # Hidden by staff for breaking the rules; kept for the record.
    is_hidden = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "author"], name="one_review_per_centre")
        ]

    def __str__(self):
        return f"{self.rating}★ for {self.provider}"
