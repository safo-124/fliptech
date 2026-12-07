"""The back office's home page: what needs a person today.

One list, most urgent first, in three groups (money and buyers, workshops and
trainers, enquiries). Each line is a count and one button that opens exactly
the records counted. Above it, four numbers for the state of things; beside
it, what happened lately. The charts and the rest of the reading matter are
on the Reports page (core/admin_site.py, build_panel), unchanged.

The workshop, enquiry and catalog lines are the sidebar's own queues
(core/context_processors.py): already counted, cached and filtered by what
this member of staff may open, so the Today page and the menu cannot
disagree. The money and marketplace lines are counted here, behind the same
permissions as the pages they open.
"""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

RED, AMBER, BLUE = "red", "amber", "blue"

# Per queue key: how urgent, a line under the label, and the button's word.
ABOUT = {
    "complaints_new": (RED, "A report about a workshop, possibly about safety", "Read"),
    "awaiting_approval": (AMBER, "Submitted by their owner, not live yet", "Review"),
    "never_visited": (AMBER, "Published, and nobody from Fliiptech has been there", "Plan visits"),
    "videos_waiting": (AMBER, "Live but unwatched, reported, or waiting for review", "Watch"),
    "owner_messages": (BLUE, "WhatsApp messages to send to workshop owners", "Send"),
    "check_ins_due": (BLUE, "Ask each workshop how many enrolled this month", "Start"),
    "trainers_to_confirm": (
        AMBER,
        "Confirm trainer sign-ups before their workshops can go live",
        "Confirm",
    ),
    "delivery_failed": (RED, "The workshop never received these enquiries", "Resend"),
    "awaiting_verification": (BLUE, "The learner has not confirmed their number yet", "Open"),
    "sent_awaiting_reply": (BLUE, "Sent, and the workshop has not answered yet", "Follow up"),
    "active_no_future_intake": (BLUE, "They look closed to learners", "Remind"),
    "past_open": (BLUE, "A start date that has passed is still open", "Close"),
    "full_open": (BLUE, "No places left, still open", "Close"),
    "availability_missing": (BLUE, "Places left not recorded", "Fill in"),
}
ABOUT.update(
    {
        "due_revisit": (BLUE, "The last site visit was over a year ago", "Plan visits"),
        "shown_as_stale": (BLUE, "Learners see these as not recently confirmed", "Confirm"),
        "no_photo": (BLUE, "A listing without a photograph gets few enquiries", "Add photos"),
        "no_programme": (BLUE, "Learners cannot see what is taught or what it costs", "Open"),
        "no_upcoming_intake": (BLUE, "Learners cannot see when to start", "Remind"),
        "codes_to_send": (RED, "Somebody is waiting for a sign-in code", "Send"),
    }
)
# Plainer names on this page than the sidebar's short queue labels.
LABELS = {
    "awaiting_approval": "Workshops waiting for approval",
    "never_visited": "Workshops never visited",
    "due_revisit": "Workshops due a new visit",
    "shown_as_stale": "Listings shown as unconfirmed",
    "no_photo": "Workshops with no photograph",
    "no_programme": "Workshops with no course listed",
    "no_upcoming_intake": "Workshops with no upcoming start date",
    "active_no_future_intake": "Courses with no future start date",
    "past_open": "Start dates passed but still open",
    "full_open": "Full start dates still open",
    "availability_missing": "Start dates with places not recorded",
    "delivery_failed": "Enquiries that failed to send",
    "awaiting_verification": "Enquiries waiting for the learner's code",
    "sent_awaiting_reply": "Enquiries waiting for the workshop's reply",
}
ORDER = {RED: 0, AMBER: 1, BLUE: 2}


def _line(key, label, count, url, sub="", tone=BLUE, button="Open"):
    tone, sub_default, button_default = ABOUT.get(key, (tone, sub, button))
    return {
        "key": key,
        "label": LABELS.get(key, label),
        "count": count,
        "url": url,
        "sub": sub or sub_default,
        "tone": tone,
        "button": button_default if key in ABOUT else button,
    }


def _money_lines(user):
    """Buyers' problems and payouts: only for staff who can see orders."""
    from accounts.models import PayoutAccount
    from core.money_page import stuck_payments
    from marketplace.models import Order, PaymentStatus

    lines, clear = [], []
    if not user.has_perm("marketplace.view_order"):
        return lines, clear
    orders = reverse("admin:marketplace_order_changelist")
    found = [
        _line(
            "order_problems",
            "Buyers who reported a problem",
            Order.objects.filter(stage=Order.Stage.PROBLEM).count(),
            f"{orders}?stage__exact=problem",
            "Decide: release the money to the seller or refund the buyer",
            RED,
            "Decide",
        ),
        _line(
            "payouts_stuck",
            "Payouts to sellers that could not be sent",
            Order.objects.filter(status=PaymentStatus.PAID, payout=Order.Payout.FAILED)
            .exclude(stage=Order.Stage.REFUNDED)
            .count(),
            reverse("admin:payouts") + "?tab=stuck",
            "Paystack's reason is on the Payouts page",
            RED,
            "Open Payouts",
        ),
        _line(
            "payments_waiting",
            "Payments still waiting after an hour",
            len(stuck_payments()),
            f"{orders}?status__exact=pending",
            "Ask Paystack about them from the Money page",
            AMBER,
            "Check",
        ),
    ]
    if user.has_perm("accounts.view_payoutaccount"):
        found.append(
            _line(
                "payout_names",
                "Payout names to check against the ID",
                PayoutAccount.objects.filter(
                    name_check__in=[
                        PayoutAccount.NameCheck.DIFFERENT,
                        PayoutAccount.NameCheck.UNKNOWN,
                    ],
                    staff_cleared_at__isnull=True,
                ).count(),
                reverse("admin:accounts_payoutaccount_changelist") + "?staff_cleared_at__isempty=1",
                "Their money waits until someone looks",
                AMBER,
                "Review",
            )
        )
    for line in found:
        (lines if line["count"] else clear).append(line)
    return lines, clear


