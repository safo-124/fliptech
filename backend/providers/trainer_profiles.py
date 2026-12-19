"""Owned trainer profile queries and atomic nested writes."""

from uuid import uuid4

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _

from catalog.models import Intake, Programme

from .models import Provider, ProviderMembership, TrainerAccount


class TrainerProfileConflict(ValueError):
    """The singular trainer profile cannot be safely read or changed."""


# Fields whose change makes a published listing a different business.
#
# The split is "who and where" against "what it costs and when". A verified
# listing carries a badge saying Fliiptech visited this workshop; if the owner
# can then rename it, move it, or point the enquiry number somewhere else, the
# badge is attached to something nobody checked. Those edits go back through
# review.
#
# contact_phone is on this list and that is the least obvious one. A new SIM is
# a real and ordinary thing, so this costs an honest trainer a wait. But it is
# also the whole attack: get verified, then redirect every enquiry to a number
# that was never visited, with the badge still showing. Waiting is the cheaper
# mistake.
#
# Fees, durations, schedules, intakes and photographs are none of that. They
# are what goes out of date, and Section 12 calls staleness the largest
# ongoing operating cost — so they publish immediately.
REVIEW_TRIGGERING_FIELDS = (
    "name",
    "owner_name",
    "contact_phone",
    "area",
    "address",
    "location",
)

EDITABLE_STATUSES = {
    Provider.Status.DRAFT,
    Provider.Status.CHANGES_REQUESTED,
    # A published listing is editable by the trainer who owns it. Locking it
    # meant every fee correction and new intake was staff work, which is how a
    # directory goes stale — the failure Section 12 names as the largest
    # ongoing cost. PENDING_APPROVAL stays locked because someone is reading
    # it, and SUSPENDED stays locked because that is the point of suspending.
    Provider.Status.PUBLISHED,
}


def owned_profile_queryset(account):
    return (
        Provider.objects.filter(
            trainer_memberships__trainer=account,
            trainer_memberships__role=ProviderMembership.Role.OWNER,
        )
        .select_related("area", "area__region", "business")
        .prefetch_related("programmes__trade", "programmes__intakes", "business__documents")
        .distinct()
    )


def get_owned_profile(account):
    profiles = list(owned_profile_queryset(account)[:2])
    if len(profiles) > 1:
        raise TrainerProfileConflict(_("This account has more than one provider profile."))
    return profiles[0] if profiles else None


def _unique_slug(*, area, name, provider_id=None):
    stem = (slugify(name) or f"provider-{uuid4().hex[:8]}")[:180]
    candidate = stem
    suffix = 2
    existing = Provider.objects.filter(area=area)
    if provider_id is not None:
        existing = existing.exclude(pk=provider_id)
    while existing.filter(slug=candidate).exists():
        candidate = f"{stem}-{suffix}"
        suffix += 1
    return candidate


def _history_save(instance, *, actor, reason, fields=None):
    instance._history_user = actor
    instance._change_reason = reason
    if fields is None:
        instance.save()
    else:
        instance.save(update_fields=[*fields, "updated_at"])


SLUG_ATTEMPTS = 4


def _is_slug_collision(error):
    """True for the unique_provider_slug_per_area failure, not other errors.

    Anything else — a field too long, a broken constraint — is a real problem
    and must not be retried into silence.
    """
    for message in getattr(error, "error_dict", {}).get(NON_FIELD_ERRORS, []):
        params = message.params or {}
        if message.code == "unique_together" and "slug" in params.get("unique_check", ()):
            return True
    return False


def _save_with_unique_slug(provider, *, area, actor, reason):
    """Save, re-deriving the slug if another trainer took the one we picked.

    _unique_slug finds a free slug with a SELECT, so two owners registering
    "Accra Welding Works" in the same area at the same moment can both be told
    the same slug is free. Whoever loses used to get a 500 on the most
    important request of their day.

    The collision arrives as one of two different exceptions depending on how
    close the race was, and both have to be caught:

      ValidationError  the other row was committed before full_clean ran, so
                       validate_unique's own SELECT sees it. This is the usual
                       case, and it is why catching IntegrityError alone was
                       not enough.
      IntegrityError   the other row landed in the gap between that SELECT and
                       our INSERT, leaving the database to reject it.

    Each attempt needs its own savepoint. An IntegrityError leaves the
    enclosing atomic block unusable, so a retry without one fails on the next
    query with a confusing TransactionManagementError instead.
    """
    for attempt in range(SLUG_ATTEMPTS):
        provider.slug = _unique_slug(area=area, name=provider.name, provider_id=provider.pk)
        try:
            with transaction.atomic():
                provider.full_clean()
                _history_save(provider, actor=actor, reason=reason)
            return provider
        except ValidationError as error:
            if not _is_slug_collision(error) or attempt == SLUG_ATTEMPTS - 1:
                raise
        except IntegrityError:
            if attempt == SLUG_ATTEMPTS - 1:
                raise
    return provider


