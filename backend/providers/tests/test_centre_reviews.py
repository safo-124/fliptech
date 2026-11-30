"""Reviews of training centres: who may write one, what the page and the
cards show, the centre's reply and report, and the invitation a week on."""

from datetime import timedelta

import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse
from django.utils import timezone

from accounts.tests.test_accounts import JSON, PHONE, codes, sign_in  # noqa: F401
from appsupport.models import Notice
from enquiries.models import Enquiry
from geography.models import Area, Region
from providers import centre_reviews
from providers.models import CentreReview, Provider

ACCRA = Point(-0.1870, 5.6037, srid=4326)


@pytest.fixture
def centre(db):
    region = Region.objects.create(name="Greater Accra", slug="greater-accra")
    area = Area.objects.create(region=region, name="Accra", slug="accra", centroid=ACCRA)
    return Provider.objects.create(
        name="Accra Welding Works",
        slug="accra-welding-works",
        area=area,
        location=ACCRA,
        contact_phone="+233241234567",
        status=Provider.Status.PUBLISHED,
    )


def enquired(centre, days_ago, phone=PHONE, name="Kwame Asante"):
    enquiry = Enquiry.objects.create(
        provider=centre, trainee_phone=phone, trainee_name=name, state=Enquiry.State.SENT
    )
    Enquiry.objects.filter(pk=enquiry.pk).update(
        created_at=timezone.now() - timedelta(days=days_ago)
    )
    return enquiry


def review(client, centre, **data):
    return client.post(
        reverse("centre-reviews", args=[centre.pk]),
        {"rating": 5, "praise": ["teacher", "hands_on", "nonsense"], "body": "Real cars.", **data},
        content_type=JSON,
    )


@pytest.mark.django_db
def test_somebody_who_enquired_a_week_ago_can_review(client, codes, centre):  # noqa: F811
    enquired(centre, days_ago=8)
    sign_in(client, name="Kwame Asante")

    response = review(client, centre)

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["review"]["name"] == "Kwame A."
    assert [p["key"] for p in body["review"]["praise"]] == ["teacher", "hands_on"]
    assert body["review"]["via_fliiptech"] is True
    assert body["summary"]["average"] == 5 and body["summary"]["count"] == 1

    # Writing again changes the one review.
    again = review(client, centre, rating=3, body="Busy on Saturdays.")
    assert again.status_code == 200
    assert CentreReview.objects.get().rating == 3


@pytest.mark.django_db
@pytest.mark.parametrize(
    "days_ago, signed_in, code",
    [(None, True, "no_enquiry"), (2, True, "too_soon"), (8, False, "sign_in")],
)
def test_who_cannot_review(client, codes, centre, days_ago, signed_in, code):  # noqa: F811
    if days_ago is not None:
        enquired(centre, days_ago=days_ago)
    if signed_in:
        sign_in(client)

    response = review(client, centre)

    assert response.status_code == 403
    assert response.json()["code"] == code
    assert not CentreReview.objects.exists()
    page = client.get(reverse("centre-reviews", args=[centre.pk])).json()
    assert page["may_review"] is False and page["reason"] == code


@pytest.mark.django_db
def test_rating_on_cards_and_best_rated_sort(client, codes, centre, django_user_model):  # noqa: F811
    other = Provider.objects.create(
        name="Madina Fashion School",
        slug="madina-fashion",
        area=centre.area,
        location=ACCRA,
        contact_phone="+233241234568",
        status=Provider.Status.PUBLISHED,
    )
    for n, (provider, stars) in enumerate([(centre, 4), (centre, 5), (other, 3)]):
        CentreReview.objects.create(
            provider=provider,
            author=django_user_model.objects.create_user(f"t{n}"),
            name="A trainee",
            rating=stars,
        )
    CentreReview.objects.create(
        provider=other,
        author=django_user_model.objects.create_user("hidden"),
        name="Spam",
        rating=5,
        is_hidden=True,
    )

    ordered = centre_reviews.with_rating(Provider.objects.all())
    from providers.views import sort_providers

    names = [p.name for p in sort_providers(ordered, {"sort": "rated"})]
    assert names == ["Accra Welding Works", "Madina Fashion School"]
    assert centre_reviews.card_rating(ordered.get(pk=centre.pk)) == {"average": 4.5, "count": 2}
    # A hidden review counts for nothing.
    assert centre_reviews.card_rating(ordered.get(pk=other.pk)) == {"average": 3.0, "count": 1}

    page = client.get(reverse("centre-reviews", args=[centre.pk])).json()
    assert page["summary"]["spread"]["5"] == 1 and len(page["results"]) == 2


@pytest.mark.django_db
def test_invited_once_a_week_after_enquiring_by_app_and_email_only(centre, monkeypatch):
    texts = []
    monkeypatch.setattr("appsupport.notify.send_sms", lambda *a, **k: texts.append(a))
    enquired(centre, days_ago=7.2)
    enquired(centre, days_ago=7.5)  # The same person twice: asked once.
    enquired(centre, days_ago=3, phone="+233201112222")  # Not yet.

    assert centre_reviews.invite_reviews() == 1
    notice = Notice.objects.get()
    assert "Accra Welding Works" in notice.body and notice.link.endswith("#reviews")
    assert texts == []
