"""A school or training institute signing up, beside the person who trains alone.

The person's own steps are unchanged. A school says what kind it is, uploads at
least one registration paper, and the person signing up says they may act for
it. Staff accept a paper before the school can be published.
"""

import pytest
from django.urls import reverse

from catalog.models import Trade
from geography.models import Area, Region
from providers import id_reading
from providers.lifecycle import UncheckedInstitutionError, publish_provider
from providers.models import Business, BusinessDocument, GovernmentStatus, Provider, TrainerAccount
from providers.tests.test_owner_messages import pending  # noqa: F401  (fixture)
from providers.tests.test_trainer_api import ACCRA, authenticated_csrf, login_trainer
from providers.tests.test_trainer_id import jpeg_upload, save_profile


@pytest.fixture
def catalogue(db):
    region = Region.objects.create(name="Greater Accra", slug="greater-accra")
    area = Area.objects.create(region=region, name="Accra", slug="accra", centroid=ACCRA)
    return {"area": area, "trade": Trade.objects.create(name="Welding", slug="welding")}


SCHOOL = {
    "kind": "institution",
    "institution_kind": "private_vocational",
    "year_founded": 2009,
    "office_phone": "+233302000111",
    "office_email": "office@example.com",
    "role": "head",
    "authority_declared": True,
    "name": "Accra Technical Skills Institute",
}


def upload_document(client, kind="orc_registration", number="CS123456789"):
    return client.post(
        reverse("trainer-business-documents"),
        {"document": jpeg_upload("paper.jpg"), "kind": kind, "number": number},
        **authenticated_csrf(client),
    )


def profile(client):
    return client.get(reverse("trainer-profile")).json()


# --- Saving -------------------------------------------------------------------