def current_intake_start_date(provider):
    """The intake date already stored, so re-saving it unchanged is allowed.

    Returns None when there is no single unambiguous intake, which makes the
    serializer fall back to requiring a future date.
    """
    if provider is None:
        return None
    programme = first_course(provider)
    if programme is None:
        return None
    intakes = list(programme.intakes.all())
    return intakes[0].start_date if len(intakes) == 1 else None


def first_course(provider):
    """The course the sign-up wizard edits: the centre's first, oldest one.

    A centre may have many (providers/trainer_courses.py, "Your courses");
    the wizard only ever asked about one, so it keeps editing that one and
    leaves the others alone."""
    return provider.programmes.order_by("created_at", "pk").first()


def _same(before, after):
    """Compare two field values for "did the owner actually change this".

    PointField needs `equals` rather than `==`: two Points at the same
    coordinates are different objects, so a plain comparison marks every save
    as a move and sends an untouched listing back for review.

    PhoneNumber and Decimal compare fine, but both arrive as strings from the
    form, so the string form is compared where either side is not a geometry.
    """
    if hasattr(before, "equals") and hasattr(after, "equals"):
        return before.equals(after)
    return str(before or "") == str(after or "")


def _field_label(field):
    return {
        "name": "the workshop name",
        "owner_name": "the owner's name",
        "contact_phone": "the contact number",
        "area": "the area",
        "address": "the address",
        "location": "the map location",
    }.get(field, field)


