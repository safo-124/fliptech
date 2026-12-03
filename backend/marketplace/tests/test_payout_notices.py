# ruff: noqa: F811 - pytest fixtures imported from test_trust are re-used as arguments.
"""Where a held payment's money is: the seller told at each step, staff told
of stuck payouts each morning, the back office's Payouts page, and the
seller's "Your money" list (marketplace/payout_notices.py)."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from appsupport.models import Notice
from marketplace import payout_notices
from marketplace.models import Order
from marketplace.tests.test_trust import (  # noqa: F401
    JSON,
    as_seller,
    calls,
    held,
    paid_held_order,
    paystack_on,
    texts,
    transfers,
    webhook,
    world,
)


@pytest.fixture
def mailbox(monkeypatch):
    sent = []
    monkeypatch.setattr(
        payout_notices, "send_email", lambda to, subject, body: sent.append((to, subject, body))
    )
    return sent


def told(seller):
    return [n.body for n in Notice.objects.filter(phone=str(seller.phone)).order_by("pk")]


@pytest.fixture
def momo(world):
    ama = world["ama"]
    ama.payout_bank_name = "MTN Mobile Money"
    ama.payout_account_last4 = "4567"
    ama.save()
    return ama


@pytest.mark.django_db(transaction=True)
def test_the_seller_hears_when_money_is_held_sent_and_arrived(
    client, world, calls, texts, held, momo
):
    calls.answers["/transfer"] = {"status": "pending"}
    order = paid_held_order(client, world, calls)
    from django.test import Client

    # The seller on a browser of their own: `client` stays the buyer's.
    as_seller(Client(), momo).patch(
        reverse("seller-order", args=[order.reference]), {"stage": "delivered"}, content_type=JSON
    )
    client.post(reverse("order-received", args=[order.reference]))
    order.refresh_from_db()
    webhook(client, {"event": "transfer.success", "data": {"reference": order.transfer_reference}})

    said = " | ".join(told(momo))
    assert "money held for order" in said and "or sooner when the buyer confirms" in said
    assert "GH₵95 is on its way to your MTN Mobile Money ••4567" in said
    assert "GH₵100 less GH₵5 commission" in said
    assert "GH₵95 has arrived in your MTN Mobile Money ••4567" in said


@pytest.mark.django_db(transaction=True)
def test_a_failed_payout_is_told_once_and_staff_hear_each_morning(
    client, world, calls, texts, held, momo, mailbox, settings
):
    settings.STAFF_ALERT_EMAILS = ["finance@example.com"]
    calls.answers["/transfer"] = {"status": "otp"}
    order = paid_held_order(client, world, calls)
    client.post(reverse("order-received", args=[order.reference]))

    call_command("marketplace_daily", stdout=StringIO(), stderr=StringIO())
    call_command("marketplace_daily", stdout=StringIO(), stderr=StringIO())

    failures = [body for body in told(momo) if "could not send" in body]
    assert len(failures) == 1  # Not again on each morning's retry.
    assert "delay on our side" in failures[0]  # An OTP is Fliiptech's to fix.
    assert len(mailbox) == 2  # One email each morning while it is stuck.
    to, subject, body = mailbox[0]
    assert to == "finance@example.com" and "1 payout is stuck" in subject
    assert "Ama Crafts: GH₵95" in body and "OTP" in body and "/back-office/payouts/" in body

    # Fixed: no email the next morning.
    calls.answers["/transfer"] = {"status": "success"}
    call_command("marketplace_daily", stdout=StringIO(), stderr=StringIO())
    assert len(mailbox) == 2
    assert Order.objects.get(pk=order.pk).payout == Order.Payout.RELEASED


@pytest.mark.django_db(transaction=True)
def test_an_account_problem_asks_the_seller_to_check_their_account(
    client, world, calls, texts, held, momo
):
    from courses import paystack as gateway

    def refuse(payload):
        raise gateway.PaystackError("Recipient account is invalid")

    calls.answers["/transfer"] = refuse
    order = paid_held_order(client, world, calls)
    client.post(reverse("order-received", args=[order.reference]))

    [failure] = [body for body in told(momo) if "could not send" in body]
    assert "Check your payout account" in failure


@pytest.mark.django_db
def test_the_back_office_lists_stuck_payouts_and_tries_again(
    client, world, calls, texts, held, momo, admin_client
):
    calls.answers["/transfer"] = {"status": "otp"}
    order = paid_held_order(client, world, calls)
    client.post(reverse("order-received", args=[order.reference]))
    page = reverse("admin:payouts")

    listed = admin_client.get(page, {"tab": "stuck"})
    calls.answers["/transfer"] = {"status": "success"}
    tried = admin_client.post(page + "?tab=stuck", {"order": order.pk}, follow=True)

    assert listed.status_code == 200
    assert order.reference in listed.content.decode() and "OTP" in listed.content.decode()
    assert "Sent to Ama Crafts" in tried.content.decode()
    assert Order.objects.get(pk=order.pk).payout == Order.Payout.RELEASED
    assert len(transfers(calls)) == 2
    money = admin_client.get(reverse("admin:money")).content.decode()
    assert "Payouts to sellers that could not be sent" in money


@pytest.mark.django_db
def test_your_money_says_where_each_orders_money_is(client, world, calls, texts, held, momo):
    calls.answers["/transfer"] = {"status": "otp"}
    stuck = paid_held_order(client, world, calls)
    client.post(reverse("order-received", args=[stuck.reference]))
    waiting = paid_held_order(client, world, calls, name="Stool")
    Order.objects.filter(pk=waiting.pk).update(
        stage=Order.Stage.DELIVERED, delivered_at=timezone.now() - timedelta(days=1)
    )

    body = as_seller(client, momo).get(reverse("seller-payouts")).json()

    rows = {row["reference"]: row for row in body["results"]}
    assert rows[stuck.reference]["status"] == "failed" and rows[stuck.reference]["fix"] == ""
    assert rows[waiting.reference]["status"] == "held"
    assert rows[waiting.reference]["gross"] == "100.00"
    assert rows[waiting.reference]["commission"] == "5.00"
    assert body["account"] == {"bank": "MTN Mobile Money", "last4": "4567"}
    assert body["month"] == {
        "sold": "200.00",
        "commission": "10.00",
        "paid_out": "0.00",
        "to_come": "190.00",
    }


@pytest.mark.django_db
def test_a_transfer_event_without_a_reference_pays_nobody(client, world, calls, texts, held):
    order = paid_held_order(client, world, calls)

    webhook(client, {"event": "transfer.success", "data": {"reference": ""}})

    assert Order.objects.get(pk=order.pk).payout == Order.Payout.HELD