@pytest.mark.django_db
def test_an_individual_keeps_the_old_sign_up(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    assert save_profile(client, catalogue).status_code == 200
    body = profile(client)
    assert body["profile"]["business"]["kind"] == "individual"
    assert not any("institution" in blocker.lower() for blocker in body["blockers"])


@pytest.mark.django_db
def test_a_school_saves_what_it_is(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    response = save_profile(client, catalogue, **SCHOOL)
    assert response.status_code == 200, response.content

    business = Provider.objects.get().business
    assert business.kind == Business.Kind.INSTITUTION
    assert business.institution_kind == "private_vocational"
    assert business.year_founded == 2009
    assert business.office_email == "office@example.com"
    assert business.name == SCHOOL["name"]
    assert TrainerAccount.objects.get().authority_declared_at is not None
    assert profile(client)["profile"]["business"]["authority_declared"] is True


@pytest.mark.django_db
def test_a_school_signs_up_with_a_school_role(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    response = save_profile(client, catalogue, **{**SCHOOL, "role": "owner"})
    assert response.status_code == 400
    assert "role" in response.json()

    # And a person alone cannot call themselves the head of a school.
    response = save_profile(client, catalogue, role="head")
    assert response.status_code == 400


@pytest.mark.django_db
def test_a_year_in_the_future_is_refused(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    response = save_profile(client, catalogue, **{**SCHOOL, "year_founded": 2999})
    assert response.status_code == 400
    assert "year_founded" in response.json()


@pytest.mark.django_db
def test_turning_back_into_an_individual_clears_the_school_details(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    assert save_profile(client, catalogue, kind="individual").status_code == 200
    business = Provider.objects.get().business
    assert business.kind == Business.Kind.INDIVIDUAL
    assert (business.institution_kind, business.year_founded, business.office_email) == (
        "",
        None,
        "",
    )


@pytest.mark.django_db
def test_the_kind_is_fixed_once_sent_for_review(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    provider = Provider.objects.get()
    Provider.objects.filter(pk=provider.pk).update(
        status=Provider.Status.CHANGES_REQUESTED, submitted_at=provider.created_at
    )

    response = save_profile(client, catalogue, **{**SCHOOL, "kind": "individual", "role": "owner"})
    assert response.status_code == 409

    assert Provider.objects.get().business.kind == Business.Kind.INSTITUTION
    assert profile(client)["profile"]["business"]["kind_locked"] is True


# --- What a school still has to do -------------------------------------------


@pytest.mark.django_db
def test_a_school_is_told_what_is_missing(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **{**SCHOOL, "authority_declared": False})
    blockers = " ".join(profile(client)["blockers"])
    assert "registration" in blockers.lower()
    assert "act for" in blockers.lower()


@pytest.mark.django_db
def test_a_paper_and_the_promise_clear_the_school_steps(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    assert upload_document(client).status_code == 201
    blockers = " ".join(profile(client)["blockers"]).lower()
    assert "registration" not in blockers
    assert "act for" not in blockers


# --- Papers -------------------------------------------------------------------


@pytest.mark.django_db
def test_papers_wait_until_the_campus_is_saved(client, monkeypatch):
    login_trainer(client, monkeypatch)
    response = upload_document(client)
    assert response.status_code == 409


@pytest.mark.django_db
def test_an_individual_has_no_papers_to_add(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue)
    assert upload_document(client).status_code == 400
    assert not BusinessDocument.objects.exists()


@pytest.mark.django_db
def test_a_paper_is_stored_privately_and_shown_without_an_address(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    response = upload_document(client)
    assert response.status_code == 201, response.content

    document = BusinessDocument.objects.get()
    assert document.number == "CS123456789"
    assert document.status == BusinessDocument.Status.PENDING
    assert document.uploaded_by == TrainerAccount.objects.get()
    shown = response.json()["documents"]
    assert [d["kind"] for d in shown] == ["orc_registration"]
    assert "url" not in shown[0] and "file" not in shown[0]


@pytest.mark.django_db
def test_a_new_paper_of_the_same_kind_replaces_a_waiting_one(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    upload_document(client, number="FIRST")
    upload_document(client, number="SECOND")
    upload_document(client, kind="tin", number="P0012345678")
    numbers = sorted(BusinessDocument.objects.values_list("number", flat=True))
    assert numbers == ["P0012345678", "SECOND"]


@pytest.mark.django_db
def test_only_a_waiting_paper_can_be_taken_back(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    upload_document(client)
    document = BusinessDocument.objects.get()

    BusinessDocument.objects.filter(pk=document.pk).update(status=BusinessDocument.Status.ACCEPTED)
    url = reverse("trainer-business-document-delete", args=[document.pk])
    assert client.delete(url, **authenticated_csrf(client)).status_code in (400, 409)

    BusinessDocument.objects.filter(pk=document.pk).update(status=BusinessDocument.Status.PENDING)
    assert client.delete(url, **authenticated_csrf(client)).status_code == 200
    assert not BusinessDocument.objects.exists()


@pytest.mark.django_db
def test_a_ctvet_number_is_noted_as_claimed(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    upload_document(client, kind="ctvet_registration", number="CTVET/GA/0042")
    status = GovernmentStatus.objects.get(provider=Provider.objects.get())
    assert status.registration_status == GovernmentStatus.Status.CLAIMED_NOT_VERIFIED
    assert status.registration_number == "CTVET/GA/0042"


@pytest.mark.django_db
def test_someone_else_cannot_take_back_a_paper(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    upload_document(client)
    document = BusinessDocument.objects.get()

    client.logout()
    login_trainer(client, monkeypatch, phone="+233241119999")
    url = reverse("trainer-business-document-delete", args=[document.pk])
    # They have no campus of their own, so there is nothing of theirs to touch.
    assert client.delete(url, **authenticated_csrf(client)).status_code in (404, 409)
    assert BusinessDocument.objects.exists()


# --- Staff --------------------------------------------------------------------


def _make_school(provider):
    business = provider.business
    business.kind = Business.Kind.INSTITUTION
    business.institution_kind = Business.InstitutionKind.PRIVATE_VOCATIONAL
    business.save()
    return business


@pytest.mark.django_db
def test_a_school_is_not_published_before_a_paper_is_accepted(pending):  # noqa: F811
    business = _make_school(pending)
    BusinessDocument.objects.create(
        business=business, kind=BusinessDocument.Kind.ORC_REGISTRATION, file="x.jpg"
    )
    with pytest.raises(UncheckedInstitutionError):
        publish_provider(pending, actor=None)

    # A TIN alone proves nothing about the school.
    BusinessDocument.objects.create(
        business=business,
        kind=BusinessDocument.Kind.TIN,
        file="y.jpg",
        status=BusinessDocument.Status.ACCEPTED,
    )
    with pytest.raises(UncheckedInstitutionError):
        publish_provider(pending, actor=None)

    BusinessDocument.objects.filter(kind=BusinessDocument.Kind.ORC_REGISTRATION).update(
        status=BusinessDocument.Status.ACCEPTED
    )
    publish_provider(pending, actor=None)
    pending.refresh_from_db()
    assert pending.status == Provider.Status.PUBLISHED


@pytest.mark.django_db
def test_an_individual_is_published_as_before(pending):  # noqa: F811
    publish_provider(pending, actor=None)
    pending.refresh_from_db()
    assert pending.status == Provider.Status.PUBLISHED


@pytest.mark.django_db
def test_staff_accept_a_paper_and_see_it_privately(admin_client, client, monkeypatch, catalogue):
    monkeypatch.setattr(id_reading, "tesseract_command", lambda: None)
    login_trainer(client, monkeypatch)
    save_profile(client, catalogue, **SCHOOL)
    upload_document(client)
    document = BusinessDocument.objects.get()

    changelist = reverse("admin:providers_businessdocument_changelist")
    assert admin_client.get(changelist).status_code == 200
    page = admin_client.get(reverse("admin:providers_businessdocument_change", args=[document.pk]))
    assert page.status_code == 200

    file_url = reverse("admin:providers_businessdocument_file", args=[document.pk])
    shown = admin_client.get(file_url)
    assert shown.status_code == 200
    assert "no-store" in shown["Cache-Control"]
    client.logout()
    assert client.get(file_url).status_code == 302

    admin_client.post(changelist, {"action": "accept_documents", "_selected_action": [document.pk]})
    document.refresh_from_db()
    assert document.status == BusinessDocument.Status.ACCEPTED
    assert document.reviewed_at is not None

    provider_page = admin_client.get(
        reverse("admin:providers_provider_change", args=[Provider.objects.get().pk])
    )
    assert "Checked and accepted" in provider_page.content.decode()


@pytest.mark.django_db
def test_a_course_has_a_department(client, monkeypatch, catalogue):
    login_trainer(client, monkeypatch)
    payload_programme = {
        "trade_id": catalogue["trade"].pk,
        "title": "Electrical installation",
        "department": "Electrical",
        "fee": "900.00",
        "duration_weeks": 10,
        "hours_per_week": 20,
        "capacity": 20,
    }
    response = save_profile(client, catalogue, **SCHOOL, programme=payload_programme)
    assert response.status_code == 200, response.content
    assert response.json()["profile"]["programme"]["department"] == "Electrical"
