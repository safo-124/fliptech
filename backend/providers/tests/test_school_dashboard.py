"""A school's dashboard: the head, the office, and the trainers.

The seats are the ones a workshop already had -- owner and manager -- worded as
a school words them, plus a trainer, who sees the courses they teach and
nothing else of the school's. Most of what is held here is that last line:
the trainer seat is refused by default everywhere the rest of the trainer API
reaches, and let in by name in the few places it belongs.
"""

import pytest
from django.urls import reverse

from catalog.models import Programme
from enquiries.models import Enquiry
from marketplace.models import Conversation
from providers.models import Provider, ProviderMembership, TrainerAccount
from providers.team import accept_invite, invite_colleague
from providers.tests.test_institution_signup import SCHOOL, catalogue  # noqa: F401
from providers.tests.test_trainer_api import authenticated_csrf, login_trainer
from providers.tests.test_trainer_id import jpeg_upload, save_profile
from providers.trainer_auth import account_for_verified_phone

JSON = "application/json"
OFFICE = "+233201112233"
TEACHER = "+233201112244"
OTHER_TEACHER = "+233201112255"


def _join(provider, phone, role, invited_by):
    account = account_for_verified_phone(phone=phone, verified_at=provider.created_at)
    invite = invite_colleague(provider=provider, phone=phone, invited_by=invited_by, role=role)
    membership, _created = accept_invite(invite_id=invite.pk, account=account)
    return membership


def _sign_in_as(client, monkeypatch, phone):
    client.post(reverse("trainer-logout"), content_type=JSON, **authenticated_csrf(client))
    login_trainer(client, monkeypatch, phone=phone)
    return authenticated_csrf(client)


@pytest.fixture
def school(client, monkeypatch, catalogue):  # noqa: F811
    """A published school, its head signed in, an office and two trainers."""
    login_trainer(client, monkeypatch)
    assert save_profile(client, catalogue, **SCHOOL).status_code == 200
    Provider.objects.update(status=Provider.Status.PUBLISHED)
    provider = Provider.objects.get()
    head = ProviderMembership.objects.get(provider=provider)
    office = _join(provider, OFFICE, ProviderMembership.Role.MANAGER, head.trainer)
    teacher = _join(provider, TEACHER, ProviderMembership.Role.TRAINER, head.trainer)
    other = _join(provider, OTHER_TEACHER, ProviderMembership.Role.TRAINER, head.trainer)
    teacher.trainer.full_name = "Ama Mensah"
    teacher.trainer.bio = "Fifteen years in dressmaking."
    teacher.trainer.save()
    course = Programme.objects.get(provider=provider)
    second = Programme.objects.create(
        provider=provider,
        trade=course.trade,
        title="Advanced welding",
        department="Engineering",
        fee=900,
        duration_weeks=12,
    )
    course.taught_by.add(teacher)
    second.taught_by.add(other)
    return {
        "client": client,
        "headers": authenticated_csrf(client),
        "provider": provider,
        "head": head,
        "office": office,
        "teacher": teacher,
        "other": other,
        "course": course,
        "second": second,
    }


def _enquiry(provider, programme, name):
    return Enquiry.objects.create(
        provider=provider,
        programme=programme,
        trainee_name=name,
        trainee_phone="+233241234567",
    )


# --- Which dashboard ----------------------------------------------------------


@pytest.mark.django_db
def test_the_session_says_which_dashboard_to_open(school):
    me = school["client"].get(reverse("trainer-session-me")).json()
    assert me["is_institution"] is True
    assert me["role"] == "owner"
    assert me["role_label"] == "Head of school"


@pytest.mark.django_db
def test_an_individual_keeps_the_workshop_words(client, monkeypatch, catalogue):  # noqa: F811
    login_trainer(client, monkeypatch)
    assert save_profile(client, catalogue).status_code == 200
    me = client.get(reverse("trainer-session-me")).json()
    assert me["is_institution"] is False
    assert me["role_label"] == "Owner"
    assert client.get(reverse("trainer-school")).status_code == 404


# --- The head and the office --------------------------------------------------