# Atomic here, not in the view: the row locks below need a transaction, and the
# test suite runs every test inside one, so a missing decorator passes every
# test and fails every real save. It once sat two helpers further up, on _same.
@transaction.atomic
def save_owned_profile(*, account, actor, validated_data):
    # Serialise profile creation for one trainer so two mobile retries cannot
    # both pass the "no membership yet" check.
    account = TrainerAccount.objects.select_for_update().get(pk=account.pk)
    memberships = list(
        ProviderMembership.objects.select_for_update()
        .filter(trainer=account, role=ProviderMembership.Role.OWNER)
        .select_related("provider")[:2]
    )
    if len(memberships) > 1:
        raise TrainerProfileConflict(_("This account has more than one provider profile."))

    provider = memberships[0].provider if memberships else None
    if provider is not None:
        provider = Provider.objects.select_for_update().get(pk=provider.pk)
        if provider.status not in EDITABLE_STATUSES:
            raise TrainerProfileConflict(
                _("This listing is locked while it is being reviewed.")
                if provider.status == Provider.Status.PENDING_APPROVAL
                else _("This listing has been suspended. Contact %(brand)s.")
                % {"brand": settings.BRAND_NAME}
            )

    programme_data = validated_data.pop("programme", None)
    intake_data = programme_data.pop("intake", None) if programme_data else None

    # These belong to the person, not the workshop, so they come off before
    # the rest is splatted onto Provider.
    account_values = {
        "full_name": validated_data.pop("full_name", ""),
        "role": validated_data.pop("role", ""),
        "id_document_type": validated_data.pop("id_document_type", ""),
        "id_document_number": validated_data.pop("id_document_number", ""),
    }
    data_consent = validated_data.pop("data_consent", False)
    # And these to the business the listing belongs to.
    business_values = {
        field: validated_data.pop(field) for field in BUSINESS_FIELDS if field in validated_data
    }
    authority_declared = validated_data.pop("authority_declared", False)

    # Declarations arrive as booleans and are stored as the moment they were
    # made. Once set they are not cleared by a later save that happens to send
    # false: withdrawing consent is a deliberate act, not a dropped checkbox on
    # a form that half-submitted over a bad connection.
    now = timezone.now()
    declared_accurate = validated_data.pop("declared_accurate", False)
    site_visit_consent = validated_data.pop("site_visit_consent", False)

    account_changed = False
    for field, value in account_values.items():
        if value and getattr(account, field) != value:
            setattr(account, field, value)
            account_changed = True
    if data_consent and account.data_consent_at is None:
        account.data_consent_at = now
        account_changed = True
    if authority_declared and account.authority_declared_at is None:
        account.authority_declared_at = now
        account_changed = True
    if account_changed:
        account.full_clean()
        account.save()

    area = validated_data["area"]
    location = Point(validated_data.pop("longitude"), validated_data.pop("latitude"), srid=4326)

    provider_values = {
        **validated_data,
        "area": area,
        "location": location,
        "owner_phone": account.phone,
    }
    if declared_accurate:
        provider_values["declared_accurate_at"] = now
    if site_visit_consent:
        provider_values["site_visit_consent_at"] = now

    if provider is None:
        provider = Provider(**provider_values, status=Provider.Status.DRAFT)
        _save_with_unique_slug(
            provider,
            area=area,
            actor=actor,
            reason="Trainer created profile draft",
        )
        ProviderMembership.objects.create(
            trainer=account,
            provider=provider,
            role=ProviderMembership.Role.OWNER,
        )
    else:
        was_published = provider.status == Provider.Status.PUBLISHED
        # Read before the assignment loop overwrites them.
        before = {field: getattr(provider, field) for field in REVIEW_TRIGGERING_FIELDS}

        for field, value in provider_values.items():
            setattr(provider, field, value)

        changed = [
            field
            for field in REVIEW_TRIGGERING_FIELDS
            if not _same(before[field], getattr(provider, field))
        ]

        if was_published and changed:
            # Back to the queue, with the reason visible to whoever picks it
            # up: a reviewer seeing a listing they already approved needs to
            # know what moved without diffing history.
            provider.status = Provider.Status.PENDING_APPROVAL
            provider.submitted_at = timezone.now()
            provider.review_note = (
                "Re-submitted automatically: the owner changed "
                + ", ".join(_field_label(field) for field in changed)
                + "."
            )
            reason = "Owner changed identifying details; returned for review"
        elif was_published:
            reason = "Owner updated a published listing"
        else:
            reason = "Trainer updated profile draft"

        _save_with_unique_slug(
            provider,
            area=area,
            actor=actor,
            reason=reason,
        )

    _save_business(provider, business_values, actor=actor)

    if programme_data is None:
        # Saved before the course step. Whatever course the profile already
        # has is left exactly as it is: no course in this save is not a request
        # to remove one.
        return get_owned_profile(account)

    # The first course: the wizard's. Others are the trainer's to manage in
    # "Your courses" and are left as they are.
    programme = (
        Programme.objects.select_for_update()
        .filter(provider=provider)
        .order_by("created_at", "pk")
        .first()
    )

    if programme is not None:
        for field, value in programme_data.items():
            setattr(programme, field, value)
        programme.is_active = True
        programme.full_clean()
        _history_save(programme, actor=actor, reason="Trainer updated programme")
    else:
        programme = Programme(provider=provider, is_active=True, **programme_data)
        programme.full_clean()
        _history_save(programme, actor=actor, reason="Trainer created programme")

    intakes = list(Intake.objects.select_for_update().filter(programme=programme)[:2])
    if len(intakes) > 1:
        # Several start dates: they are set in "Your courses", which the
        # wizard's single date would overwrite. Leave them as they are.
        return get_owned_profile(account)

    if intake_data is None:
        if intakes:
            intakes[0].delete()
    elif intakes:
        intake = intakes[0]
        for field, value in intake_data.items():
            setattr(intake, field, value)
        # places_remaining is not a form field: it is the counter that moves as
        # trainees enrol, and the trainer's form has no idea what it should be.
        # Only clamp it, so lowering the offer cannot leave more places
        # remaining than are offered — which the check constraint rejects.
        if intake.places_offered is not None and intake.places_remaining is not None:
            intake.places_remaining = min(intake.places_remaining, intake.places_offered)
        intake.full_clean()
        intake.save()
    else:
        intake = Intake(programme=programme, **intake_data)
        # A brand new intake has had no enrolments, so every place offered is
        # still free. This is the only moment the counter is seeded.
        intake.places_remaining = intake.places_offered
        intake.full_clean()
        intake.save()

    return get_owned_profile(account)


