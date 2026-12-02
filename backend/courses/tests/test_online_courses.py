"""Several online courses per centre (Stage 2a): existing rows are moved to
the centre's first course, trainers add and fill more, and learners keep
seeing only the first until the learner side opens the others."""

import importlib

import pytest
from django.apps import apps
from django.urls import reverse

from courses.models import CourseOffer, CourseReview, LessonProgress
from courses.tests.test_learning_more import trainer_client  # noqa: F401
from courses.tests.test_paid_courses import course, lesson  # noqa: F401
from providers.models import ProviderVideo

JSON = "application/json"


@pytest.mark.django_db
def test_existing_rows_move_to_the_centres_first_course(course):  # noqa: F811
    provider, lessons = course
    ProviderVideo.objects.update(course=None)
    assert not CourseOffer.objects.exists()

    move = importlib.import_module("courses.migrations.0007_link_rows_to_first_course")
    move.link(apps, None)
    move.link(apps, None)  # Again: changes nothing.

    offer = CourseOffer.objects.get()
    assert offer.provider == provider
    assert set(ProviderVideo.objects.values_list("course_id", flat=True)) == {offer.pk}


@pytest.mark.django_db
def test_rows_saved_without_a_course_belong_to_the_first(course):  # noqa: F811
    provider, lessons = course
    first = CourseOffer.objects.create(provider=provider)
    CourseOffer.objects.create(provider=provider, title="Second", slug="second")

    new = lesson(provider, "Another")

    assert new.course == first


@pytest.mark.django_db
def test_add_an_online_course_and_fill_it_in_the_studio(trainer_client, course):  # noqa: F811
    provider, lessons = course
    first = CourseOffer.objects.create(provider=provider, title="Braiding basics")

    made = trainer_client.post(
        reverse("trainer-online-courses"), {"title": "Wig making"}, content_type=JSON
    )

    assert made.status_code == 201, made.content
    second = CourseOffer.objects.get(pk=made.json()["id"])
    assert second.slug == "wig-making" and made.json()["is_first"] is False
    listed = trainer_client.get(reverse("trainer-courses")).json()["online"]
    assert [c["title"] for c in listed] == ["Braiding basics", "Wig making"]
    assert listed[0]["lessons"] == 3 and listed[1]["lessons"] == 0

    # Details are per course.
    trainer_client.patch(
        f"{reverse('studio-details')}?course={second.pk}",
        {"summary": "Make a wig from start to finish."},
        content_type=JSON,
    )
    second.refresh_from_db()
    first.refresh_from_db()
    assert second.summary.startswith("Make a wig") and first.summary == ""

    # A lesson moved to the second course leaves the first's list.
    moved = trainer_client.patch(
        reverse("studio-lesson", args=[lessons[2].pk]), {"course": second.pk}, content_type=JSON
    )
    assert moved.status_code == 200, moved.content
    in_second = trainer_client.get(f"{reverse('studio-lessons')}?course={second.pk}").json()
    in_first = trainer_client.get(reverse("studio-lessons")).json()
    assert [row["id"] for row in in_second["lessons"]] == [lessons[2].pk]
    assert lessons[2].pk not in [row["id"] for row in in_first["lessons"]]

    # Learners still see only the first course's lessons, for now.
    assert set(ProviderVideo.objects.shown().values_list("pk", flat=True)) == {
        lessons[0].pk,
        lessons[1].pk,
    }


@pytest.mark.django_db
def test_the_first_course_stays_on_show_and_others_pause(trainer_client, course):  # noqa: F811
    provider, _lessons = course
    first = CourseOffer.objects.create(provider=provider, title="Braiding basics")
    second = CourseOffer.objects.create(provider=provider, title="Wigs", slug="wigs")

    refused = trainer_client.patch(
        reverse("trainer-online-course", args=[first.pk]), {"is_active": False}, content_type=JSON
    )
    paused = trainer_client.patch(
        reverse("trainer-online-course", args=[second.pk]), {"is_active": False}, content_type=JSON
    )

    assert refused.status_code == 409 and refused.json()["code"] == "first_course"
    assert paused.status_code == 200 and paused.json()["is_active"] is False


@pytest.mark.django_db
def test_another_centres_course_cannot_be_used(trainer_client, course, django_user_model):  # noqa: F811
    from geography.models import Area
    from providers.models import Provider

    provider, lessons = course
    other = Provider.objects.create(
        name="Elsewhere",
        slug="elsewhere",
        area=Area.objects.get(),
        location=provider.location,
        contact_phone="+233240000999",
    )
    theirs = CourseOffer.objects.create(provider=other, title="Theirs")

    response = trainer_client.patch(
        reverse("studio-lesson", args=[lessons[0].pk]), {"course": theirs.pk}, content_type=JSON
    )
    details = trainer_client.get(f"{reverse('studio-details')}?course={theirs.pk}")

    assert response.status_code == 400
    assert details.status_code == 404
    assert CourseReview.objects.count() == 0 and LessonProgress.objects.count() == 0
