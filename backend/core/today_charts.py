"""The graphs on the Today page, as plain columns worked out here.

Worked out on the server rather than by a chart library in the browser: the
back office is used on prepaid data, and these are two small pictures.

    sales   - money paid on the site per day for the last 14 days
    payouts - money transferred to sellers per day for the last 7 days

Both are columns, one per day, measured against a round top value ("GH₵500",
"GH₵2,000") so the guide lines read as plain amounts. Each column carries its
own date, amount and (for sales) number of orders for the hover label.

Only staff who can see orders get them (the caller checks).
"""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone


def _cedis(pesewas):
    value = Decimal(pesewas or 0) / 100
    return f"GH₵{value:,.0f}" if value >= 100 else f"GH₵{value:,.2f}"


def _days(count, now):
    today = timezone.localtime(now).date()
    return [today - timedelta(days=offset) for offset in range(count - 1, -1, -1)]


def nice_top(pesewas):
    """The smallest round amount (1, 2, 2.5, 3, 4, 5, 6 or 8 times a power of ten, in
    whole cedis) at or above the biggest day."""
    cedis = Decimal(pesewas or 0) / 100
    if cedis <= 0:
        return 100
    step = Decimal(1)
    while True:
        for factor in (1, 2, Decimal("2.5"), 3, 4, 5, 6, 8):
            if cedis <= step * factor:
                return int(step * factor * 100)
        step *= 10


def _columns(dates, values, today):
    top = nice_top(max(values))
    columns = [
        {
            "day": day,
            "amount": _cedis(value),
            "height": round(100 * value / top, 1) if value else 0,
            "today": day == today,
        }
        for day, value in zip(dates, values, strict=True)
    ]
    ticks = [{"label": _cedis(top * share // 2), "at": share * 50} for share in (2, 1)]
    return columns, ticks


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
    columns, ticks = _columns(dates, money, dates[-1])
    for column, count in zip(columns, orders, strict=True):
        column["orders"] = count
    return {
        "total": _cedis(sum(money)),
        "orders": sum(orders),
        "today": _cedis(money[-1]),
        "change": change,
        "columns": columns,
        "ticks": ticks,
        "empty": not any(money),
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
    columns, ticks = _columns(dates, list(sent.values()), dates[-1])
    return {
        "columns": columns,
        "ticks": ticks,
        "total": _cedis(sum(sent.values())),
        "empty": not any(sent.values()),
    }