# What a listing must carry before a super admin is asked to decide on it.
#
# Returned as a list rather than raised as one error so the wizard can show a
# checklist. A trainer on a prepaid connection who is told only "not ready"
# submits four more times to find out why.
# One of the workshop, one of the work. Still two photographs, so this asks no
# more of a trainer on prepaid data than before — it just asks for the two that
# answer different questions. "Is this a real place I can get to" and "is the
# work any good" are not the same question, and two pictures of a tidy yard
# answer only the first.
MIN_PHOTOS_TO_SUBMIT = 2


BUSINESS_FIELDS = ("kind", "institution_kind", "year_founded", "office_phone", "office_email")


def _save_business(provider, values, *, actor):
    """Who signed up, on the business the listing belongs to.

    The kind is fixed at the first submission: staff checked an individual's ID
    or an institution's documents, and switching afterwards would put a listing
    live on checks made for something else. Before then it can change freely,
    because somebody who tapped the wrong card has typed nothing yet that
    depends on it.

    An institution's business carries the listing's name, so the school's name
    is one thing in the back office and on the page. An individual's keeps the
    name it was given when it was made.
    """
    from .models import Business

    if not values:
        return
    business = Business.objects.select_for_update().get(pk=provider.business_id)
    if "kind" in values and (provider.submitted_at or provider.published_at):
        if values["kind"] != business.kind:
            raise TrainerProfileConflict(
                _(
                    "Whether you train on your own or as an institution cannot be "
                    "changed after the listing was sent for review."
                )
            )
        values = {k: v for k, v in values.items() if k != "kind"}
    for field, value in values.items():
        setattr(business, field, "" if value is None and field != "year_founded" else value)
    if business.kind == Business.Kind.INDIVIDUAL:
        # Institution details mean nothing for one person's yard; not kept.
        business.institution_kind = ""
        business.year_founded = None
        business.office_phone = ""
        business.office_email = ""
    else:
        business.name = provider.name
    business.full_clean()
    _history_save(business, actor=actor, reason="Trainer updated who is signing up")


def missing_declarations(provider, account):
    """The three ticks still to give, by field name, for the review step's live list."""
    missing = []
    if provider.declared_accurate_at is None:
        missing.append("declared_accurate")
    if provider.site_visit_consent_at is None:
        missing.append("site_visit_consent")
    if account.data_consent_at is None:
        missing.append("data_consent")
    return missing


def submission_blockers(provider, account, *, declarations=True):
    """Everything still missing before this listing can go for review.

    declarations=False leaves out the three ticks: the review step lists
    those itself from missing_declarations, so each line goes the moment its
    box is ticked rather than only after a save.
    """
    from .id_numbers import id_number_problem
    from .identity import has_id_on_file

    blockers = []

    if not account.full_name.strip():
        blockers.append(_("Add your full name."))
    business = provider.business
    institution = business is not None and business.is_institution
    if not account.role:
        blockers.append(
            _("Say whether you are the head, an administrator or the lead trainer.")
            if institution
            else _("Say whether you are the owner, the manager or the lead trainer.")
        )
    if not account.id_document_type or not account.id_document_number.strip():
        blockers.append(_("Add your ID type and number."))
    elif problem := id_number_problem(account.id_document_type, account.id_document_number):
        # A number saved before the rules existed, which no save has corrected.
        blockers.append(problem)

    # The document itself, not just the number. Section 10 keeps it in private
    # storage; this only asks whether one is on file.
    if not has_id_on_file(account, provider):
        blockers.append(_("Upload a photo of your ID."))

    from .models import ProviderPhoto

    kinds = set(provider.photos.values_list("kind", flat=True))
    if ProviderPhoto.Kind.WORKSHOP not in kinds:
        blockers.append(_("Add at least one photo of the workshop itself."))
    if ProviderPhoto.Kind.WORK not in kinds:
        blockers.append(_("Add at least one photo of work you have done."))

    if not provider.programmes.exists():
        blockers.append(_("Add at least one course."))

    if not provider.landmark.strip():
        blockers.append(_("Add the nearest landmark, so we can find the workshop."))

    if institution:
        blockers += institution_blockers(business, account)

    if not declarations:
        return blockers
    if provider.declared_accurate_at is None:
        blockers.append(_("Confirm that the fees and dates you entered are correct."))
    if provider.site_visit_consent_at is None:
        blockers.append(_("Agree to a Fliiptech site visit."))
    if account.data_consent_at is None:
        blockers.append(_("Accept how we handle your personal information."))

    return blockers


