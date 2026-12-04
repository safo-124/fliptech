# ruff: noqa: F811 - pytest fixtures imported from test_trust are re-used as arguments.
"""Orders as cards in a shop chat (marketplace/chat_orders.py): each side
sees where the order and its money stand, with only its own next step, and
the buttons do exactly what the order pages do."""

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomerAccount
from marketplace.models import Conversation, Order
from marketplace.tests.test_trust import (  # noqa: F401
    BUYER,
    JSON,
    calls,
    held,
    paid_held_order,
    paystack_on,
    texts,
    transfers,
    world,
)


def signed_in(user):
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def chat_with_order(client, world, calls, texts, held, django_user_model):
    order = paid_held_order(client, world, calls, name="Chair")
    seller = world["ama"]
    seller.payout_bank_name = "MTN Mobile Money"
    seller.payout_account_last4 = "1234"
    seller.save(update_fields=["payout_bank_name", "payout_account_last4"])
    # Paying with a verified phone made the buyer's account.
    buyer = CustomerAccount.objects.get(phone=BUYER)
    chat = Conversation.objects.create(seller=seller, buyer=buyer)
    return {
        "order": order,
        "chat": chat,
        "buyer": signed_in(buyer.user),
        "seller": signed_in(seller.user),
    }


def card(client, url):
    [order] = client.get(url).json()["orders"]
    return order


@pytest.mark.django_db
def test_each_side_sees_the_order_and_only_its_own_next_step(chat_with_order, calls, texts):
    chat, order = chat_with_order["chat"], chat_with_order["order"]
    buyer_url = reverse("account-chat", args=[chat.pk])
    seller_url = reverse("inbox-chat", args=[chat.pk])

    mine = card(chat_with_order["buyer"], buyer_url)
    assert mine["reference"] == order.reference
    assert mine["product"] == "Chair" and mine["paid"] == "100.00"
    assert mine["status"] == "handover" and mine["held"] is True
    # Nothing to confirm before the seller says it was handed over.
    assert mine["can"] == {"received": False, "problem": True, "handover": False}
    assert "yours" not in mine and "commission" not in mine

    theirs = card(chat_with_order["seller"], seller_url)
    assert theirs["can"] == {"received": False, "problem": False, "handover": True}
    assert theirs["yours"] == "95.00" and theirs["commission"] == "5.00"

    handed = chat_with_order["seller"].patch(
        reverse("seller-order", args=[order.reference]), {"stage": "delivered"}, content_type=JSON
    )
    assert handed.status_code == 200

    mine = card(chat_with_order["buyer"], buyer_url)
    assert mine["status"] == "with_buyer"
    assert mine["can"]["received"] is True
    assert mine["release_on"] is not None
    assert mine["to"] == {"bank": "MTN Mobile Money", "last4": "1234"}
    assert card(chat_with_order["seller"], seller_url)["can"]["handover"] is False

    # The card's button is the order page's: it pays the seller, once.
    received = chat_with_order["buyer"].post(reverse("order-received", args=[order.reference]))
    assert received.status_code == 200
    assert len(transfers(calls)) == 1
    assert card(chat_with_order["buyer"], buyer_url)["status"] == "paid"
    assert card(chat_with_order["seller"], seller_url)["status"] == "paid"


@pytest.mark.django_db
def test_a_problem_shows_on_both_cards_and_stops_the_buttons(chat_with_order, calls, texts):
    chat, order = chat_with_order["chat"], chat_with_order["order"]
    chat_with_order["buyer"].post(
        reverse("order-problem", args=[order.reference]),
        {"problem": "A leg is bent"},
        content_type=JSON,
    )

    mine = card(chat_with_order["buyer"], reverse("account-chat", args=[chat.pk]))
    theirs = card(chat_with_order["seller"], reverse("inbox-chat", args=[chat.pk]))
    assert mine["status"] == theirs["status"] == "problem"
    assert not any(mine["can"].values()) and not any(theirs["can"].values())
    assert transfers(calls) == []


@pytest.mark.django_db
def test_only_this_buyers_paid_orders_with_this_shop_show(
    chat_with_order, world, django_user_model
):
    chat, order = chat_with_order["chat"], chat_with_order["order"]
    # Another shop's order from the same buyer, and an unpaid one here.
    unpaid = Order.objects.get(pk=order.pk)
    unpaid.pk = None
    unpaid.reference = "fo-unpaid"
    unpaid.status = "pending"
    unpaid.save()
    elsewhere = Order.objects.get(pk=order.pk)
    elsewhere.pk = None
    elsewhere.reference = "fo-elsewhere"
    elsewhere.seller = world["kofi"]
    elsewhere.save()
    stranger = CustomerAccount.objects.create(
        user=django_user_model.objects.create_user("buyer-yaw"),
        phone="+233201119999",
        phone_verified_at=timezone.now(),
    )
    other_chat = Conversation.objects.create(seller=world["ama"], buyer=stranger)

    refs = [
        o["reference"]
        for o in chat_with_order["buyer"]
        .get(reverse("account-chat", args=[chat.pk]))
        .json()["orders"]
    ]
    assert refs == [order.reference]
    assert (
        signed_in(stranger.user).get(reverse("account-chat", args=[other_chat.pk])).json()["orders"]
        == []
    )