def _marketplace_lines(user):
    from marketplace.models import ProductReport, SellerAccount

    lines, clear = [], []
    found = []
    if user.has_perm("marketplace.view_productreport"):
        found.append(
            _line(
                "product_reports",
                "Products reported by buyers",
                ProductReport.objects.filter(state=ProductReport.State.OPEN).count(),
                reverse("admin:marketplace_productreport_changelist") + "?state__exact=open",
                "Look at the product; take it down if it should not be there",
                AMBER,
                "Look",
            )
        )
    if user.has_perm("marketplace.view_selleraccount"):
        found.append(
            _line(
                "sellers_waiting",
                "Sellers nobody has looked at yet",
                SellerAccount.objects.filter(
                    is_active=True, approval_status=SellerAccount.Approval.PENDING
                ).count(),
                reverse("admin:marketplace_selleraccount_changelist")
                + "?approval_status__exact=pending",
                "They sell already; confirm them, or decline to hide their shop",
                BLUE,
                "Check",
            )
        )
    for line in found:
        (lines if line["count"] else clear).append(line)
    return lines, clear


def _queue_lines(queues):
    return [
        _line(queue["key"], queue["label"], queue["count"], queue["url"])
        for queue in queues
        if queue.get("count")
    ]


def _sorted(lines):
    return sorted(lines, key=lambda line: (ORDER[line["tone"]], -line["count"]))


def _numbers(user, back_office):
    from enquiries.models import Enquiry
    from marketplace.models import Product, SellerAccount
    from providers.models import Provider

    since = timezone.now() - timedelta(days=30)
    numbers = []
    if user.has_perm("providers.view_provider"):
        numbers.append(
            {
                "label": "Workshops live",
                "value": Provider.objects.filter(status=Provider.Status.PUBLISHED).count(),
                "note": f"{Provider.objects.filter(status=Provider.Status.PENDING_APPROVAL).count()} waiting to be approved",
            }
        )
    if user.has_perm("enquiries.view_enquiry"):
        waiting = sum(q["count"] for q in back_office.get("enquiry_queues", []))
        numbers.append(
            {
                "label": "Enquiries, 30 days",
                "value": Enquiry.objects.filter(created_at__gte=since).count(),
                "note": f"{waiting} need following up" if waiting else "None need following up",
            }
        )
    if user.has_perm("marketplace.view_order"):
        from core.money_page import summary

        money = summary("all", 30)
        numbers.append(
            {
                "label": "Paid on the site, 30 days",
                "value": f"GH₵{money['came_in']}",
                "note": f"GH₵{money['kept']} kept by Fliiptech",
            }
        )
    if user.has_perm("marketplace.view_selleraccount"):
        selling = (
            SellerAccount.objects.filter(is_active=True)
            .exclude(approval_status=SellerAccount.Approval.DECLINED)
            .count()
        )
        numbers.append(
            {
                "label": "Sellers selling",
                "value": selling,
                "note": f"{Product.objects.visible().count()} products buyers can see",
            }
        )
    return numbers


def _donut(tones):
    """Three arcs, most urgent first, for the to-do ring (radius 46)."""
    circumference, offset, arcs = 289.0, 0.0, []
    total = sum(tones.values())
    # A thin gap between arcs, so the three read as separate parts.
    gap = 3.0 if sum(1 for count in tones.values() if count) > 1 else 0.0
    for tone, label in ((RED, "Urgent"), (AMBER, "Soon"), (BLUE, "When you can")):
        length = round(circumference * tones[tone] / total, 1) if total else 0
        arcs.append(
            {
                "tone": tone,
                "label": label,
                "count": tones[tone],
                "dash": f"{max(round(length - gap, 1), 0)} {circumference}",
                "offset": round(-offset, 1),
            }
        )
        offset += length
    return arcs


def build(request, back_office):
    """Everything the Today page shows, for this request's user."""
    user = request.user
    back_office = back_office or {}
    money, money_clear = _money_lines(user)
    market, market_clear = _marketplace_lines(user)
    groups = [
        {"title": "Money and buyers", "lines": _sorted(money + market)},
        {
            "title": "Workshops and trainers",
            "lines": _sorted(
                _queue_lines(back_office.get("trainer_queues", []))
                + _queue_lines(back_office.get("queues", []))
                + _queue_lines(back_office.get("catalog_queues", []))
            ),
        },
        {
            "title": "Enquiries",
            "lines": _sorted(_queue_lines(back_office.get("enquiry_queues", []))),
        },
    ]
    groups = [group for group in groups if group["lines"]]
    now = timezone.localtime()
    part = "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
    name = user.first_name or user.get_username()
    tones = {RED: 0, AMBER: 0, BLUE: 0}
    for group in groups:
        for line in group["lines"]:
            tones[line["tone"]] += line["count"]
    return {
        "greeting": f"Good {part}, {name}",
        "tones": _donut(tones),
        "date": now,
        "groups": groups,
        "total": sum(line["count"] for group in groups for line in group["lines"]),
        "clear": [line["label"] for line in money_clear + market_clear],
        "numbers": _numbers(user, back_office),
    }
