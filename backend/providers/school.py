"""A school's dashboard: the head's and the office's view of the whole school,
and a trainer's view of the courses they teach.

An individual trainer's workshop and a school are the same Provider row under
the hood, but they are run differently. A workshop is one person, who sees
everything. A school is a head, an office and a staff of trainers, and each of
those should open the dashboard to their own job:

  head (OWNER)            everything, including money and people
  administrator (MANAGER) the day-to-day: courses, enquiries, staff, papers;
                          may add and remove trainers, not administrators
  trainer (TRAINER)       the courses they are named on, and the people who
                          asked about those courses; nothing else of the
                          school's

The words are a school's. The roles underneath are the ones ProviderMembership
already had, plus TRAINER, so every existing check -- an owner-only payout, a
manager's "not the team" -- keeps meaning what it meant.
"""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from enquiries.models import Enquiry

from .models import BusinessDocument, ProviderMembership

SCHOOL_ROLE_LABELS = {
    ProviderMembership.Role.OWNER: "Head of school",
    ProviderMembership.Role.MANAGER: "Administrator",
    ProviderMembership.Role.TRAINER: "Trainer",
}

RECENT_DAYS = 30


def role_label(role, *, institution):
    """What a seat is called: a school's words at a school, the old ones
    everywhere else."""
    if institution:
        return _(SCHOOL_ROLE_LABELS.get(role, role))
    try:
        return ProviderMembership.Role(role).label
    except ValueError:
        return role


def public_path(provider):
    if provider.status != provider.Status.PUBLISHED or not provider.area_id:
        return None
    return f"/{provider.area.slug}/{provider.slug}"


def is_institution(provider):
    business = getattr(provider, "business", None)
    return bool(business and business.is_institution)


def may_run_school(space):
    """Head or administrator of a school: the school dashboard's whole view."""
    return (
        space is not None
        and space.role in ProviderMembership.RUNS_LISTING
        and is_institution(space.provider)
    )


def may_manage_team(space):
    """Who may see the team and invite to it.

    The owner of any listing, as before. At a school, an administrator too,
    though only for trainers (may_handle_role).
    """
    if space is None:
        return False
    if space.is_owner:
        return True
    return space.role == ProviderMembership.Role.MANAGER and is_institution(space.provider)


def may_handle_role(space, role):
    """Whether this seat may invite, withdraw or remove somebody in `role`.

    The line from providers.team -- money and people are the owner's -- with
    one opening: a school's office adds and removes its own teaching staff,
    which is the ordinary run of a term. It still may not add another
    administrator, which is how one borrowed phone becomes the school's.
    """
    if space is None:
        return False
    if space.is_owner:
        return role != ProviderMembership.Role.OWNER
    return (
        space.role == ProviderMembership.Role.MANAGER
        and is_institution(space.provider)
        and role == ProviderMembership.Role.TRAINER
    )


def trainer_card(account, *, request=None):
    """The public card: a name, a face and a line about them."""
    photo = account.photo.url if account.photo else None
    if photo and request is not None:
        photo = request.build_absolute_uri(photo)
    return {
        "name": account.full_name or "",
        "bio": account.bio,
        "photo_url": photo,
    }


def public_trainers(programme, *, request=None):
    """The trainers shown on a course's public page.

    Only those the school has not hidden, and only those who have written a
    name: a card with no name on it is a blank face under the school's name.
    """
    cards = []
    for membership in programme.taught_by.all():
        account = membership.trainer
        if not membership.show_on_courses or not account.is_active or not account.full_name:
            continue
        cards.append(trainer_card(account, request=request))
    return cards


def _next_intake(programme, today):
    upcoming = [intake for intake in programme.intakes.all() if intake.start_date >= today]
    return min(upcoming, key=lambda intake: intake.start_date) if upcoming else None


