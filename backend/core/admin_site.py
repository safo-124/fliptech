"""The super admin panel: an oversight dashboard on the back-office home page.

The Django admin gives per-model CRUD, which is what a field officer needs. It
does not answer the questions the founder and operations lead actually ask:
where is the pipeline stuck, which listings are going stale, is the enrolment
number real, and is the graduate record being captured.

Every panel here maps to something the product documentation names as a risk
rather than to whatever happened to be easy to count:

  Pipeline      Section 09's onboarding flow, including the approval step
  Verification  Section 12: "verification does not scale" — this is the cap
  Freshness     Section 12: staleness is the largest ongoing operating cost
  Demand        Section 07: enquiries and the enrolment number that decides
                retention
  Leakage       Section 12 accepts leakage; this measures it instead of
                assuming it
  Year two      Section 08: completions and attestations, which cannot be
                reconstructed later
  Coverage      Section 04: which generated pages have enough inventory to be
                worth indexing, and where the field team should go next
  People        trainee accounts, owner self-onboarding and staff support
                sessions, so the super admin sees everyone the platform serves

Charts are inline SVG rendered here on the server — see core/charts.py for why.
Money and subscription figures are shown to superusers only.
"""

from collections import OrderedDict
from datetime import datetime, time, timedelta

from django.contrib.admin import AdminSite
from django.db.models import Avg, Count, F, Sum
from django.utils import timezone

from . import charts

# The queue definitions are shared with the sidebar badges and the changelist
# filter, so the dashboard cannot quietly disagree with either about how many
# listings are stale. See providers/queues.py.
MIN_LISTINGS_FOR_GENERATED_PAGE = 3
REPLY_WINDOW_HOURS = 48
TREND_WEEKS = 12
TREND_MONTHS = 6