def institution_blockers(business, account):
    """What a school must add on top of what every trainer adds."""
    from .models import BusinessDocument

    blockers = []
    if not business.institution_kind:
        blockers.append(_("Say what kind of institution it is."))
    has_proof = business.documents.filter(kind__in=BusinessDocument.PROOF_KINDS).exclude(
        status=BusinessDocument.Status.REJECTED
    )
    if not has_proof.exists():
        blockers.append(
            _(
                "Add a photo of your business registration, CTVET registration, "
                "or a letter from the ministry or GES."
            )
        )
    if account.authority_declared_at is None:
        blockers.append(_("Confirm that you are allowed to act for this institution."))
    return blockers


def business_payload(provider, account=None):
    """Who signed up, and the institution's documents without any link to them.

    Like the ID photo, a document is described (its kind, number and where its
    check has got to) and never linked: the files are private.
    """
    business = provider.business
    if business is None:
        return None
    return {
        "kind": business.kind,
        "kind_locked": bool(provider.submitted_at or provider.published_at),
        "institution_kind": business.institution_kind,
        "year_founded": business.year_founded,
        "office_phone": str(business.office_phone or ""),
        "office_email": business.office_email,
        "authority_declared": bool(account and account.authority_declared_at),
        "documents": [
            {
                "id": document.pk,
                "kind": document.kind,
                "kind_label": document.get_kind_display(),
                "number": document.number,
                "status": document.status,
                "status_label": document.get_status_display(),
                "review_note": document.review_note,
            }
            for document in business.documents.all()
        ],
    }


def _identity_payload(provider, account):
    """Who the trainer says they are, and whether a document is on file.

    `has_document` is a boolean rather than a link. Section 10 requires
    identity documents are never publicly served, and the trainer only needs
    to know whether the upload landed — a URL here would be one careless
    template away from rendering.
    """
    from .identity import has_id_on_file

    if account is None:
        return None
    return {
        "full_name": account.full_name,
        "role": account.role,
        "id_document_type": account.id_document_type,
        "id_document_number": account.id_document_number,
        "has_document": has_id_on_file(account, provider),
        "data_consent_given": account.data_consent_at is not None,
    }