def course_row(programme, *, today, recent_enquiries):
    nxt = _next_intake(programme, today)
    return {
        "id": programme.pk,
        "title": programme.title,
        "department": programme.department,
        "trade": programme.trade.name,
        "is_active": programme.is_active,
        "fee": format(programme.fee, ".2f"),
        "duration_weeks": programme.duration_weeks,
        "next_start": nxt.start_date if nxt else None,
        "places_remaining": nxt.places_remaining if nxt else None,
        "places_offered": nxt.places_offered if nxt else None,
        "enquiries_recent": recent_enquiries.get(programme.pk, 0),
        "trainers": [
            {
                "membership_id": membership.pk,
                "name": membership.trainer.full_name or str(membership.trainer.phone),
            }
            for membership in programme.taught_by.all()
        ],
    }


def _programmes(provider, *, only_ids=None):
    queryset = (
        provider.programmes.select_related("trade")
        .prefetch_related("intakes", "taught_by__trainer")
        .order_by("department", "-is_active", "title", "pk")
    )
    if only_ids is not None:
        queryset = queryset.filter(pk__in=only_ids)
    return list(queryset)


def _recent_enquiry_counts(provider, since):
    rows = (
        Enquiry.objects.filter(provider=provider, created_at__gte=since)
        .values("programme_id")
        .annotate(n=Count("pk"))
    )
    return {row["programme_id"]: row["n"] for row in rows}


def departments(programmes, *, today, recent_enquiries):
    """Courses grouped the way the school groups them. Ungrouped ones last."""
    groups = {}
    for programme in programmes:
        groups.setdefault(programme.department or "", []).append(
            course_row(programme, today=today, recent_enquiries=recent_enquiries)
        )
    named = sorted((name for name in groups if name), key=str.casefold)
    ordered = named + ([""] if "" in groups else [])
    return [{"name": name, "courses": groups[name]} for name in ordered]


def staff_rows(provider):
    memberships = (
        ProviderMembership.objects.filter(provider=provider)
        .select_related("trainer")
        .annotate(course_count=Count("taught_programmes", distinct=True))
        .order_by("role", "created_at", "pk")
    )
    order = {
        ProviderMembership.Role.OWNER: 0,
        ProviderMembership.Role.MANAGER: 1,
        ProviderMembership.Role.TRAINER: 2,
    }
    rows = sorted(memberships, key=lambda m: (order.get(m.role, 9), m.created_at, m.pk))
    return [
        {
            "id": m.pk,
            "name": m.trainer.full_name or "",
            "phone": str(m.trainer.phone),
            "role": m.role,
            "role_label": role_label(m.role, institution=True),
            "is_owner": m.role == ProviderMembership.Role.OWNER,
            "course_count": m.course_count,
            "show_on_courses": m.show_on_courses,
            "has_card": bool(m.trainer.bio or m.trainer.photo),
            "joined_on": m.created_at.date().isoformat(),
        }
        for m in rows
    ]


def attention(provider, programmes, *, waiting_reply):
    """What needs somebody today, as codes the dashboard words.

    Codes rather than sentences, so the website says them in the visitor's
    language and a test can name them.
    """
    items = []
    business = provider.business
    documents = list(business.documents.all()) if business else []
    for document in documents:
        if document.status == BusinessDocument.Status.REJECTED:
            items.append(
                {
                    "code": "document_rejected",
                    "label": document.get_kind_display(),
                    "note": document.review_note,
                }
            )
    proofs = [d for d in documents if d.kind in BusinessDocument.PROOF_KINDS]
    if not proofs:
        items.append({"code": "no_documents"})
    elif not any(d.status == BusinessDocument.Status.ACCEPTED for d in proofs) and any(
        d.status == BusinessDocument.Status.PENDING for d in proofs
    ):
        items.append({"code": "documents_pending"})
    if waiting_reply:
        items.append({"code": "enquiries_waiting", "count": waiting_reply})
    live = [p for p in programmes if p.is_active]
    no_trainer = [p for p in live if not p.taught_by.all()]
    if no_trainer:
        items.append({"code": "courses_without_trainer", "count": len(no_trainer)})
    today = timezone.localdate()
    no_date = [p for p in live if _next_intake(p, today) is None]
    if no_date:
        items.append({"code": "courses_without_date", "count": len(no_date)})
    if provider.status != provider.Status.PUBLISHED:
        items.append(
            {
                "code": "listing_not_live",
                "status": provider.status,
                "status_label": provider.get_status_display(),
            }
        )
    return items


