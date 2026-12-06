"""The graphs on the Today page, drawn as plain SVG coordinates.

Worked out here rather than by a chart library in the browser: the back
office is used on prepaid data, and these are three small pictures.

    sales   - money paid on the site per day for the last 14 days, as a line,
              with the number of orders per day as a second, dashed line
    payouts - money transferred to sellers per day for the last 7 days, as bars

Only staff who can see orders get them (the caller checks).
"""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

WIDTH, HEIGHT = 600, 180
PAD_TOP, PAD_BOTTOM = 12, 8


def _cedis(pesewas):
    value = Decimal(pesewas or 0) / 100
    return f"GH₵{value:,.0f}" if value >= 100 else f"GH₵{value:,.2f}"


def _days(count, now):
    today = timezone.localtime(now).date()
    return [today - timedelta(days=offset) for offset in range(count - 1, -1, -1)]


def _points(values):
    """SVG points for a line across the chart, the highest value near the top."""
    top = max(values) or 1
    step = WIDTH / max(len(values) - 1, 1)
    usable = HEIGHT - PAD_TOP - PAD_BOTTOM
    return [
        (round(index * step, 1), round(HEIGHT - PAD_BOTTOM - usable * value / top, 1))
        for index, value in enumerate(values)
    ]


def _line(points):
    return " ".join(f"{x},{y}" for x, y in points)


def _area(points):
    return (
        f"M{points[0][0]},{HEIGHT} "
        + " ".join(f"L{x},{y}" for x, y in points)
        + (f" L{points[-1][0]},{HEIGHT} Z")
    )


def sales(now=None, days=14):
    from marketplace.models import Order, PaymentStatus

    now = now or timezone.now()
    dates = _days(days, now)
    rows = (
        Order.objects.filter(status=PaymentStatus.PAID, paid_at__date__gte=dates[0])
        .exclude(plan=Order.Plan.DIRECT)
        .annotate(day=TruncDate("paid_at", tzinfo=timezone.get_current_timezone()))
        .values("day")
        .annotate(total=Sum("amount_pesewas"), orders=Count("id"))
    )
    by_day = {row["day"]: row for row in rows}
    money = [(by_day.get(day) or {}).get("total") or 0 for day in dates]
    orders = [(by_day.get(day) or {}).get("orders") or 0 for day in dates]
    half = days // 2
    before, after = sum(money[:half]), sum(money[half:])
    change = round((after - before) * 100 / before) if before else None
    money_points = _points(money)
    return {
        "total": _cedis(sum(money)),
        "orders": sum(orders),
        "today": _cedis(money[-1]),
        "change": change,
        "line": _line(money_points),
        "area": _area(money_points),
        "orders_line": _line(_points(orders)),
        "last": {"x": money_points[-1][0], "y": money_points[-1][1]},
        "labels": [dates[0], dates[half], dates[-1]],
        "empty": not any(money),
        "width": WIDTH,
        "height": HEIGHT,
    }


def payouts(now=None, days=7):
    from marketplace.models import Order

    now = now or timezone.now()
    dates = _days(days, now)
    sent = dict.fromkeys(dates, 0)
    released = Order.objects.filter(payout=Order.Payout.RELEASED, released_at__date__gte=dates[0])
    for order in released:
        day = timezone.localtime(order.released_at).date()
        if day in sent:
            sent[day] += order.online_share_pesewas
    top = max(sent.values()) or 1
    bars = [
        {
            "day": day,
            "amount": _cedis(sent[day]),
            "height": max(round(100 * sent[day] / top), 3 if sent[day] else 0),
            "today": day == dates[-1],
        }
        for day in dates
    ]
    return {"bars": bars, "total": _cedis(sum(sent.values())), "empty": not any(sent.values())}