@pytest.mark.django_db
def test_the_head_sees_the_whole_school(school):
    _enquiry(school["provider"], school["course"], "Kofi")
    body = school["client"].get(reverse("trainer-school")).json()

    assert body["role_label"] == "Head of school"
    assert body["figures"]["courses_live"] == 2
    assert body["figures"]["trainers"] == 2
    assert body["figures"]["enquiries"] == 1
    assert [d["name"] for d in body["departments"]] == ["Engineering", ""]
    roles = [s["role_label"] for s in body["staff"]]
    assert roles == ["Head of school", "Administrator", "Trainer", "Trainer"]
    codes = {item["code"] for item in body["attention"]}
    assert "enquiries_waiting" in codes
    assert "no_documents" in codes


@pytest.mark.django_db
def test_the_office_sees_the_school_too(school, monkeypatch):
    client = school["client"]
    _sign_in_as(client, monkeypatch, OFFICE)
    body = client.get(reverse("trainer-school")).json()
    assert body["role_label"] == "Administrator"
    assert body["can_manage_admins"] is False


@pytest.mark.django_db
def test_the_head_names_who_teaches_a_course(school):
    client, headers = school["client"], school["headers"]
    response = client.put(
        reverse("trainer-course-trainers", args=[school["course"].pk]),
        {"membership_ids": [school["teacher"].pk, school["other"].pk]},
        content_type=JSON,
        **headers,
    )
    assert response.status_code == 200, response.content
    assert {t["name"] for t in response.json()["trainers"]} == {"Ama Mensah", OTHER_TEACHER}


@pytest.mark.django_db
def test_somebody_from_another_school_cannot_be_named(school, monkeypatch, catalogue):  # noqa: F811
    stranger = account_for_verified_phone(phone="+233209999999", verified_at=None)
    elsewhere = Provider.objects.create(
        name="Elsewhere", area=catalogue["area"], location=school["provider"].location
    )
    outsider = ProviderMembership.objects.create(provider=elsewhere, trainer=stranger)
    response = school["client"].put(
        reverse("trainer-course-trainers", args=[school["course"].pk]),
        {"membership_ids": [outsider.pk]},
        content_type=JSON,
        **school["headers"],
    )
    assert response.status_code == 400


# --- The team -----------------------------------------------------------------


@pytest.mark.django_db
def test_the_office_invites_trainers_but_not_administrators(school, monkeypatch):
    client = school["client"]
    headers = _sign_in_as(client, monkeypatch, OFFICE)

    trainer = client.post(
        reverse("trainer-team-invites"),
        {"phone": "+233207777777", "role": "trainer"},
        content_type=JSON,
        **headers,
    )
    assert trainer.status_code == 201, trainer.content
    assert trainer.json()["role_label"] == "Trainer"

    admin = client.post(
        reverse("trainer-team-invites"),
        {"phone": "+233208888888", "role": "manager"},
        content_type=JSON,
        **headers,
    )
    assert admin.status_code == 403


@pytest.mark.django_db
def test_the_office_removes_a_trainer_but_not_the_head(school, monkeypatch):
    client = school["client"]
    headers = _sign_in_as(client, monkeypatch, OFFICE)
    gone = client.delete(reverse("trainer-team-member", args=[school["other"].pk]), **headers)
    assert gone.status_code == 204
    head = client.delete(reverse("trainer-team-member", args=[school["head"].pk]), **headers)
    assert head.status_code == 409
    assert ProviderMembership.objects.filter(pk=school["head"].pk).exists()