def _waiting_reply(enquiries):
    return enquiries.filter(Q(outcome__isnull=True) | Q(outcome__replied=False)).count()


def school_payload(space):
    """Everything the head's and the office's overview shows, in one read."""
    provider = space.provider
    business = provider.business
    today = timezone.localdate()
    since = timezone.now() - timedelta(days=RECENT_DAYS)
    programmes = _programmes(provider)
    recent = _recent_enquiry_counts(provider, since)
    recent_enquiries = Enquiry.objects.filter(provider=provider, created_at__gte=since)
    waiting = _waiting_reply(recent_enquiries)
    staff = staff_rows(provider)

    places_left = 0
    for programme in programmes:
        if not programme.is_active:
            continue
        nxt = _next_intake(programme, today)
        if nxt and nxt.places_remaining:
            places_left += nxt.places_remaining

    from .team import live_invites_for

    return {
        "school": {
            "id": provider.pk,
            "name": provider.name,
            "institution_kind": business.institution_kind,
            "institution_kind_label": business.get_institution_kind_display()
            if business.institution_kind
            else "",
            "status": provider.status,
            "status_label": provider.get_status_display(),
            "public_path": public_path(provider),
            "area": provider.area.name if provider.area_id else "",
        },
        "role": space.role,
        "role_label": role_label(space.role, institution=True),
        "can_manage_admins": space.is_owner,
        "figures": {
            "period_days": RECENT_DAYS,
            "enquiries": recent_enquiries.count(),
            "waiting_reply": waiting,
            "courses_live": sum(1 for p in programmes if p.is_active),
            "courses_total": len(programmes),
            "places_left": places_left,
            "trainers": sum(1 for s in staff if s["role"] == ProviderMembership.Role.TRAINER),
            "staff": len(staff),
        },
        "attention": attention(provider, programmes, waiting_reply=waiting),
        "departments": departments(programmes, today=today, recent_enquiries=recent),
        "staff": staff,
        "invites": [
            {
                "id": invite.pk,
                "phone": str(invite.phone),
                "role": invite.role,
                "role_label": role_label(invite.role, institution=True),
                "sent_on": invite.created_at.date().isoformat(),
                "expires_on": invite.expires_at.date().isoformat(),
            }
            for invite in live_invites_for(provider)
        ],
        "documents": [
            {
                "id": d.pk,
                "kind": d.kind,
                "kind_label": d.get_kind_display(),
                "number": d.number,
                "status": d.status,
                "status_label": d.get_status_display(),
                "review_note": d.review_note,
                "uploaded_on": d.created_at.date().isoformat(),
            }
            for d in (business.documents.order_by("-created_at") if business else [])
        ],
    }


def teaching_payload(space, account):
    """A trainer's own courses and the people who asked about them."""
    from .dashboard import enquiry_payload

    provider = space.provider
    today = timezone.localdate()
    since = timezone.now() - timedelta(days=RECENT_DAYS)
    ids = list(
        provider.programmes.filter(
            taught_by__trainer=account, taught_by__provider=provider
        ).values_list("pk", flat=True)
    )
    programmes = _programmes(provider, only_ids=ids)
    recent = _recent_enquiry_counts(provider, since)
    return {
        "school": {
            "id": provider.pk,
            "name": provider.name,
            "public_path": public_path(provider),
        },
        "role": space.role,
        "role_label": role_label(space.role, institution=is_institution(provider)),
        "courses": [course_row(p, today=today, recent_enquiries=recent) for p in programmes],
        "enquiries": enquiry_payload(provider, programme_ids=ids),
        "card": trainer_card(account),
    }
