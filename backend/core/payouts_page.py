"""The back office's "Payouts" page: sellers' held money and where it is.

Only orders whose money Fliiptech holds for the buyer and then sends on
(marketplace/payouts.py). Four tabs:

  stuck     the transfer could not be sent: Paystack's reason, Try again
  held      waiting for the buyer, the release date, or a transfer under way
  problem   the buyer reported a problem: staff release or refund the order
  paid      sent in the last 30 days

The daily job retries stuck ones each morning and emails staff about them
(marketplace/payout_notices.py); Try again sends one now.
"""

from datetime import timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

TABS = ("stuck", "held", "problem", "paid")


def _cedis(pesewas):
    return f"GH₵{pesewas / 100:,.2f}"


def _queries():
    from marketplace.models import Order, PaymentStatus

    held = Order.objects.filter(status=PaymentStatus.PAID).exclude(stage=Order.Stage.REFUNDED)
    since = timezone.now() - timedelta(days=30)
    return {
        "stuck": held.filter(payout=Order.Payout.FAILED),
        "held": held.filter(payout__in=[Order.Payout.HELD, Order.Payout.SENDING]).exclude(
            stage=Order.Stage.PROBLEM
        ),
        "problem": held.filter(stage=Order.Stage.PROBLEM).exclude(
            payout__in=[Order.Payout.RELEASED, Order.Payout.SPLIT]
        ),
        "paid": Order.objects.filter(payout=Order.Payout.RELEASED, released_at__gte=since),
    }


def _state(order):
    from marketplace.models import Order

    if order.payout == Order.Payout.FAILED:
        return "Failed", "bad"
    if order.payout == Order.Payout.SENDING:
        return "On its way", "info"
    if order.payout == Order.Payout.RELEASED:
        return f"Paid {order.released_at:%-d %b}" if order.released_at else "Paid", "good"
    if order.stage == Order.Stage.PROBLEM:
        return "Problem reported", "warn"
    if order.stage == Order.Stage.NEW:
        return "Not handed over yet", "quiet"
    if order.delivered_at:
        due = order.delivered_at + timedelta(days=settings.MARKETPLACE_RELEASE_DAYS)
        return f"Held until {due:%-d %b}", "quiet"
    return "Held", "quiet"


def summary(tab="stuck"):
    from marketplace.payout_notices import account_problem

    tab = tab if tab in TABS else "stuck"
    queries = _queries()
    rows = []
    for order in queries[tab].select_related("seller").order_by("-updated_at")[:200]:
        label, tone = _state(order)
        rows.append(
            {
                "id": order.pk,
                "seller": order.seller.business_name,
                "account": (
                    f"{order.seller.payout_bank_name} ••{order.seller.payout_account_last4}"
                    if order.seller.payout_account_last4
                    else "No payout account"
                ),
                "reference": order.reference,
                "amount": _cedis(order.online_share_pesewas),
                "state": label,
                "tone": tone,
                "note": order.transfer_note,
                "seller_side": tab == "stuck" and account_problem(order),
                "url": reverse("admin:marketplace_order_change", args=[order.pk]),
            }
        )
    return {
        "tab": tab,
        "tabs": [{"key": key, "count": queries[key].count()} for key in TABS],
        "rows": rows,
        "release_days": settings.MARKETPLACE_RELEASE_DAYS,
    }


def try_again(order_id):
    """Send one stuck payout now. Returns (message level, text)."""
    from courses import paystack
    from marketplace import payouts
    from marketplace.models import Order

    order = Order.objects.filter(pk=order_id).select_related("seller").first()
    if order is None:
        return "error", "No such order."
    if order.payout != Order.Payout.FAILED:
        return "info", f"Order {order.reference} is not stuck; nothing was sent."
    try:
        order = payouts.release(order)
    except paystack.PaystackError as exc:
        return "error", f"Paystack: {exc}"
    if order.payout == Order.Payout.FAILED:
        reason = (order.transfer_note or "no reason given").rstrip(".")
        return "error", f"Still not sent: {reason}."
    if order.payout == Order.Payout.RELEASED:
        return "success", f"Sent to {order.seller.business_name}."
    return "success", f"On its way to {order.seller.business_name}; Paystack confirms it shortly."