@pytest.mark.django_db
def test_a_workshop_cannot_add_a_trainer_seat(client, monkeypatch, catalogue):  # noqa: F811
    login_trainer(client, monkeypatch)
    assert save_profile(client, catalogue).status_code == 200
    response = client.post(
        reverse("trainer-team-invites"),
        {"phone": OFFICE, "role": "trainer"},
        content_type=JSON,
        **authenticated_csrf(client),
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_the_school_hides_a_trainer_card(school):
    client, headers = school["client"], school["headers"]
    detail = reverse(
        "provider-by-slug",
        kwargs={"area_slug": "accra", "slug": school["provider"].slug},
    )
    shown = client.get(detail).json()
    course = next(p for p in shown["programmes"] if p["id"] == school["course"].pk)
    assert course["trainers"][0]["name"] == "Ama Mensah"
    assert course["trainers"][0]["bio"] == "Fifteen years in dressmaking."

    response = client.patch(
        reverse("trainer-team-member", args=[school["teacher"].pk]),
        {"show_on_courses": False},
        content_type=JSON,
        **headers,
    )
    assert response.status_code == 200
    hidden = client.get(detail).json()
    course = next(p for p in hidden["programmes"] if p["id"] == school["course"].pk)
    assert course["trainers"] == []


# --- A trainer ----------------------------------------------------------------


@pytest.mark.django_db
def test_a_trainer_sees_only_their_own_courses_and_enquiries(school, monkeypatch):
    _enquiry(school["provider"], school["course"], "Mine")
    _enquiry(school["provider"], school["second"], "Not mine")
    client = school["client"]
    _sign_in_as(client, monkeypatch, TEACHER)

    body = client.get(reverse("trainer-teaching")).json()
    assert body["role_label"] == "Trainer"
    assert [c["id"] for c in body["courses"]] == [school["course"].pk]
    assert [e["trainee_name"] for e in body["enquiries"]] == ["Mine"]


@pytest.mark.django_db
def test_a_trainer_marks_their_own_enquiry_answered(school, monkeypatch):
    mine = _enquiry(school["provider"], school["course"], "Mine")
    theirs = _enquiry(school["provider"], school["second"], "Not mine")
    client = school["client"]
    headers = _sign_in_as(client, monkeypatch, TEACHER)

    ok = client.post(
        reverse("trainer-teaching-enquiry-replied", args=[mine.reference_code]),
        {"replied": True},
        content_type=JSON,
        **headers,
    )
    assert ok.status_code == 200
    refused = client.post(
        reverse("trainer-teaching-enquiry-replied", args=[theirs.reference_code]),
        {"replied": True},
        content_type=JSON,
        **headers,
    )
    assert refused.status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name",
    [
        "trainer-school",
        "trainer-team",
        "trainer-own-dashboard",
        "trainer-own-enquiries",
        "trainer-courses",
    ],
)
def test_a_trainer_is_kept_out_of_the_rest_of_the_school(school, monkeypatch, name):
    client = school["client"]
    _sign_in_as(client, monkeypatch, TEACHER)
    assert client.get(reverse(name)).status_code == 403


@pytest.mark.django_db
def test_a_trainer_does_not_read_the_school_papers(school, monkeypatch):
    client = school["client"]
    _sign_in_as(client, monkeypatch, TEACHER)
    me = client.get(reverse("trainer-session-me")).json()
    assert me["profile"]["business"]["documents"] == []


@pytest.mark.django_db
def test_a_trainer_does_not_read_the_school_chats(school, monkeypatch, django_user_model):
    from django.utils import timezone

    from accounts.models import CustomerAccount
    from marketplace.chat import business_phones

    person = CustomerAccount.objects.create(
        user=django_user_model.objects.create_user("asker"),
        phone="+233241111111",
        phone_verified_at=timezone.now(),
    )
    conversation = Conversation.objects.create(provider=school["provider"], buyer=person)
    told = [str(p) for p in business_phones(conversation)]
    assert TEACHER not in told
    assert OFFICE in told

    client = school["client"]
    _sign_in_as(client, monkeypatch, TEACHER)
    assert client.get(reverse("inbox-chat", args=[conversation.pk])).status_code in (403, 404)


# --- The trainer card ---------------------------------------------------------


@pytest.mark.django_db
def test_a_trainer_writes_their_own_card(school, monkeypatch):
    client = school["client"]
    headers = _sign_in_as(client, monkeypatch, OTHER_TEACHER)

    saved = client.put(
        reverse("trainer-card"),
        {"full_name": "Yaw  Boateng", "bio": "Welder, ten years."},
        content_type=JSON,
        **headers,
    )
    assert saved.status_code == 200, saved.content
    assert saved.json()["name"] == "Yaw Boateng"
    assert saved.json()["name_editable"] is True

    photo = client.post(reverse("trainer-card-photo"), {"photo": jpeg_upload("me.jpg")}, **headers)
    assert photo.status_code == 201, photo.content
    account = TrainerAccount.objects.get(phone=OTHER_TEACHER)
    assert account.photo.name.endswith(".jpg")

    removed = client.delete(reverse("trainer-card-photo"), **headers)
    assert removed.json()["photo_url"] is None


@pytest.mark.django_db
def test_the_head_keeps_the_name_on_their_id(school):
    response = school["client"].put(
        reverse("trainer-card"),
        {"full_name": "Somebody Else"},
        content_type=JSON,
        **school["headers"],
    )
    assert response.status_code == 400
