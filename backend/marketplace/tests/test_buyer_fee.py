# ruff: noqa: F811 - pytest fixtures imported from test_trust are re-used as arguments.
"""Buyer protection paid by the buyer (marketplace/fees.py): the seller
keeps the price they set, the buyer pays the fee on top, and nothing is
charged twice or to a seller the buyer pays directly."""

import pytest
from django.urls import reverse

from marketplace.models import Order
from marketplace.tests.test_trust import (  # noqa: F401
    BUYER,
    JSON,
    as_seller,
    calls,
    held,
    paid_held_order,
    pay_order,
    paystack_on,
    product,
    texts,
    transfers,
    verify_phone,
    world,
)


@pytest.fixture
def buyer_pays(settings):
    settings.MARKETPLACE_FEE_PAYER = "buyer"
    settings.MARKETPLACE_COMMISSION_PERCENT = 10


def price(client, seller, items, **extra):
    return client.post(
        reverse("shop-price", args=[seller.pk]),
        {"items": items, "fulfilment": "pickup", **extra},
        content_type=JSON,
    ).json()


@pytest.mark.django_db
def test_the_buyer_sees_and_pays_the_price_plus_protection(client, world, buyer_pays):
    chair = product(world["ama"], "Chair", price="20.00", was_price="25.00")

    card = client.get(reverse("product-detail", args=[chair.pk])).json()
    assert card["price"] == "22.00"
    assert card["protection"] == "2.00"
    assert card["was_price"] == "27.50"

    priced = price(client, world["ama"], [{"product": chair.pk, "quantity": 3}])
    assert priced["subtotal"] == "60.00"  # the seller's prices
    assert priced["fee"] == "6.00"
    assert priced["total"] == priced["pay_now"] == "66.00"


def paid_with_fee(client, world, calls):
    """A GH₵100 product, paid in full: GH₵110 with buyer protection."""
    bag = product(world["ama"], "Bag", price="100.00")
    verify_phone(client)
    reference = client.post(
        reverse("product-order-create", args=[bag.pk]),
        {"phone": BUYER, "name": "Esi", "fulfilment": "pickup"},
        content_type=JSON,
    ).json()["reference"]
    pay_order(client, calls, reference, 11000)
    return Order.objects.get(reference=reference)


@pytest.mark.django_db
def test_the_seller_receives_their_full_price(client, world, calls, texts, held, buyer_pays):
    order = paid_with_fee(client, world, calls)
    assert order.status == "paid"

    init = next(payload for _, path, payload, _ in calls if path == "/transaction/initialize")
    assert init["amount"] == 11000
    assert order.amount_pesewas == 11000
    assert order.buyer_fee_pesewas == order.commission_pesewas == 1000
    assert order.online_share_pesewas == 10000
    assert order.seller_commission_pesewas == 0

    client.post(reverse("order-received", args=[order.reference]))
    [sent] = transfers(calls)
    assert sent["amount"] == 10000
    from appsupport.models import Notice
    from marketplace import payout_notices

    payout_notices.sent(Order.objects.get(pk=order.pk))
    said = Notice.objects.filter(phone=str(world["ama"].phone)).last().body
    assert "GH₵100 is on its way" in said and "your full price" in said
    assert "commission" not in said

    shop = as_seller(client, world["ama"])
    row = shop.get(reverse("seller-payouts")).json()["results"][0]
    assert (row["yours"], row["commission"], row["buyer_fee"]) == ("100.00", "0.00", "10.00")
    assert shop.get(reverse("seller-session-me")).json()["seller"]["buyer_fee_percent"] == 10
    assert shop.get(reverse("seller-payouts")).json()["buyer_fee_percent"] == 10


@pytest.mark.django_db
def test_a_split_payment_gives_fliiptech_only_the_fee(client, world, calls, texts, buyer_pays):
    bag = product(world["ama"], "Bag", price="100.00")
    verify_phone(client)
    client.post(
        reverse("product-order-create", args=[bag.pk]),
        {"phone": BUYER, "name": "Esi", "fulfilment": "pickup"},
        content_type=JSON,
    )

    init = next(payload for _, path, payload, _ in calls if path == "/transaction/initialize")
    assert init["amount"] == 11000
    assert init["subaccount"] == world["ama"].paystack_subaccount
    assert init["transaction_charge"] == 1000


@pytest.mark.django_db
def test_pay_on_collection_takes_the_fee_online(client, world, buyer_pays):
    seller = world["ama"]
    seller.collect_deposit_percent = 20
    seller.save()
    kit = product(seller, "Toolbox", price="200.00")

    priced = price(client, seller, [{"product": kit.pk, "quantity": 1}], pay_at_collection=True)
    # GH₵40 holds it, plus the GH₵20 fee; the GH₵160 cash is the seller's.
    assert priced["pay_now"] == "60.00"
    assert priced["balance"] == "160.00"
    assert priced["fee"] == "20.00"


@pytest.mark.django_db
def test_nothing_changes_while_the_seller_pays(client, world, calls, texts, held, settings):
    settings.MARKETPLACE_COMMISSION_PERCENT = 5
    order = paid_held_order(client, world, calls)

    card = client.get(reverse("product-detail", args=[order.product_id])).json()
    assert card["price"] == "100.00" and card["protection"] is None
    assert order.amount_pesewas == 10000
    assert order.buyer_fee_pesewas == 0
    assert order.online_share_pesewas == 9500


@pytest.mark.django_db
def test_a_seller_paid_directly_shows_their_own_price(client, world, buyer_pays):
    seller = world["kofi"]
    seller.paystack_subaccount = seller.paystack_recipient = ""
    seller.save()
    shirt = product(seller, "Shirt", price="50.00")

    card = client.get(reverse("product-detail", args=[shirt.pk])).json()
    assert card["price"] == "50.00" and card["protection"] is None


@pytest.mark.django_db
def test_an_old_order_keeps_its_seller_commission(client, world, calls, texts, held, settings):
    settings.MARKETPLACE_COMMISSION_PERCENT = 5
    order = paid_held_order(client, world, calls)
    # Switching to buyer protection later does not touch what was agreed.
    settings.MARKETPLACE_FEE_PAYER = "buyer"
    settings.MARKETPLACE_COMMISSION_PERCENT = 10

    client.post(reverse("order-received", args=[order.reference]))
    [sent] = transfers(calls)
    assert sent["amount"] == 9500
    assert Order.objects.get(pk=order.pk).seller_commission_pesewas == 500
