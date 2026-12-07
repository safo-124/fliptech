"""The glass back office: the Today page's graphs (core/today_charts.py), its
to-do ring, and Django's messages shown as pop-ups (base_site.html)."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone

from accounts.tests.test_accounts import shop  # noqa: F401
from core import today_charts
from core.tests.test_money import paid_order
from marketplace.models import Order


@pytest.mark.django_db
def test_sales_line_adds_up_each_day_and_ends_on_today(shop):  # noqa: F811
    seller, product = shop
    now = timezone.now()
    paid_order(seller, product, reference="fo-a", amount_pesewas=20000, paid_at=now)
    paid_order(seller, product, reference="fo-b", amount_pesewas=10000, paid_at=now)
    paid_order(
        seller, product, reference="fo-c", amount_pesewas=5000, paid_at=now - timedelta(days=3)
    )
    paid_order(
        seller, product, reference="fo-old", amount_pesewas=99900, paid_at=now - timedelta(days=30)
    )

    sales = today_charts.sales(now)

    assert sales["total"] == "GH₵350" and sales["orders"] == 3
    assert sales["today"] == "GH₵300"
    points = [tuple(map(float, p.split(","))) for p in sales["line"].split()]
    assert len(points) == 14
    # Today is the highest day, so the line ends at the top of the chart.
    assert points[-1] == (600.0, float(today_charts.PAD_TOP))
    assert points[0][1] == float(today_charts.HEIGHT - today_charts.PAD_BOTTOM)


@pytest.mark.django_db
def test_payout_bars_count_only_money_sent_this_week(shop):  # noqa: F811
    seller, product = shop
    now = timezone.now()
    paid_order(seller, product, reference="fo-sent", payout=Order.Payout.RELEASED, released_at=now)
    paid_order(
        seller,
        product,
        reference="fo-long-ago",
        payout=Order.Payout.RELEASED,
        released_at=now - timedelta(days=20),
    )

    found = today_charts.payouts(now)

    assert len(found["bars"]) == 7
    assert found["bars"][-1]["today"] and found["bars"][-1]["height"] == 100
    assert [bar["height"] for bar in found["bars"][:-1]] == [0] * 6
    assert not found["empty"]


@pytest.mark.django_db
def test_today_shows_graphs_only_to_staff_who_can_see_orders(client, django_user_model):
    boss = django_user_model.objects.create_superuser("boss", password="pw")
    client.force_login(boss)
    response = client.get(reverse("admin:index"))
    assert set(response.context["charts"]) == {"sales", "payouts"}
    assert "Sales, last 14 days" in response.content.decode()
    assert [arc["label"] for arc in response.context["today"]["tones"]] == [
        "Urgent",
        "Soon",
        "When you can",
    ]

    clerk = django_user_model.objects.create_user("clerk", password="pw", is_staff=True)
    clerk.user_permissions.add(
        Permission.objects.get(content_type__app_label="enquiries", codename="view_enquiry")
    )
    client.force_login(clerk)
    response = client.get(reverse("admin:index"))
    assert "charts" not in response.context
    assert "Sales, last 14 days" not in response.content.decode()


@pytest.mark.django_db
def test_messages_show_as_pop_ups_not_bars(client, django_user_model, shop):  # noqa: F811
    seller, product = shop
    order = paid_order(
        seller, product, reference="fo-pop", payout=Order.Payout.FAILED, transfer_note="Bad."
    )
    client.force_login(django_user_model.objects.create_superuser("boss", password="pw"))

    response = client.post(reverse("admin:payouts"), {"order": order.pk}, follow=True)

    page = response.content.decode()
    assert 'class="bo-toasts"' in page
    assert 'class="bo-toast error"' in page and 'role="alert"' in page
    assert "Still not sent:" in page and ".." not in page.split("Still not sent:")[1][:120]
    assert 'class="messagelist"' not in page
    assert "admin_toasts.js" in page and "admin_glass.css" in page
    assert "admin_lists.js" in page
