# ruff: noqa: F811
"""The back office's Today page (core/today.py) and its menu by job
(core/back_office_menu.py): what needs a person, each line linking to
exactly what it counted, and only what this member of staff may open."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from core.tests.test_sidebar import ACCRA, area, make  # noqa: F401
from enquiries.models import Enquiry
from providers.models import Provider


def lines(response):
    return {
        line["key"]: line
        for group in response.context["today"]["groups"]
        for line in group["lines"]
    }


def menu(response):
    return {
        item["label"]: item
        for group in response.context["back_office"]["menu"]
        for item in group["items"]
    }


@pytest.mark.django_db
def test_today_lists_the_work_and_each_line_opens_exactly_it(client, area, django_user_model):
    client.force_login(django_user_model.objects.create_superuser("boss", password="pw"))
    make(area, "pending-one", Provider.Status.PENDING_APPROVAL)
    make(area, "pending-two", Provider.Status.PENDING_APPROVAL)

    response = client.get(reverse("admin:index"))
    found = lines(response)

    waiting = found["awaiting_approval"]
    assert waiting["label"] == "Workshops waiting for approval"
    assert waiting["count"] == 2 and waiting["button"] == "Review"
    assert client.get(waiting["url"]).context["cl"].result_count == 2
    page = response.content.decode()
    assert "Workshops waiting for approval" in page and "To do" in page
    # Clear queues are said to be clear rather than listed with a nought.
    assert "buyers who reported a problem" in " ".join(response.context["today"]["clear"]).lower()
    # The charts moved to Reports, a link away.
    assert reverse("admin:reports") in page
    assert client.get(reverse("admin:reports")).context["panel"]["pipeline"]["pending"] == 2


@pytest.mark.django_db
def test_today_and_the_menu_offer_only_what_this_person_may_open(client, area, django_user_model):
    provider = make(area, "published-one", Provider.Status.PUBLISHED)
    Enquiry.objects.create(
        provider=provider, programme=None, trainee_phone="+233241234567", state=Enquiry.State.FAILED
    )
    user = django_user_model.objects.create_user("enquiries", password="pw", is_staff=True)
    user.user_permissions.add(
        Permission.objects.get(content_type__app_label="enquiries", codename="view_enquiry")
    )
    client.force_login(user)

    response = client.get(reverse("admin:index"))

    assert set(lines(response)) == {"delivery_failed"}
    assert set(menu(response)) == {"Enquiries"}
    assert menu(response)["Enquiries"]["count"] == 1
    assert [n["label"] for n in response.context["today"]["numbers"]] == ["Enquiries, 30 days"]
    page = response.content.decode()
    assert reverse("admin:providers_provider_changelist") not in page
    assert reverse("admin:money") not in page


@pytest.mark.django_db
def test_the_menu_groups_tables_by_job_and_keeps_every_table_reachable(
    client, area, django_user_model
):
    client.force_login(django_user_model.objects.create_superuser("boss", password="pw"))

    response = client.get(reverse("admin:marketplace_order_changelist"))

    groups = [group["title"] for group in response.context["back_office"]["menu"]]
    assert groups == ["Training", "Marketplace", "Money", "People"]
    assert menu(response)["Orders"]["active"] is True
    page = response.content.decode()
    # Every table is still there, under "All tables & settings", closed
    # because the page open is already in the menu.
    assert "All tables & settings" in page
    assert reverse("admin:axes_accesslog_changelist") in page
    assert response.context["back_office"]["menu_off_page"] is False
    # A table that is not in the menu opens that list instead.
    other = client.get(reverse("admin:geography_region_changelist"))
    assert other.context["back_office"]["menu_off_page"] is True
