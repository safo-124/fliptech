"""Who pays Fliiptech's share of a marketplace sale.

MARKETPLACE_COMMISSION_PERCENT is the rate. MARKETPLACE_FEE_PAYER says who
pays it:

- "seller" (the default, as before): taken out of the seller's price. A
  GH₵100 product costs the buyer GH₵100 and the seller receives GH₵95.
- "buyer": added on top as buyer protection. The seller receives the GH₵100
  they asked for and the buyer pays GH₵110, shown as GH₵110 wherever a
  buyer sees the product and as "Buyer protection" at checkout.

Either way Fliiptech's share is the order's commission_pesewas, so payouts,
splits and refunds work the same; buyer_fee_pesewas on an order says it was
the buyer who paid it. Only for sellers paid on the site: a maker the buyer
pays directly shows their own price, with no fee.

Like the commission, the fee is on the goods (after any discount), never on
delivery, and is paid whole with the first payment on the site.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings


def buyer_pays():
    return settings.MARKETPLACE_FEE_PAYER == "buyer"


def _rate():
    return Decimal(str(settings.MARKETPLACE_COMMISSION_PERCENT))


def share_pesewas(goods_pesewas):
    """Fliiptech's share of goods worth this much at the seller's prices."""
    share = Decimal(goods_pesewas) * _rate() / 100
    return int(share.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def charges_buyer(seller):
    """Whether a buyer of this seller pays the fee on top of the price."""
    from courses import paystack

    return buyer_pays() and paystack.enabled() and seller.takes_payments


def shown_price(price, seller):
    """A price as a buyer sees it: with buyer protection added where they
    pay it, else the seller's own. None stays None (ask for price)."""
    if price is None or not charges_buyer(seller):
        return price
    return (price + price * _rate() / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
