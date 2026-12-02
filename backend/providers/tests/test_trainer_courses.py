"""A trainer's many courses ("Your courses"): add, change, copy, pause, and
several start dates each. The sign-up wizard keeps working on the first."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog.models import Intake, Programme
from providers.models import Provider
from providers.tests.test_trainer_api import (  # noqa: F401
    authenticated_csrf,
    catalogue,
    csrf_client,
    login_trainer,
    profile_payload,
)

JSON = "application/json"


def day(n):
    return (timezone.localdate() + timedelta(days=n)).isoformat()


@pytest.fixture
def trainer(csrf_client, monkeypatch, catalogue):  # noqa: F811
    login_trainer(csrf_client, monkeypatch)
    headers = authenticated_csrf(csrf_client)
    saved = csrf_client.put(
        reverse("trainer-profile"), profile_payload(catalogue), content_type=JSON, **headers
    )
    assert saved.status_code == 200, saved.content
    Provider.objects.update(status=Provider.Status.PUBLISHED)
    return csrf_client, headers, catalogue


def course(cat, **extra):  # noqa: F811
    return {
        "trade_id": cat["trade"].pk,
        "title": "Welding evening class",
        "fee": "900.00",
        "duration_weeks": 24,
        "weekly_schedule": "Mon to Thu, 5pm to 8pm",
        "capacity": 10,
        "dates": [day(40), day(10)],
        **extra,
    }


@pytest.mark.django_db
def test_add_a_second_course_with_several_start_dates(trainer):
    client, headers, cat = trainer

    added = client.post(reverse("trainer-courses"), course(cat), content_type=JSON, **headers)

    assert added.status_code == 201, added.content
    body = added.json()
    assert body["is_active"] is True and body["needs_date"] is False
    assert [d["start_date"] for d in body["dates"]] == [day(10), day(40)]
    assert all(d["places_remaining"] == 10 for d in body["dates"])
    listed = client.get(reverse("trainer-courses")).json()["results"]
    assert [c["title"] for c in listed] == ["Practical arc welding", "Welding evening class"]

    # The public page lists both.
    provider = Provider.objects.get()
    page = client.get(reverse("provider-by-slug", args=[provider.area.slug, provider.slug]))
    assert {p["title"] for p in page.json()["programmes"]} == {
        "Practical arc welding",
        "Welding evening class",
    }


@pytest.mark.django_db
def test_changing_dates_keeps_booked_places_and_drops_removed_dates(trainer):
    client, headers, cat = trainer
    made = client.post(reverse("trainer-courses"), course(cat), content_type=JSON, **headers)
    pk = made.json()["id"]
    Intake.objects.filter(programme_id=pk, start_date=day(10)).update(places_remaining=4)

    changed = client.put(
        reverse("trainer-course-detail", args=[pk]),
        course(cat, dates=[day(10), day(70)], fee="950.00"),
        content_type=JSON,
        **headers,
    )

    assert changed.status_code == 200, changed.content
    dates = {d["start_date"]: d["places_remaining"] for d in changed.json()["dates"]}
    assert dates == {day(10): 4, day(70): 10}
    assert changed.json()["fee"] == "950.00"


@pytest.mark.django_db
def test_past_dates_are_refused(trainer):
    client, headers, cat = trainer

    refused = client.post(
        reverse("trainer-courses"), course(cat, dates=[day(-1)]), content_type=JSON, **headers
    )

    assert refused.status_code == 400
    assert "dates" in refused.json()


@pytest.mark.django_db
def test_copy_is_paused_and_pause_hides_but_not_the_last(trainer):
    client, headers, cat = trainer
    first = Programme.objects.get()

    # The only course on show cannot be paused.
    alone = client.patch(
        reverse("trainer-course-detail", args=[first.pk]),
        {"is_active": False},
        content_type=JSON,
        **headers,
    )
    assert alone.status_code == 409 and alone.json()["code"] == "last_course"

    copy = client.post(reverse("trainer-course-copy", args=[first.pk]), **headers)
    assert copy.status_code == 201, copy.content
    assert copy.json()["is_active"] is False and copy.json()["dates"] == []
    assert copy.json()["title"].endswith("(copy)")

    shown = client.patch(
        reverse("trainer-course-detail", args=[copy.json()["id"]]),
        {"is_active": True},
        content_type=JSON,
        **headers,
    )
    assert shown.json()["is_active"] is True
    paused = client.patch(
        reverse("trainer-course-detail", args=[first.pk]),
        {"is_active": False},
        content_type=JSON,
        **headers,
    )
    assert paused.status_code == 200 and paused.json()["is_active"] is False


@pytest.mark.django_db
def test_the_wizard_still_edits_its_course_when_there_are_others(trainer):
    """Two courses used to lock the trainer out ("needs staff help")."""
    client, headers, cat = trainer
    client.post(reverse("trainer-courses"), course(cat), content_type=JSON, **headers)
    payload = profile_payload(cat)
    payload["programme"]["fee"] = "1300.00"

    saved = client.put(reverse("trainer-profile"), payload, content_type=JSON, **headers)

    assert saved.status_code == 200, saved.content
    profile = saved.json()["profile"]
    assert profile["programme"]["title"] == "Practical arc welding"
    assert profile["programme"]["fee"] == "1300.00"
    assert profile["course_count"] == 2
    assert Programme.objects.get(title="Welding evening class").fee == 900


@pytest.mark.django_db
def test_another_trainers_course_is_not_found(trainer, django_user_model):
    client, headers, cat = trainer
    other = Provider.objects.create(
        name="Elsewhere",
        slug="elsewhere",
        area=cat["area"],
        location=Provider.objects.get().location,
        contact_phone="+233240000009",
    )
    theirs = Programme.objects.create(
        provider=other, trade=cat["trade"], title="Theirs", fee=1, duration_weeks=1
    )

    response = client.put(
        reverse("trainer-course-detail", args=[theirs.pk]),
        course(cat),
        content_type=JSON,
        **headers,
    )

    assert response.status_code == 404
