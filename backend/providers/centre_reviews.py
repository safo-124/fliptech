"""Reviews of training centres: stars, a few taps of praise, words, and the
centre's one reply.

Who may review: somebody signed in who contacted the centre through
Fliiptech, an enquiry sent from one of their own proven phone numbers, at
least REVIEW_AFTER ago (time to visit or start). One review per person per
centre; writing again changes it. Never the centre's own trainers or shop
owner. Staff hide a review that breaks the rules; the centre can report one
but not delete it.

A week after an enquiry the person is invited to review (invite_reviews,
run nightly by queue_freshness_prompts): an app notice and an email, never a
text.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Avg, Count, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.identities import signed_in_phones

from .models import CentreReview, Provider

REVIEW_AFTER = timedelta(days=7)
PAGE = 20


# --------------------------------------------------------------------------
# Numbers for the card and the page


def with_rating(queryset):
    """Annotate rating_average and rating_count from shown reviews.

    Subqueries, not joins: the card already aggregates over courses
    (ProviderQuerySet.for_card), and a join would multiply both."""
    shown = CentreReview.objects.filter(provider=OuterRef("pk"), is_hidden=False).values("provider")
    return queryset.annotate(
        rating_average=Subquery(shown.annotate(a=Avg("rating")).values("a")[:1]),
        rating_count=Coalesce(
            Subquery(shown.annotate(n=Count("id")).values("n")[:1], output_field=IntegerField()),
            0,
        ),
    )


def card_rating(provider):
    """{"average", "count"} for a provider, from annotations when present."""
    if hasattr(provider, "rating_count"):
        average, count = provider.rating_average, provider.rating_count
    else:
        found = provider.centre_reviews.filter(is_hidden=False).aggregate(
            a=Avg("rating"), n=Count("id")
        )
        average, count = found["a"], found["n"]
    return {"average": round(float(average), 1) if average else None, "count": count or 0}


def summary(provider):
    shown = provider.centre_reviews.filter(is_hidden=False)
    found = shown.aggregate(average=Avg("rating"), count=Count("id"))
    spread = dict(shown.values("rating").annotate(n=Count("id")).values_list("rating", "n"))
    praise = dict.fromkeys(CentreReview.Praise.values, 0)
    for chosen in shown.values_list("praise", flat=True):
        for key in chosen or []:
            if key in praise:
                praise[key] += 1
    labels = dict(CentreReview.Praise.choices)
    return {
        "average": round(found["average"], 1) if found["average"] else None,
        "count": found["count"],
        "spread": {str(stars): spread.get(stars, 0) for stars in range(5, 0, -1)},
        # The three things trainees mention most, for "Trainees often mention".
        "praise": [
            {"key": key, "label": labels[key], "count": n}
            for key, n in sorted(praise.items(), key=lambda item: -item[1])
            if n
        ][:3],
    }


def payload(review):
    labels = dict(CentreReview.Praise.choices)
    return {
        "id": review.id,
        "name": review.name,
        "rating": review.rating,
        "praise": [{"key": key, "label": labels[key]} for key in review.praise if key in labels],
        "body": review.body,
        "via_fliiptech": bool(review.enquiry_id),
        "reply": review.reply,
        "replied_at": review.replied_at,
        "created_at": review.created_at,
    }


# --------------------------------------------------------------------------
# Who may review


def short_name(name):
    """ "Kwame Asante" -> "Kwame A."; "" -> "A trainee"."""
    words = [word for word in str(name or "").split() if any(ch.isalpha() for ch in word)]
    if not words:
        return _("A trainee")
    if len(words) == 1:
        return words[0][:40]
    return f"{words[0][:40]} {words[-1][0].upper()}."


def _account_name(user):
    for relation in ("customer_account", "trainee_account", "seller_account", "trainer_account"):
        account = getattr(user, relation, None)
        name = getattr(account, "display_name", "") or getattr(account, "full_name", "")
        if account is not None and name:
            return name
    return ""


def runs_the_centre(user, provider):
    """The centre's own trainers and its shop owner: a centre does not rate
    itself."""
    if provider.trainer_memberships.filter(trainer__user_id=user.pk).exists():
        return True
    seller = getattr(provider, "seller_account", None)
    try:
        return bool(seller and seller.user_id == user.pk)
    except Exception:  # noqa: BLE001 - no shop
        return False


def standing(request, provider):
    """Whether this visitor may review: {"may_review", "reason", "enquiry"}.

    reason: "sign_in", "own_centre", "no_enquiry", "too_soon" or "".
    """
    from enquiries.models import Enquiry

    user = request.user
    if not user or not user.is_authenticated or user.is_staff:
        return {"may_review": False, "reason": "sign_in", "enquiry": None, "ready_on": None}
    if runs_the_centre(user, provider):
        return {"may_review": False, "reason": "own_centre", "enquiry": None, "ready_on": None}
    phones = signed_in_phones(request)
    enquiries = Enquiry.objects.filter(
        provider=provider, state=Enquiry.State.SENT, trainee_phone__in=phones
    ).order_by("created_at")
    first = enquiries.first()
    if first is None:
        return {"may_review": False, "reason": "no_enquiry", "enquiry": None, "ready_on": None}
    ready_on = first.created_at + REVIEW_AFTER
    if ready_on > timezone.now():
        return {
            "may_review": False,
            "reason": "too_soon",
            "enquiry": first,
            "ready_on": ready_on.date(),
        }
    return {"may_review": True, "reason": "", "enquiry": first, "ready_on": None}


REASONS = {
    "sign_in": "Sign in to review this training centre.",
    "own_centre": "This is your own training centre: reviews are for its trainees.",
    "no_enquiry": "Only people who contacted this centre through Fliiptech can review it.",
    "too_soon": "You can review this centre a week after you contacted it.",
}


# --------------------------------------------------------------------------
# The public page


@method_decorator(csrf_protect, name="dispatch")
class CentreReviewsView(APIView):
    """GET: the summary, a page of reviews, and the visitor's own standing
    and review. POST: write or change the visitor's review."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    def _provider(self, pk):
        return get_object_or_404(Provider.objects.published(), pk=pk)

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        provider = self._provider(pk)
        try:
            offset = max(0, int(request.query_params.get("offset", 0)))
        except ValueError:
            offset = 0
        shown = provider.centre_reviews.filter(is_hidden=False)
        page = list(shown[offset : offset + PAGE])
        mine = None
        found = standing(request, provider)
        if request.user and request.user.is_authenticated:
            own = provider.centre_reviews.filter(author=request.user).first()
            mine = payload(own) if own else None
        return Response(
            {
                "summary": summary(provider),
                "results": [payload(review) for review in page],
                "next_offset": offset + PAGE if shown.count() > offset + PAGE else None,
                "praise_options": [
                    {"key": key, "label": label} for key, label in CentreReview.Praise.choices
                ],
                "mine": mine,
                "may_review": found["may_review"],
                "reason": found["reason"],
                "reason_text": _(REASONS[found["reason"]]) if found["reason"] else "",
                "ready_on": found["ready_on"],
            }
        )

    @extend_schema(request=None, responses={201: None})
    def post(self, request, pk):
        provider = self._provider(pk)
        found = standing(request, provider)
        if not found["may_review"]:
            return Response(
                {"detail": _(REASONS[found["reason"]]), "code": found["reason"]},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            rating = int(request.data.get("rating"))
        except (TypeError, ValueError):
            rating = 0
        if not 1 <= rating <= 5:
            return Response(
                {"rating": [_("Choose from one to five stars.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        chosen = request.data.get("praise") or []
        if not isinstance(chosen, list):
            chosen = []
        praise = [key for key in CentreReview.Praise.values if key in chosen]
        body = str(request.data.get("body") or "").strip()[:1000]
        enquiry = found["enquiry"]
        name = short_name(_account_name(request.user) or enquiry.trainee_name)
        review, created = CentreReview.objects.update_or_create(
            provider=provider,
            author=request.user,
            defaults={
                "rating": rating,
                "praise": praise,
                "body": body,
                "name": name,
                "enquiry": enquiry,
            },
        )
        return Response(
            {"review": payload(review), "summary": summary(provider)},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


# --------------------------------------------------------------------------
# The trainer's side


class _TrainerReviewView(APIView):
    authentication_classes = [SessionAuthentication]

    def get_permissions(self):
        from .trainer_views import IsActiveTrainer

        return [IsAuthenticated(), IsActiveTrainer()]

    def provider(self, request):
        from .trainer_views import _account, _profile_for

        provider = _profile_for(_account(request))
        if provider is None:
            raise NotFound(_("Create your workshop details first."))
        return provider

    def review(self, request, review_id):
        review = CentreReview.objects.filter(
            provider=self.provider(request), pk=review_id, is_hidden=False
        ).first()
        if review is None:
            raise NotFound(_("No such review."))
        return review


class TrainerCentreReviewsView(_TrainerReviewView):
    """Every shown review of the trainer's centre, newest first."""

    @extend_schema(responses={200: None})
    def get(self, request):
        provider = self.provider(request)
        reviews = provider.centre_reviews.filter(is_hidden=False)[:100]
        return Response(
            {
                "summary": summary(provider),
                "results": [
                    {**payload(review), "reported": bool(review.reported_at)} for review in reviews
                ],
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class TrainerCentreReplyView(_TrainerReviewView):
    """The centre's one public reply; sending it again changes it, and an
    empty one takes it down."""

    @extend_schema(request=None, responses={200: None})
    def post(self, request, review_id):
        review = self.review(request, review_id)
        review.reply = str(request.data.get("reply") or "").strip()[:1000]
        review.replied_at = timezone.now() if review.reply else None
        review.save(update_fields=["reply", "replied_at", "updated_at"])
        return Response({**payload(review), "reported": bool(review.reported_at)})


@method_decorator(csrf_protect, name="dispatch")
class TrainerCentreReportView(_TrainerReviewView):
    """Ask staff to look at a review that breaks the rules. It stays up
    until they decide."""

    @extend_schema(request=None, responses={200: None})
    def post(self, request, review_id):
        review = self.review(request, review_id)
        reason = str(request.data.get("reason") or "").strip()[:300]
        if not reason:
            return Response(
                {"reason": [_("Say what is wrong with this review.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        review.reported_at = timezone.now()
        review.report_reason = reason
        review.save(update_fields=["reported_at", "report_reason", "updated_at"])
        return Response({**payload(review), "reported": True})


# --------------------------------------------------------------------------
# Asking a week later


def invite_reviews(now=None):
    """Invite everybody who enquired REVIEW_AFTER ago (a day's window, so a
    nightly run asks each once) to review the centre. Returns how many.

    An app notice and an email; never a text (sms="never")."""
    from appsupport.notify import notify
    from enquiries.models import Enquiry

    now = now or timezone.now()
    due = (
        Enquiry.objects.filter(
            state=Enquiry.State.SENT,
            created_at__lte=now - REVIEW_AFTER,
            created_at__gt=now - REVIEW_AFTER - timedelta(days=1),
            provider__status=Provider.Status.PUBLISHED,
        )
        .select_related("provider", "provider__area")
        .order_by("created_at")
    )
    told = set()
    count = 0
    for enquiry in due:
        key = (enquiry.provider_id, str(enquiry.trainee_phone))
        if key in told:
            continue
        told.add(key)
        provider = enquiry.provider
        reviewed = CentreReview.objects.filter(
            Q(enquiry__trainee_phone=enquiry.trainee_phone), provider=provider
        ).exists()
        if reviewed:
            continue
        link = f"/{provider.area.slug}/{provider.slug}#reviews"
        notify(
            enquiry.trainee_phone,
            _(
                "%(brand)s: How was %(centre)s? You contacted them a week ago. "
                "Tell other trainees with a quick review."
            )
            % {"brand": settings.BRAND_NAME, "centre": provider.name},
            sms="never",
            link=link,
        )
        count += 1
    return count