class SkillsHubAdminSite(AdminSite):
    index_template = "admin/skillshub_index.html"
    # Django's login page plus a link to the emailed-code route. A separate
    # filename because a template called admin/login.html cannot extend
    # admin/login.html — the loader would find itself and recurse.
    login_template = "admin/skillshub_login.html"

    def each_context(self, request):
        """Adds the flag the login template needs, and the public site's address.

        each_context rather than a context processor: these are used only
        inside the admin, and a processor would compute them on every render of
        every page in the project.
        """
        from django.conf import settings

        from .site_links import public_site_url

        context = super().each_context(request)
        context["staff_email_login_enabled"] = getattr(settings, "STAFF_EMAIL_LOGIN_ENABLED", False)
        # "View site" in the top bar. Django's default is "/", which is the
        # site only where Caddy puts both on one domain; in development it is
        # this Django server's own 404. See core/site_links.py.
        context["site_url"] = public_site_url("/", request)
        return context

    def get_urls(self):
        from django.urls import path

        return [
            path("money/", self.admin_view(self.money_view), name="money"),
            path("payouts/", self.admin_view(self.payouts_view), name="payouts"),
            path("reports/", self.admin_view(self.reports_view), name="reports"),
            *super().get_urls(),
        ]

    def money_view(self, request):
        """Everything paid on the site, and what needs a look (core/money_page.py).

        A POST asks Paystack about every payment still waiting after an
        hour, the check marketplace_daily also runs.
        """
        from django.contrib import messages
        from django.core.exceptions import PermissionDenied
        from django.http import HttpResponseRedirect
        from django.template.response import TemplateResponse

        from . import money_page as money

        if not (
            request.user.has_perm("marketplace.view_order")
            or request.user.has_perm("courses.view_coursepurchase")
        ):
            raise PermissionDenied
        if request.method == "POST":
            checked = money.check_stuck()
            messages.info(request, f"Asked Paystack about {checked} waiting payment(s).")
            return HttpResponseRedirect(request.get_full_path())
        try:
            days = max(1, min(int(request.GET.get("days", 7)), 365))
        except ValueError:
            days = 7
        context = {
            **self.each_context(request),
            "title": "Money",
            "money": money.summary(request.GET.get("area", "all"), days),
            "day_choices": (1, 7, 30, 90),
        }
        return TemplateResponse(request, "admin/money.html", context)

    def payouts_view(self, request):
        """Sellers' held money and where it is: stuck, held, problems, paid
        (core/payouts_page.py). A POST tries a stuck payout again now."""
        from django.contrib import messages
        from django.core.exceptions import PermissionDenied
        from django.http import HttpResponseRedirect
        from django.template.response import TemplateResponse

        from . import payouts_page

        if not request.user.has_perm("marketplace.view_order"):
            raise PermissionDenied
        if request.method == "POST":
            if not request.user.has_perm("marketplace.change_order"):
                raise PermissionDenied
            level, text = payouts_page.try_again(request.POST.get("order"))
            getattr(messages, level)(request, text)
            return HttpResponseRedirect(request.get_full_path())
        context = {
            **self.each_context(request),
            "title": "Payouts",
            "page": payouts_page.summary(request.GET.get("tab", "stuck")),
            "may_retry": request.user.has_perm("marketplace.change_order"),
        }
        return TemplateResponse(request, "admin/payouts.html", context)

    def index(self, request, extra_context=None):
        """Today: what needs a person, most urgent first (core/today.py).
        The charts that were here are on the Reports page."""
        from django.template.response import TemplateResponse

        from core import activity, delivery, today
        from core.context_processors import back_office

        office = back_office(request).get("back_office", {})
        context = {
            **self.each_context(request),
            **(extra_context or {}),
            "title": "Today",
            "today": today.build(request, office),
            "delivery": delivery.status(),
            "activity": activity.recent(request.user)[:8],
        }
        if request.user.has_perm("marketplace.view_order"):
            from core import today_charts

            context["charts"] = {
                "sales": today_charts.sales(),
                "payouts": today_charts.payouts(),
            }
        request.current_app = self.name
        return TemplateResponse(request, "admin/today.html", context)

    def reports_view(self, request):
        """The reading matter that used to be the home page: pipeline,
        demand, coverage, people and outcomes (build_panel), unchanged."""
        from django.template.response import TemplateResponse

        from core import activity, delivery

        context = {
            **self.each_context(request),
            "title": "Reports",
            "app_list": self.get_app_list(request),
            "panel": self.build_panel(request),
            # What is reaching anyone, first: the response rate two cards down
            # means nothing for any channel that is not actually delivering.
            "delivery": delivery.status(),
            "activity": activity.recent(request.user),
        }
        request.current_app = self.name
        return TemplateResponse(request, self.index_template, context)

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _weekly(queryset, field, weeks=TREND_WEEKS):
        """Counts per week, oldest first, with empty weeks kept as zero.

        Gaps matter here: a week with no enquiries is a real observation about
        demand, and dropping it would draw a flattering line.
        """
        now = timezone.now()
        start = (now - timedelta(weeks=weeks - 1)).date()
        start -= timedelta(days=start.weekday())

        buckets = OrderedDict()
        for i in range(weeks):
            buckets[start + timedelta(weeks=i)] = 0

        # Comparing a DateTimeField against a bare date makes Django build a
        # naive datetime, which warns under USE_TZ and silently shifts the
        # boundary by the UTC offset. Build an aware bound instead, and read
        # each value back in local time so a Friday-evening enquiry in Accra
        # does not land in Saturday's bucket.
        tz = timezone.get_current_timezone()
        lower = datetime.combine(start, time.min, tzinfo=tz)

        rows = queryset.filter(**{f"{field}__gte": lower})
        for value in rows.values_list(field, flat=True):
            day = timezone.localtime(value).date() if isinstance(value, datetime) else value
            monday = day - timedelta(days=day.weekday())
            if monday in buckets:
                buckets[monday] += 1

        labels = [d.strftime("%-d %b") if hasattr(d, "strftime") else str(d) for d in buckets]
        return list(buckets.values()), labels

    @staticmethod
    def _monthly(queryset, field, months=TREND_MONTHS):
        today = timezone.now().date()
        buckets = OrderedDict()
        year, month = today.year, today.month
        keys = []
        for _ in range(months):
            keys.append((year, month))
            month -= 1
            if month == 0:
                month, year = 12, year - 1
        for key in reversed(keys):
            buckets[key] = 0

        earliest = min(buckets)
        cutoff = datetime(earliest[0], earliest[1], 1).date()
        for value in queryset.filter(**{f"{field}__gte": cutoff}).values_list(field, flat=True):
            day = timezone.localtime(value).date() if isinstance(value, datetime) else value
            key = (day.year, day.month)
            if key in buckets:
                buckets[key] += 1

        labels = [datetime(y, m, 1).strftime("%b") for y, m in buckets]
        return list(buckets.values()), labels

    # -- people --------------------------------------------------------------

    def build_people(self, request, now, last_30, work, all_providers):
        """Trainees, workshop owners and support access, for the People row.

        Each block is included only for staff allowed to open what it counts,
        the same rule the sidebar follows.
        """
        from django.urls import reverse

        from enquiries.models import Enquiry, Enrolment
        from providers.models import TrainerAccount
        from trainees.models import SupportSession, TraineeAccount

        user = request.user
        people = {}

        if user.has_perm("trainees.view_traineeaccount"):
            accounts = TraineeAccount.objects.all()
            series, labels = self._weekly(accounts, "created_at")
            with_enquiry = accounts.filter(enquiries__isnull=False).distinct().count()
            repeat = (
                Enquiry.objects.filter(trainee__isnull=False)
                .values("trainee")
                .annotate(n=Count("id"))
                .filter(n__gte=2)
                .count()
            )
            people["trainees"] = {
                "total": accounts.count(),
                "new_30": accounts.filter(created_at__gte=last_30).count(),
                "active_30": accounts.filter(last_seen_at__gte=last_30).count(),
                "switched_off": accounts.filter(is_active=False).count(),
                "with_enquiry": with_enquiry,
                "repeat": repeat,
                "linked_enrolments": Enrolment.objects.filter(trainee__isnull=False).count(),
                "chart": charts.column_chart(series, labels),
                "url": reverse("admin:trainees_traineeaccount_changelist"),
            }

        if user.has_perm("providers.view_traineraccount") or user.has_perm(
            "providers.view_provider"
        ):
            owners = TrainerAccount.objects.all()
            people["owners"] = {
                "to_confirm": owners.filter(
                    approval_status=TrainerAccount.Approval.PENDING, is_active=True
                ).count(),
                "can_confirm": user.has_perm("providers.confirm_trainer"),
                "confirm_url": (
                    reverse("admin:providers_traineraccount_changelist")
                    + "?approval_status__exact=pending"
                ),
                "total": owners.count(),
                "with_profile": owners.filter(memberships__isnull=False).distinct().count(),
                "awaiting": work.submitted_by_owner(all_providers).count(),
                "switched_off": owners.filter(is_active=False).count(),
                "queue_url": (
                    reverse("admin:providers_provider_changelist") + "?queue=submitted_by_owner"
                ),
            }

        if user.has_perm("trainees.view_supportsession"):
            sessions = SupportSession.objects.all()
            people["support"] = {
                "live": sessions.live().count(),
                "last_30": sessions.filter(started_at__gte=last_30).count(),
                "with_edit": sessions.filter(started_at__gte=last_30, can_edit=True).count(),
                "staff_30": sessions.filter(started_at__gte=last_30)
                .values("staff_user")
                .distinct()
                .count(),
                "url": reverse("admin:trainees_supportsession_changelist"),
            }

        return people

    # -- the panel ---------------------------------------------------------

    @staticmethod
    def build_marketplace(last_30):
        """The third pillar, in the one place staff look at everything.

        Products are not reviewed one by one — a confirmed seller publishes
        their own. That makes two numbers worth putting on the front page
        rather than leaving in a changelist: sellers waiting to be confirmed,
        because that queue is the only gate there is, and products currently
        hidden because their seller is not allowed to sell, because those are
        rows that say "Published" and are not.
        """
        from django.db.models import Sum

        from marketplace.models import (
            Order,
            PaymentStatus,
            Product,
            SellerAccount,
            SellerPayment,
        )

        sellers = SellerAccount.objects.all()
        # Sellers sell without waiting for staff (see marketplace/admin.py), so
        # "selling" is every active seller not declined, and "not checked" is
        # how many nobody here has looked at yet.
        confirmed = sellers.filter(is_active=True).exclude(
            approval_status=SellerAccount.Approval.DECLINED
        )
        waiting = confirmed.filter(approval_status=SellerAccount.Approval.PENDING).count()

        products = Product.objects.all()
        live = Product.objects.visible().count()
        published = products.filter(status=Product.Status.PUBLISHED).count()

        return {
            "sellers": confirmed.count(),
            "sellers_waiting": waiting,
            # A seller with no workshop behind them has nothing on file but a
            # phone number, so confirming one is a different decision from
            # confirming a workshop that has already been through the trainer
            # queue. Worth knowing how much of the queue is which.
            "traders": confirmed.filter(provider__isnull=True).count(),
            "workshops_selling": confirmed.filter(provider__isnull=False).count(),
            "live": live,
            # Published rows their seller cannot currently show. Not an error:
            # it is what switching a seller off does. It is here so nobody
            # reads the published count as what buyers can see.
            "hidden_by_seller": published - live,
            "taken_down": products.filter(status=Product.Status.SUSPENDED).count(),
            "new_30": products.filter(created_at__gte=last_30).count(),
            "new_7": products.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
            # What the marketplace earned Fliiptech in 30 days, in cedis.
            "earned": _earned(SellerPayment, Order, PaymentStatus, Sum, last_30),
            "bar": charts.stacked_bar(
                [
                    ("Live", live, charts.GOOD),
                    ("Draft", products.filter(status=Product.Status.DRAFT).count(), charts.MUTED),
                    ("Hidden", published - live, charts.WARN),
                    (
                        "Taken down",
                        products.filter(status=Product.Status.SUSPENDED).count(),
                        charts.BAD,
                    ),
                ],
                height=10,
            ),
        }

    def build_panel(self, request):
        from billing.models import Subscription
        from catalog.models import Trade
        from enquiries.models import Enquiry, Enrolment
        from geography.models import Area
        from providers import queues as work
        from providers.models import Provider, Verification

        now = timezone.now()
        today = now.date()
        last_30 = now - timedelta(days=30)
        prior_30 = now - timedelta(days=60)

        # --- Pipeline -------------------------------------------------------
        by_status = dict(
            Provider.objects.values_list("status")
            .annotate(n=Count("id"))
            .values_list("status", "n")
        )
        pipeline = {
            "draft": by_status.get(Provider.Status.DRAFT, 0),
            "pending": by_status.get(Provider.Status.PENDING_APPROVAL, 0),
            "published": by_status.get(Provider.Status.PUBLISHED, 0),
            "suspended": by_status.get(Provider.Status.SUSPENDED, 0),
        }
        pipeline_bar = charts.stacked_bar(
            [
                ("Draft", pipeline["draft"], charts.MUTED),
                ("Awaiting approval", pipeline["pending"], charts.WARN),
                ("Published", pipeline["published"], charts.GOOD),
                ("Suspended", pipeline["suspended"], charts.BAD),
            ],
            # Slim, because it sits under the headline number on a section card
            # rather than being a chart in its own right. The segment titles
            # carry the detail on hover.
            height=10,
        )

        all_providers = Provider.objects.all()
        published = work.published(all_providers)
        published_count = pipeline["published"]

        # --- Verification ---------------------------------------------------
        never_visited = work.never_visited(all_providers).count()
        due_revisit = work.due_revisit(all_providers).count()
        expiring_soon = (
            Verification.objects.filter(
                expires_on__gte=today, expires_on__lte=today + timedelta(days=30)
            )
            .values("provider")
            .distinct()
            .count()
        )
        visited = published_count - never_visited

        # --- Freshness -------------------------------------------------------
        due_confirmation = work.due_confirmation(all_providers).count()
        shown_as_stale = work.shown_as_stale(all_providers).count()

        # --- Demand -----------------------------------------------------------
        enquiries_30 = Enquiry.objects.filter(created_at__gte=last_30)
        enquiry_count = enquiries_30.count()
        prior_count = Enquiry.objects.filter(
            created_at__gte=prior_30, created_at__lt=last_30
        ).count()
        replied = enquiries_30.filter(
            outcome__replied=True,
            outcome__replied_at__lte=F("created_at") + timedelta(hours=REPLY_WINDOW_HOURS),
        ).count()

        enquiry_series, enquiry_labels = self._weekly(Enquiry.objects.all(), "created_at")
        enrolment_series, enrolment_labels = self._monthly(Enrolment.objects.all(), "started_on")

        enrolments_30 = Enrolment.objects.filter(started_on__gte=last_30.date())
        enrolment_stats = enrolments_30.aggregate(
            n=Count("id"), fees=Sum("fee_paid"), avg=Avg("fee_paid")
        )

        # --- Leakage -----------------------------------------------------------
        total_enrolments = Enrolment.objects.count()
        attributed = Enrolment.objects.filter(enquiry__isnull=False).count()

        # --- Year two -----------------------------------------------------------
        completions = Enrolment.objects.filter(completed_on__isnull=False).count()
        attested = Enrolment.objects.exclude(provider_attestation="not_asked").count()
        recommended = Enrolment.objects.filter(provider_attestation="recommended").count()
        attestation_rate = round(recommended / attested * 100) if attested else None

        # --- Quality --------------------------------------------------------------
        quality = {
            "no_photo": work.no_photo(all_providers).count(),
            "no_programme": work.no_programme(all_providers).count(),
            "no_government_record": published.filter(government_status__isnull=True).count(),
            "no_upcoming_intake": work.no_upcoming_intake(all_providers).count(),
        }

        # --- Coverage grid ----------------------------------------------------------
        trades = list(Trade.objects.filter(is_active=True).order_by("display_order", "name"))
        areas = list(Area.objects.select_related("region").order_by("region__name", "name"))
        counts = {
            (row["programmes__trade"], row["area"]): row["n"]
            for row in published.values("programmes__trade", "area").annotate(
                n=Count("id", distinct=True)
            )
        }
        matrix = [[counts.get((t.id, a.id), 0) for a in areas] for t in trades]
        pairs_total = len(trades) * len(areas)
        pairs_indexable = sum(
            1 for row in matrix for v in row if v >= MIN_LISTINGS_FOR_GENERATED_PAGE
        )

        # --- Rankings -------------------------------------------------------------------
        top_trades = [
            (t["programmes__trade__name"], t["n"])
            for t in published.values("programmes__trade__name")
            .annotate(n=Count("id", distinct=True))
            .order_by("-n")[:6]
            if t["programmes__trade__name"]
        ]
        top_areas = [
            (a["area__name"], a["n"])
            for a in published.values("area__name")
            .annotate(n=Count("id", distinct=True))
            .order_by("-n")[:6]
        ]
        enquiry_by_trade = [
            (e["programme__trade__name"], e["n"])
            for e in Enquiry.objects.values("programme__trade__name")
            .annotate(n=Count("id"))
            .order_by("-n")[:6]
            if e["programme__trade__name"]
        ]

        panel = {
            "pipeline": pipeline,
            "pipeline_bar": pipeline_bar,
            "verification": {
                "never_visited": never_visited,
                "due_revisit": due_revisit,
                "expiring_soon": expiring_soon,
                "visited": visited,
                "published": published_count,
            },
            "freshness": {
                "due_confirmation": due_confirmation,
                "shown_as_stale": shown_as_stale,
                "fresh": published_count - shown_as_stale,
                "published": published_count,
            },
            "demand": {
                "enquiries_30": enquiry_count,
                "enquiries_prior_30": prior_count,
                "change_pct": (
                    round((enquiry_count - prior_count) / prior_count * 100)
                    if prior_count
                    else None
                ),
                "replied_in_window": replied,
                "response_rate": round(replied / enquiry_count * 100) if enquiry_count else None,
                "enrolments_30": enrolment_stats["n"],
                "enrolment_fees_30": enrolment_stats["fees"],
                "average_fee": enrolment_stats["avg"],
                "enquiry_chart": charts.column_chart(enquiry_series, enquiry_labels),
                # The large gradient area chart shadcn's dashboard leads
                # with. The column chart below it stays for reading exact
                # weekly counts, which an area chart is bad at.
                "enquiry_area": charts.sparkline(enquiry_series, enquiry_labels, height=200),
                "enrolment_chart": charts.column_chart(
                    enrolment_series, enrolment_labels, colour=charts.GOOD
                ),
            },
            "leakage": {
                "total": total_enrolments,
                "attributed": attributed,
                "attributed_pct": (
                    round(attributed / total_enrolments * 100) if total_enrolments else None
                ),
            },
            "year_two": {
                "completions": completions,
                "attested": attested,
                "recommended": recommended,
                "attestation_rate": attestation_rate,
                "inflated": attestation_rate is not None and attestation_rate >= 95,
            },
            "quality": quality,
            "coverage": {
                "indexable": pairs_indexable,
                "total": pairs_total,
                "threshold": MIN_LISTINGS_FOR_GENERATED_PAGE,
                "ring": charts.ring(pairs_indexable, pairs_total),
                "heatmap": charts.heatmap(
                    [t.name for t in trades],
                    [a.name for a in areas],
                    matrix,
                    MIN_LISTINGS_FOR_GENERATED_PAGE,
                ),
            },
            "rankings": {
                "trades": charts.bar_list(top_trades),
                "areas": charts.bar_list(top_areas),
                "enquiry_trades": charts.bar_list(enquiry_by_trade, colour=charts.GOOD),
            },
            "is_super": request.user.is_superuser,
        }

        panel["people"] = self.build_people(request, now, last_30, work, all_providers)
        panel["marketplace"] = self.build_marketplace(last_30)

        # Whether this month's enrolment number has been asked for, workshop by
        # workshop. See enquiries/check_ins.py.
        from enquiries import check_ins

        panel["check_ins"] = check_ins.summary(today)

        if request.user.is_superuser:
            active = Subscription.objects.filter(state="active", period_end__gte=today)
            paying = active.filter(price__gt=0).count()
            panel["revenue"] = {
                "active": active.count(),
                "paying": paying,
                "free": active.count() - paying,
                "monthly_value": active.aggregate(v=Sum("price"))["v"],
                "bar": charts.stacked_bar(
                    [
                        ("Paying", paying, charts.GOOD),
                        ("Free listing", active.count() - paying, charts.MUTED),
                    ]
                ),
            }

        return panel