def serialize_profile(provider, account=None):
    """The trainer's own view of their listing.

    `account` is optional so existing callers that only have a provider keep
    working; pass it to include the identity block, which lives on
    TrainerAccount rather than on Provider.
    """
    if provider is None:
        return None

    programmes = sorted(provider.programmes.all(), key=lambda p: (p.created_at, p.pk))
    if not programmes:
        programme_payload = None
    else:
        # The wizard's course: the first. All of them are in "Your courses".
        programme = programmes[0]
        intakes = list(programme.intakes.all())
        intake = intakes[0] if len(intakes) == 1 else None
        programme_payload = {
            "id": programme.pk,
            "trade": {
                "id": programme.trade_id,
                "name": programme.trade.name,
                "slug": programme.trade.slug,
            },
            "trade_other": programme.trade_other,
            "title": programme.title,
            "department": programme.department,
            "fee": format(programme.fee, ".2f"),
            "instalments_allowed": programme.instalments_allowed,
            "instalment_count": programme.instalment_count,
            "instalment_deposit_percent": programme.instalment_deposit_percent,
            "instalment_interval": programme.instalment_interval,
            "instalment_note": programme.instalment_note,
            "duration_weeks": programme.duration_weeks,
            "hours_per_week": programme.hours_per_week,
            "weekly_schedule": programme.weekly_schedule,
            "capacity": programme.capacity,
            "fee_includes_tools": programme.fee_includes_tools,
            "fee_includes_materials": programme.fee_includes_materials,
            "fee_includes_ppe": programme.fee_includes_ppe,
            "fee_includes_certificate": programme.fee_includes_certificate,
            "certificate_awarded": programme.certificate_awarded,
            "extra_costs": (
                format(programme.extra_costs, ".2f") if programme.extra_costs is not None else None
            ),
            "extra_costs_note": programme.extra_costs_note,
            "intake": (
                {
                    "id": intake.pk,
                    "start_date": intake.start_date,
                    "places_offered": intake.places_offered,
                    "places_remaining": intake.places_remaining,
                    "is_open": intake.is_open,
                }
                if intake is not None
                else None
            ),
        }

    return {
        "id": provider.pk,
        "name": provider.name,
        # The listing's public address, once it is live.
        "public_path": (
            f"/{provider.area.slug}/{provider.slug}"
            if provider.status == Provider.Status.PUBLISHED
            else None
        ),
        "owner_name": provider.owner_name,
        "owner_phone": str(provider.owner_phone),
        "contact_phone": str(provider.contact_phone),
        "area": {
            "id": provider.area_id,
            "name": provider.area.name,
            "slug": provider.area.slug,
            "region": provider.area.region.name,
        },
        "address": provider.address,
        "landmark": provider.landmark,
        "directions": provider.directions,
        "lead_trainer_name": provider.lead_trainer_name,
        "in_trade_since": provider.in_trade_since,
        "apprentices_trained": provider.apprentices_trained,
        "teaching_languages": provider.teaching_languages,
        "year_established": provider.year_established,
        "premises_tenure": provider.premises_tenure,
        "trainer_count": provider.trainer_count,
        "trainee_count": provider.trainee_count,
        "declared_accurate_at": provider.declared_accurate_at,
        "site_visit_consent_at": provider.site_visit_consent_at,
        "latitude": provider.location.y,
        "longitude": provider.location.x,
        "status": provider.status,
        "status_label": provider.get_status_display(),
        "review_note": provider.review_note,
        "submitted_at": provider.submitted_at,
        "editable": provider.status in EDITABLE_STATUSES,
        "is_stale": provider.is_listing_stale,
        "last_confirmed_at": provider.last_confirmed_at,
        # Only a published listing can be confirmed, and only that state shows
        # the prompt — a draft has nothing to go out of date yet.
        "can_confirm": provider.status == Provider.Status.PUBLISHED,
        # Public workshop photographs. Safe to hand back a URL: these are the
        # gallery on the provider profile. The identity document below is not,
        # and deliberately has no URL anywhere in this payload.
        "logo": provider.logo.url if provider.logo else None,
        "photos": [
            {
                "id": photo.pk,
                "kind": photo.kind,
                "url": photo.image.url,
                "caption": photo.caption,
                # For a 'before': the finished-work photo it pairs with.
                "before_of": photo.shows_before_of_id,
            }
            for photo in provider.photos.all()
        ],
        "identity": _identity_payload(provider, account),
        "business": business_payload(provider, account),
        "programme": programme_payload,
        # How many courses the centre has, paused ones included.
        "course_count": len(programmes),
    }


@transaction.atomic
def confirm_listing_is_current(provider, *, actor):
    """The trainer's "yes, these fees and dates are still right".

    Section 09 prompts every 90 days and marks a listing unconfirmed 30 days
    after that. Both the prompt and the flag existed; the answer did not — the
    only thing that could clear it was a staff member editing the record, so
    in practice every listing drifted to unconfirmed and stayed there.

    Writes a ListingConfirmation as well as stamping the provider, because the
    flag answers "is this current" and the row answers "who said so and when",
    which is the question asked when a trainee disputes a fee.
    """
    from .models import ListingConfirmation

    if provider.status != Provider.Status.PUBLISHED:
        raise TrainerProfileConflict(_("Only a published listing can be confirmed."))

    from .freshness import open_prompt

    now = timezone.now()
    answer = {
        "responded_at": now,
        "fees_confirmed": True,
        "intakes_confirmed": True,
        "confirmed_by": actor,
        "note": "Confirmed by the owner from their dashboard.",
    }
    # Answering the WhatsApp prompt from the dashboard closes that prompt,
    # rather than leaving it open beside a second row that says the same thing.
    prompt = open_prompt(provider)
    if prompt is not None:
        ListingConfirmation.objects.filter(pk=prompt.pk).update(**answer)
    else:
        ListingConfirmation.objects.create(
            provider=provider, channel=ListingConfirmation.Channel.WHATSAPP, **answer
        )

    provider.last_confirmed_at = now
    provider._history_user = actor
    provider._change_reason = "Owner confirmed fees and dates are current"
    provider.save(update_fields=["last_confirmed_at", "updated_at"])
    return provider
