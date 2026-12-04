"""Orders as cards in a shop chat.

A buyer's paid orders with a shop show in their chat with it, each as a card
that says where the order and its money stand and offers the one next step
for whoever is looking: the seller hands it over, then the buyer confirms
they have it (which releases a held payment at once) or reports a problem.

Nothing is stored for this. The cards are the orders themselves, found by
the shop and the buyer's phone, and their buttons call the same endpoints
as the order pages (OwnOrderView, OrderReceivedView, OrderProblemView), so a
step taken in either place shows in both. Messages are the chat's own: an
order card cannot be typed or faked by either side.
"""

from datetime import timedelta

from django.conf import settings

from core.media import public_url

from .models import Order, PaymentStatus

# The most recent orders shown in one chat; older ones are on the order pages.
LIMIT = 10


def _money(pesewas):
    return f"{pesewas / 100:.2f}"


def orders_in_chat(conversation):
    """The paid orders between this chat's buyer and shop, oldest first."""
    if not conversation.seller_id or conversation.buyer_id is None:
        return []
    phone = conversation.buyer.phone
    if not phone:
        return []
    orders = (
        Order.objects.filter(
            seller_id=conversation.seller_id,
            buyer_phone=phone,
            status=PaymentStatus.PAID,
        )
        .select_related("seller", "product")
        .prefetch_related("product__photos")
        .order_by("-paid_at")[:LIMIT]
    )
    return list(reversed(orders))


def _status(order):
    """Where the order stands, in one word the website and app put into words."""
    if order.stage == Order.Stage.REFUNDED or order.payout == Order.Payout.REFUNDED:
        return "refunded"
    if order.stage == Order.Stage.PROBLEM:
        return "problem"
    if order.payout == Order.Payout.FAILED:
        # The seller's money is stuck; staff are told (payout_notices). For
        # the buyer the order is done.
        return "failed"
    if order.payout == Order.Payout.SENDING:
        return "sending"
    if order.payout == Order.Payout.RELEASED:
        return "paid"
    if order.stage == Order.Stage.NEW:
        return "handover"
    if order.stage == Order.Stage.DELIVERED:
        return "with_buyer"
    # Received: paid out already (split), or about to be.
    return "paid" if order.payout == Order.Payout.SPLIT else "sending"


def card(order, side, request):
    """One order, as `side` ("buyer" or "seller") sees it in the chat."""
    from .chat import BUSINESS, PERSON

    held = order.payout != Order.Payout.SPLIT
    product = order.product
    photo = next(iter(product.photos.all()), None) if product else None
    release_on = None
    if held and order.stage == Order.Stage.DELIVERED and order.delivered_at:
        release_on = order.delivered_at + timedelta(days=settings.MARKETPLACE_RELEASE_DAYS)
    seller = order.seller
    state = _status(order)
    open_stage = order.stage in (Order.Stage.NEW, Order.Stage.DELIVERED)
    data = {
        "reference": order.reference,
        "product": order.product_name,
        "product_id": order.product_id,
        "quantity": order.quantity,
        "photo": public_url(photo.image.url, request) if photo and photo.image else None,
        "paid": _money(order.paid_pesewas),
        "fulfilment": order.fulfilment,
        "held": held,
        "status": state,
        "stage": order.stage,
        "paid_at": order.paid_at,
        "delivered_at": order.delivered_at,
        "received_at": order.received_at,
        "released_at": order.released_at,
        "problem_at": order.problem_at,
        "release_on": release_on,
        # Where the seller's money goes: the bank or network and the last
        # four digits only, as on the seller's own Payouts list.
        "to": (
            {"bank": seller.payout_bank_name, "last4": seller.payout_account_last4}
            if held and seller.payout_account_last4
            else None
        ),
        "can": {
            # The buyer confirms only after the seller says it was handed
            # over, so "confirm first, I'll bring it later" has no button to
            # point at. Before that the order page still has it.
            "received": side == PERSON and order.stage == Order.Stage.DELIVERED,
            "problem": side == PERSON and open_stage,
            "handover": side == BUSINESS and order.stage == Order.Stage.NEW and order.fully_paid,
        },
        # A deposit order still being made: nothing to hand over yet.
        "balance_due": not order.fully_paid,
        # Buyer protection the buyer paid on top of the seller's prices.
        "buyer_fee": _money(order.buyer_fee_pesewas),
    }
    if side == BUSINESS:
        data["yours"] = _money(order.online_share_pesewas)
        # Only what came out of the seller's prices.
        data["commission"] = _money(order.seller_commission_pesewas)
    return data


def cards(conversation, side, request):
    return [card(order, side, request) for order in orders_in_chat(conversation)]
