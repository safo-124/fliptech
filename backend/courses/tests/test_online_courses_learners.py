"""Several online courses per centre (Stage 2b): learners find, buy, finish
and review each one on its own page, /learn/<area>/<centre>/<course>."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from courses.models import Certificate, CourseBoost, CourseOffer, CoursePurchase, CourseReview
from courses.tests.test_learning_more import (  # noqa: F401
    learner_client,
    trainee,
    trainer_client,
    watch,
    with_length,
)
from courses.tests.test_paid_courses import as_user, calls, course, lesson  # noqa: F401
from providers.models import ProviderVideo

JSON = "application/json"
WIGS = "?course=wig-making"


@pytest.fixture
def two(course):  # noqa: F811
    """A centre with two online courses: three braiding lessons, two on wigs."""
    provider, braids = course
    first = CourseOffer.objects.create(provider=provider, title="Braiding basics")
    ProviderVideo.objects.filter(provider=provider).update(course=first)
    second = CourseOffer.objects.create(provider=provider, title="Wig making", slug="wig-making")
    wigs = [lesson(provider, "Wig cap"), lesson(provider, "Wig sewing")]
    ProviderVideo.objects.filter(pk__in=[w.pk for w in wigs]).update(course=second)
    for video in wigs:
        video.refresh_from_db()
    return provider, first, second, braids, wigs


def url(name, provider, query=""):
    return reverse(name, args=[provider.area.slug, provider.slug]) + query


def cards(client, query=""):
    return client.get(reverse("course-list") + query).json()["results"]


@pytest.mark.django_db
def test_each_online_course_is_its_own_card_and_page(client, two):
    provider, first, second, braids, wigs = two

    listed = {card["title"]: card for card in cards(client)}

    assert set(listed) == {"Braiding basics", "Wig making"}
    assert listed["Braiding basics"]["path"] == "/learn/adenta/vis-hair-studio"
    assert listed["Wig making"]["path"] == "/learn/adenta/vis-hair-studio/wig-making"
    assert listed["Wig making"]["course_slug"] == "wig-making"
    assert (listed["Braiding basics"]["lessons"], listed["Wig making"]["lessons"]) == (3, 2)

    page = client.get(url("course-detail", provider, WIGS)).json()
    assert [row["title"] for row in page["lessons"]] == ["Wig cap", "Wig sewing"]
    assert [c["title"] for c in page["other_courses"]] == ["Braiding basics"]
    own = client.get(url("course-detail", provider)).json()
    assert len(own["lessons"]) == 3
    assert client.get(url("course-detail", provider, "?course=nothing")).status_code == 404

    centre = client.get(reverse("provider-by-slug", args=[provider.area.slug, provider.slug]))
    assert [c["title"] for c in centre.json()["online_courses"]] == [
        "Braiding basics",
        "Wig making",
    ]
    assert len(centre.json()["videos"]) == 3


@pytest.mark.django_db
def test_a_paused_course_leaves_the_lists_but_keeps_its_page(client, two):
    provider, first, second, braids, wigs = two
    second.is_active = False
    second.save()

    assert [card["title"] for card in cards(client)] == ["Braiding basics"]
    page = client.get(url("course-detail", provider, WIGS))
    assert page.status_code == 200 and page.json()["details"]["for_sale"] is False


@pytest.mark.django_db
def test_buying_one_course_unlocks_only_that_one(client, two, trainee, calls):  # noqa: F811
    provider, first, second, braids, wigs = two
    first.price, first.paystack_subaccount = Decimal("100.00"), "ACCT_trainer"
    first.save()
    second.price = Decimal("60.00")  # No account of its own: the centre's.
    second.save()
    calls.answers["/transaction/initialize"] = {"authorization_url": "https://pay.example"}
    as_user(client, trainee.user)

    started = client.post(url("course-buy", provider, WIGS), {}, content_type=JSON)

    assert started.status_code == 201, started.content
    purchase = CoursePurchase.objects.get()
    assert purchase.course == second and purchase.amount_pesewas == 6000
    payload = calls[-1][2]
    assert payload["subaccount"] == "ACCT_trainer"
    assert "/learn/adenta/vis-hair-studio/wig-making?purchase=" in payload["callback_url"]

    purchase.status = CoursePurchase.Status.PAID
    purchase.save()
    assert client.get(url("course-access", provider, WIGS)).json()["owned"] is True
    assert client.get(url("course-access", provider)).json()["owned"] is False

    second.is_active = False
    second.save()
    purchase.delete()
    refused = client.post(url("course-buy", provider, WIGS), {}, content_type=JSON)
    assert refused.status_code == 409


@pytest.mark.django_db
def test_certificates_and_reviews_are_per_course(learner_client, two):  # noqa: F811
    provider, first, second, braids, wigs = two
    with_length(braids + wigs)
    for video in wigs:
        watch(learner_client, video)

    wig_certificate = learner_client.post(
        url("course-certificate", provider, WIGS), {"name": "Ama Owusu"}, content_type=JSON
    )
    not_yet = learner_client.post(
        url("course-certificate", provider), {"name": "Ama Owusu"}, content_type=JSON
    )

    assert wig_certificate.status_code == 201, wig_certificate.content
    assert wig_certificate.json()["course_name"] == "Wig making"
    assert not_yet.status_code == 409

    reviewed = learner_client.post(
        url("course-reviews", provider, WIGS), {"rating": 5, "body": "Clear"}, content_type=JSON
    )
    assert reviewed.status_code == 201, reviewed.content
    assert learner_client.get(url("course-reviews", provider)).json()["summary"]["count"] == 0
    wig_page = learner_client.get(url("course-detail", provider, WIGS)).json()
    assert wig_page["ratings"]["count"] == 1

    # The centre's other course: a second certificate and review of its own.
    for video in braids:
        watch(learner_client, video)
    learner_client.post(
        url("course-certificate", provider), {"name": "Ama Owusu"}, content_type=JSON
    )
    learner_client.post(url("course-reviews", provider), {"rating": 4}, content_type=JSON)
    assert set(Certificate.objects.values_list("course_id", flat=True)) == {first.pk, second.pk}
    assert set(CourseReview.objects.values_list("course_id", "rating")) == {
        (first.pk, 4),
        (second.pk, 5),
    }
    checked = learner_client.get(
        reverse("certificate-check", args=[Certificate.objects.get(course=second).code])
    )
    assert checked.json()["course_path"] == "/learn/adenta/vis-hair-studio/wig-making"


@pytest.mark.django_db
def test_my_courses_lists_each_course(learner_client, two):  # noqa: F811
    provider, first, second, braids, wigs = two
    with_length(braids + wigs)
    watch(learner_client, braids[0])
    watch(learner_client, wigs[0], upto=40)

    mine = learner_client.get(reverse("my-courses")).json()["results"]

    rows = {row["course"]["title"]: row for row in mine}
    assert set(rows) == {"Braiding basics", "Wig making"}
    assert (rows["Braiding basics"]["done"], rows["Braiding basics"]["total"]) == (1, 3)
    assert rows["Wig making"]["total"] == 2
    assert rows["Wig making"]["resume"]["id"] == wigs[0].pk
    assert rows["Wig making"]["course"]["path"].endswith("/wig-making")


@pytest.mark.django_db
def test_search_and_sponsored_are_per_course(client, two):
    provider, first, second, braids, wigs = two
    now = timezone.now()
    CourseBoost.objects.create(
        reference="fk-wigs",
        provider=provider,
        course=second,
        days=7,
        amount_pesewas=2000,
        status=CourseBoost.Status.PAID,
        paid_at=now,
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(days=6),
    )

    found = cards(client, "?q=sewing")
    listed = {card["title"]: card for card in cards(client, "?sort=newest")}

    assert [card["title"] for card in found] == ["Wig making"]
    assert listed["Wig making"]["sponsored"] is True
    assert listed["Braiding basics"]["sponsored"] is False
    home = client.get(reverse("courses-sponsored")).json()["results"]
    assert [card["title"] for card in home] == ["Wig making"]


@pytest.mark.django_db
def test_price_and_codes_are_set_per_course(trainer_client, client, two):  # noqa: F811
    provider, first, second, braids, wigs = two
    first.paystack_subaccount = "ACCT_trainer"
    first.save()
    in_second = f"?course={second.pk}"

    priced = trainer_client.patch(
        reverse("trainer-course") + in_second, {"price": "80"}, content_type=JSON
    )
    made = trainer_client.post(
        reverse("studio-codes") + in_second,
        {"code": "WIGS20", "percent_off": 20},
        content_type=JSON,
    )

    assert priced.status_code == 200, priced.content
    second.refresh_from_db()
    first.refresh_from_db()
    assert second.price == Decimal("80.00") and first.price is None
    assert made.status_code == 201, made.content
    assert [c["code"] for c in trainer_client.get(reverse("studio-codes")).json()["codes"]] == []
    works = client.post(url("course-code", provider, WIGS), {"code": "wigs20"}, content_type=JSON)
    assert works.status_code == 200 and works.json()["price"] == "64.00"


@pytest.mark.django_db
def test_learner_questions_are_per_course(trainer_client, learner_client, two):  # noqa: F811
    provider, first, second, braids, wigs = two
    for video, body in ((braids[0], "How tight is the braid?"), (wigs[0], "Which wig cap size?")):
        asked = learner_client.post(
            reverse("lesson-questions", args=[video.pk]), {"body": body}, content_type=JSON
        )
        assert asked.status_code == 201, asked.content

    def asked_in(query=""):
        reply = trainer_client.get(reverse("studio-questions") + query).json()
        return [q["body"] for q in reply["questions"]]

    assert asked_in() == ["How tight is the braid?"]
    assert asked_in(f"?course={second.pk}") == ["Which wig cap size?"]
    stats = trainer_client.get(reverse("studio-stats") + f"?course={second.pk}").json()
    assert stats["totals"]["unanswered"] == 1

    # A lesson moved to the other course takes its questions with it.
    ProviderVideo.objects.filter(pk=wigs[0].pk).update(course=first)
    assert sorted(asked_in()) == ["How tight is the braid?", "Which wig cap size?"]
    assert asked_in(f"?course={second.pk}") == []
