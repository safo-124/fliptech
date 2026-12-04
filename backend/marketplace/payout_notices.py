"""Telling people where a held payment's money is.

The seller, at each step of buyer protection (marketplace/payouts.py):

  held      handed over: the money comes on a date, or sooner if the buyer
            confirms (app and email only; it is news, not urgent)
  sent      the transfer is on its way to their MoMo or bank
  arrived   Paystack confirms it reached them
  failed    it could not be sent; once per failure, not every daily retry

and staff, once a morning, when any payout is stuck (`tell_staff`). Each
notice is sent after the change is saved and never undoes it: one that fails
is logged and nothing else.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse

from appsupport.notify import notify
from core.mail import send_email
from core.sms import send_sms

from .models import Order, PaymentStatus

logger = logging.getLogger(__name__)

# Words in Paystack's reason that mean the seller's own account is the
# problem (closed, mistyped), not a delay on Fliiptech's side.
ACCOUNT_PROBLEMS = ("account", "recipient", "invalid", "resolve", "no payout")


def _cedis(pesewas):
    return f"GH₵{pesewas / 100:,.2f}".replace(".00", "")


def _where(seller):
    bank = seller.payout_bank_name or "your account"
    last4 = f" ••{seller.payout_account_last4}" if seller.payout_account_last4 else ""
    return f"{bank}{last4}"


def _money_page():
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/sell/shop?tab=orders"


def _tell(phone, message, *, sms="auto"):
    try:
        notify(phone, message, sms=sms, send=send_sms)
    except Exception:  # noqa: BLE001 - a notice that fails must not undo the change
        logger.exception("Could not tell %s about a payout", phone)


def account_problem(order):
    note = (order.transfer_note or "").lower()
    return any(word in note for word in ACCOUNT_PROBLEMS)


def held(order):
    """Handed over: when the held money comes."""
    if order.payout != Order.Payout.HELD or not order.delivered_at:
        return
    due = order.delivered_at + timedelta(days=settings.MARKETPLACE_RELEASE_DAYS)
    _tell(
        order.seller.phone,
        f"{settings.BRAND_NAME}: money held for order {order.reference}. "
        f"{_cedis(order.online_share_pesewas)} comes to you on {due:%a %-d %b}, or sooner "
        f"when the buyer confirms they have it. {_money_page()}",
        sms="never",
    )


def sent(order):
    commission = order.seller_commission_pesewas
    # Nothing taken from the seller when the buyer paid for protection.
    breakdown = (
        f" ({_cedis(order.online_share_pesewas + commission)} less {_cedis(commission)} commission)"
        if commission
        else ", your full price"
    )
    _tell(
        order.seller.phone,
        f"{settings.BRAND_NAME}: {_cedis(order.online_share_pesewas)} is on its way to your "
        f"{_where(order.seller)} for order {order.reference}{breakdown}. "
        f"It usually arrives within minutes. {_money_page()}",
    )


def arrived(order):
    _tell(
        order.seller.phone,
        f"{settings.BRAND_NAME}: {_cedis(order.online_share_pesewas)} has arrived in your "
        f"{_where(order.seller)} for order {order.reference}. {_money_page()}",
    )


def failed(order):
    if account_problem(order):
        ask = (
            "Paystack could not pay into that account. Check your payout account in your "
            "shop; we will try again tomorrow."
        )
    else:
        ask = "There is a delay on our side. We are on it and will try again tomorrow."
    _tell(
        order.seller.phone,
        f"{settings.BRAND_NAME}: we could not send {_cedis(order.online_share_pesewas)} for "
        f"order {order.reference} to your {_where(order.seller)} yet. {ask} {_money_page()}",
    )


def changed(order, was):
    """After a payout's state changed from `was`: the notice that fits."""
    if order.payout == was:
        return
    if order.payout == Order.Payout.SENDING:
        sent(order)
    elif order.payout == Order.Payout.RELEASED:
        arrived(order)
    elif order.payout == Order.Payout.FAILED:
        failed(order)


# --------------------------------------------------------------------------
# Staff


def stuck():
    """Paid orders whose payout could not be sent."""
    return (
        Order.objects.filter(status=PaymentStatus.PAID, payout=Order.Payout.FAILED)
        .exclude(stage__in=[Order.Stage.REFUNDED])
        .select_related("seller")
        .order_by("paid_at")
    )


def staff_addresses():
    """Who hears about stuck payouts: STAFF_ALERT_EMAILS, else every active
    superuser with an email address."""
    chosen = [address for address in settings.STAFF_ALERT_EMAILS if address]
    if chosen:
        return chosen
    users = get_user_model().objects.filter(is_active=True, is_superuser=True).exclude(email="")
    return sorted({user.email for user in users})


def tell_staff():
    """One email a morning when any payout is stuck; nothing otherwise.
    Returns how many were listed."""
    orders = list(stuck())
    if not orders:
        return 0
    addresses = staff_addresses()
    if not addresses:
        logger.warning("%d payout(s) stuck and no staff address to tell", len(orders))
        return len(orders)
    lines = []
    for order in orders:
        reason = order.transfer_note or "No reason given"
        side = " The seller has been asked to check it." if account_problem(order) else ""
        lines.append(
            f"- {order.seller.business_name}: {_cedis(order.online_share_pesewas)}, "
            f"order {order.reference}\n  {reason}.{side}"
        )
    count = len(orders)
    subject = f"{count} payout{'s are' if count != 1 else ' is'} stuck"
    page = f"{settings.PUBLIC_SITE_URL.rstrip('/')}{reverse('admin:payouts')}?tab=stuck"
    body = (
        "Good morning. These sellers have not been paid yet:\n\n"
        + "\n\n".join(lines)
        + f"\n\nOpen Payouts in the back office: {page}\n\n"
        "The daily job tries again each morning."
    )
    for address in addresses:
        try:
            send_email(address, f"{settings.BRAND_NAME}: {subject}", body)
        except Exception:  # noqa: BLE001
            logger.exception("Could not email %s about stuck payouts", address)
    return count