def _earned(SellerPayment, Order, PaymentStatus, Sum, since):
    """Boosts, Shop plans and order commission paid since `since`, in cedis."""
    paid = SellerPayment.objects.filter(status=PaymentStatus.PAID, paid_at__gte=since)
    orders = Order.objects.filter(status=PaymentStatus.PAID, paid_at__gte=since)

    def cedis(queryset, field):
        return (queryset.aggregate(total=Sum(field))["total"] or 0) / 100

    boosts = cedis(paid.boosts(), "amount_pesewas")
    plans = cedis(paid.plans(), "amount_pesewas")
    commission = cedis(orders, "commission_pesewas")
    from marketplace.models import ProductReport, SellerAccount

    visits = (
        SellerAccount.objects.filter(
            verified_at__isnull=True,
            payments__kind=SellerPayment.Kind.VERIFICATION,
            payments__status=PaymentStatus.PAID,
        )
        .distinct()
        .count()
    )
    return {
        "reports_open": ProductReport.objects.filter(state=ProductReport.State.OPEN).count(),
        "problems": Order.objects.filter(stage=Order.Stage.PROBLEM).count(),
        "visits": visits,
        "total": f"{boosts + plans + commission:,.2f}",
        "boosts": f"{boosts:,.2f}",
        "plans": f"{plans:,.2f}",
        "commission": f"{commission:,.2f}",
        "orders": orders.count(),
        # Deposit orders count their balance once it is paid.
        "sales": f"{cedis(orders, 'amount_pesewas') + cedis(orders.filter(balance_status='paid'), 'balance_pesewas'):,.2f}",
    }
