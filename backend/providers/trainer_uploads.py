"""Files a trainer uploads for their own listing.

Two destinations, and the difference is the whole point of this module.

Workshop photographs are public content. They become the photo pins in Screen 2
and the gallery on Screen 3, so they go to the same storage a field officer's
photographs do, through the same size and type checks, with EXIF stripped —
a phone photograph of a workshop carries the GPS coordinates of the owner's
yard and we are not publishing those.

The identity document is not public content and never becomes public content.
It is a TrainerIdPhoto on the person's account (a ProviderEvidence row of kind
ID_DOCUMENT for sign-ups from before it moved to the first step), both of which
write to private storage, deliberately outside the tree Caddy serves, that
Section 10 requires is never publicly served. Nothing in this module returns a
URL for it. The reviewing admin opens it through a permission-checked view, and
the trainer only learns whether one is on file and what was read from it.
"""

import logging

from django.db import transaction
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .admin_upload import validate_image_upload
from .models import (
    BusinessDocument,
    GovernmentStatus,
    ProviderEvidence,
    ProviderPhoto,
    TrainerAccount,
    TrainerIdPhoto,
)
from .trainer_serializers import (
    TrainerBusinessDocumentUploadSerializer,
    TrainerIdentityDocumentSerializer,
    TrainerIdentityStoredSerializer,
    TrainerLogoSerializer,
    TrainerLogoUploadSerializer,
    TrainerPhotoSerializer,
    TrainerPhotoUploadSerializer,
)

logger = logging.getLogger(__name__)

# Per kind, not per provider. The workshop and the work are asked for
# separately, and a single shared cap lets a trainer who photographed eight
# angles of the yard have no room left for the work — which is the half the
# submission check actually cares about. The cap is here so a review queue
# stays reviewable and one trainer cannot fill the bucket.
MAX_PHOTOS_PER_KIND = 8


def _editable_provider_or_error(request):
    """The listing this request is working on, or a refusal.

    Returns (provider, error_response). Uploading into a listing that is
    already under review would change what the admin is looking at midway
    through the decision, so the same status gate the profile form uses
    applies here.

    A manager as well as the owner: photographs of the workshop and of work
    done are the first thing to go out of date, and a colleague who can answer
    the phone but not replace a two-year-old photograph is half a colleague.
    The ID card is the other upload in this module and stays the account's
    own -- see TrainerIdPhotoView.
    """
    from .trainer_profiles import EDITABLE_STATUSES
    from .trainer_views import _listing_for

    provider = _listing_for(request)
    if provider is None:
        return None, Response(
            {"detail": _("Create your workshop details before adding files.")},
            status=status.HTTP_409_CONFLICT,
        )
    if provider.status not in EDITABLE_STATUSES:
        return None, Response(
            {"detail": _("This listing is locked while it is being reviewed.")},
            status=status.HTTP_409_CONFLICT,
        )
    return provider, None


class TrainerPhotoUploadView(APIView):
    """One workshop photograph per request.

    One per request rather than a batch: these arrive over a mobile connection
    that drops, and Section 10 asks that a failed request be retryable without
    losing what came before. A batch that fails on the fourth file makes the
    trainer start again.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": TrainerPhotoUploadSerializer},
        responses={201: TrainerPhotoSerializer},
    )
    def post(self, request):
        from .trainer_views import IsActiveTrainer

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)

        provider, error = _editable_provider_or_error(request)
        if error is not None:
            return error

        upload = request.FILES.get("image")
        refusal = validate_image_upload(upload)
        if refusal is not None:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)

        # Anything unrecognised falls back to "the workshop", which is the
        # safer default: a work photo mislabelled as premises is a cosmetic
        # error, while the reverse would satisfy the submission check with a
        # picture that does not show the work.
        kind = request.data.get("kind")
        if kind not in ProviderPhoto.Kind.values:
            kind = ProviderPhoto.Kind.WORKSHOP

        # A 'before' is half of a pair, so it names the finished-work photo it
        # goes with: one of this listing's own, without a 'before' already.
        before_of = None
        if kind == ProviderPhoto.Kind.BEFORE:
            before_of = (
                provider.photos.filter(
                    pk=request.data.get("before_of") or 0,
                    kind=ProviderPhoto.Kind.WORK,
                    before__isnull=True,
                ).first()
                if str(request.data.get("before_of") or "").isdigit()
                else None
            )
            if before_of is None:
                return Response(
                    {"detail": _("Choose the photo of the finished work this comes before.")},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if provider.photos.filter(kind=kind).count() >= MAX_PHOTOS_PER_KIND:
            label = ProviderPhoto.Kind(kind).label.lower()
            return Response(
                {
                    "detail": _("You can add up to %(count)s photos of %(kind)s.")
                    % {"count": MAX_PHOTOS_PER_KIND, "kind": label}
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        photo = ProviderPhoto(
            provider=provider,
            kind=kind,
            shows_before_of=before_of,
            uploaded_by=request.user,
            caption=(request.data.get("caption") or "")[:200],
        )
        photo.image = upload
        try:
            photo.save()
        except Exception:
            logger.exception("Trainer photograph upload failed for provider %s", provider.pk)
            return Response(
                {"detail": _("That image could not be read. Try another.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not photo.exif_stripped:
            # strip_exif returns None for anything Pillow cannot decode, so a
            # file that reaches here unstripped is not an image. It must not be
            # kept: it would be served from the public bucket carrying whatever
            # metadata it arrived with.
            photo.delete()
            return Response(
                {"detail": _("That file is not a readable image.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # A workshop has one way in and one master: a new photo of either
        # replaces the last.
        if kind in (ProviderPhoto.Kind.ENTRANCE, ProviderPhoto.Kind.PORTRAIT):
            for old in provider.photos.filter(kind=kind).exclude(pk=photo.pk):
                old.delete()

        return Response(
            {
                "id": photo.pk,
                "kind": photo.kind,
                "caption": photo.caption,
                "url": photo.image.url,
                "before_of": photo.shows_before_of_id,
            },
            status=status.HTTP_201_CREATED,
        )


class TrainerPhotoDeleteView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, photo_id):
        from .trainer_views import IsActiveTrainer

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)

        provider, error = _editable_provider_or_error(request)
        if error is not None:
            return error

        # Scoped to the trainer's own provider, so a guessed id from another
        # listing is a 404 rather than a deletion.
        photo = provider.photos.filter(pk=photo_id).first()
        if photo is None:
            return Response({"detail": _("Not found.")}, status=status.HTTP_404_NOT_FOUND)
        photo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TrainerIdentityDocumentView(APIView):
    """The trainer's ID photo, and what could be read from it. Private, replace-only.

    Taken on the first step of sign-up, before the workshop exists, so it is
    kept on the person's account (TrainerIdPhoto) rather than on a workshop.
    The card is read on our own server (id_reading.py) and what was found is
    sent back, so the form can fill the name and number and ask for the rest.

    Replace rather than append: one person has one identity document on file,
    and a queue holding four half-legible attempts is worse for the reviewer
    than one. Section 10's "minimal collection" points the same way.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": TrainerIdentityDocumentSerializer},
        responses={201: TrainerIdentityStoredSerializer},
    )
    def post(self, request):
        from .trainer_views import IsActiveTrainer, _account

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)

        from .id_reading import UNAVAILABLE, CardReading, read_card
        from .trainer_profiles import EDITABLE_STATUSES, TrainerProfileConflict, get_owned_profile

        account = _account(request)
        # No workshop is needed any more: the photo comes first. A listing
        # under review is still not changed under the person deciding on it.
        try:
            provider = get_owned_profile(account)
        except TrainerProfileConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        if provider is not None and provider.status not in EDITABLE_STATUSES:
            return Response(
                {"detail": _("This listing is locked while it is being reviewed.")},
                status=status.HTTP_409_CONFLICT,
            )

        upload = request.FILES.get("document")
        refusal = validate_image_upload(upload)
        if refusal is not None:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)

        document_type = request.data.get("id_document_type") or account.id_document_type
        if document_type not in TrainerAccount.IdentityDocument.values:
            document_type = ""
        # Without the ID type there is nothing to look for; the form asks for
        # the type before the photo, so this is an older page still open.
        reading = read_card(upload, document_type) if document_type else CardReading(UNAVAILABLE)

        replaced = []
        with transaction.atomic():
            replaced = [row.file for row in account.id_photos.all()]
            account.id_photos.all().delete()
            # One taken before the photo moved to the first step, if any.
            if provider is not None:
                legacy = ProviderEvidence.objects.filter(
                    provider=provider, kind=ProviderEvidence.Kind.ID_DOCUMENT
                )
                replaced += [row.file for row in legacy]
                legacy.delete()

            photo = TrainerIdPhoto(
                account=account,
                document_type=document_type,
                reading=reading.status,
                read_number=reading.number,
                read_name=reading.name,
            )
            photo.file = upload
            try:
                photo.save()
            except Exception:
                logger.exception("Trainer ID photo upload failed for account %s", account.pk)
                return Response(
                    {"detail": _("That file could not be read. Try another.")},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # The replaced photos go from storage too, not just from the table:
        # an old ID photo nobody can reach is still an ID photo we hold.
        for old in replaced:
            if old:
                try:
                    old.delete(save=False)
                except OSError:
                    logger.warning("Could not remove a replaced ID photo", exc_info=True)

        # Deliberately no URL in the response. The trainer needs to know it is
        # on file and what was read; nobody outside the back office needs a
        # link to it.
        return Response(
            {
                "stored": True,
                "reading": reading.status,
                "read": {"number": reading.number, "name": reading.name},
            },
            status=status.HTTP_201_CREATED,
        )


class TrainerLogoView(APIView):
    """The workshop's own logo. Replace-only, and optional.

    Optional because most workshops in this market do not have one, and
    requiring it would keep real providers off the site. Replace rather than
    append for the same reason the identity document is: a provider has one
    logo, and a gallery of four attempts helps nobody.

    DELETE removes it, because a workshop that uploaded the wrong file needs a
    way back that is not "ask support".
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": TrainerLogoUploadSerializer},
        responses={201: TrainerLogoSerializer},
    )
    def post(self, request):
        from .trainer_views import IsActiveTrainer

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)

        provider, error = _editable_provider_or_error(request)
        if error is not None:
            return error

        upload = request.FILES.get("logo")
        refusal = validate_image_upload(upload)
        if refusal is not None:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)

        provider.logo = upload
        try:
            provider.save(update_fields=["logo", "updated_at"])
        except Exception:
            logger.exception("Logo upload failed for provider %s", provider.pk)
            return Response(
                {"detail": _("That image could not be read. Try another.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # prepare_logo returns None for anything Pillow cannot decode, which
        # leaves the original bytes stored unprocessed. That must not be kept:
        # it would be served from the public bucket carrying whatever metadata
        # it arrived with.
        if not provider.logo.name.lower().endswith((".jpg", ".png")):
            provider.logo.delete(save=True)
            return Response(
                {"detail": _("That file is not a readable image.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({"url": provider.logo.url}, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        from .trainer_views import IsActiveTrainer

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)

        provider, error = _editable_provider_or_error(request)
        if error is not None:
            return error

        if provider.logo:
            provider.logo.delete(save=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


# A school has a few documents, not a folder: company registration, CTVET,
# perhaps a TIN and a letter. The cap keeps a review queue reviewable.
MAX_BUSINESS_DOCUMENTS = 8


def _note_ctvet_claim(provider, number):
    """A school's own CTVET number feeds the public CTVET record as a claim.

    Only ever from "not claimed" to "claimed, not independently verified":
    anything staff have already documented is theirs, and a sign-up never
    overwrites it. GovernmentStatus shows a status exactly as documented.
    """
    record, _created = GovernmentStatus.objects.get_or_create(provider=provider)
    if record.registration_status != GovernmentStatus.Status.NOT_CLAIMED:
        return
    record.registration_status = GovernmentStatus.Status.CLAIMED_NOT_VERIFIED
    record.registration_number = number[:100]
    record.source_note = "Number given by the institution at sign-up."
    record.save()


class TrainerBusinessDocumentsView(APIView):
    """An institution's registration documents. Private, like the ID photo.

    Sent after the campus is saved, because a document belongs to the business
    and the business is made with the listing. Nothing here returns a URL:
    the reviewer opens the file in the back office, and the school only sees
    where each check has got to (business_payload).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": TrainerBusinessDocumentUploadSerializer},
        responses={201: None},
    )
    def post(self, request):
        from .trainer_profiles import (
            EDITABLE_STATUSES,
            TrainerProfileConflict,
            business_payload,
            get_owned_profile,
        )
        from .trainer_views import IsActiveTrainer, _account

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)
        account = _account(request)
        # The owner's, not a manager's: these say who the institution is.
        try:
            provider = get_owned_profile(account)
        except TrainerProfileConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        if provider is None:
            return Response(
                {"detail": _("Save your campus details before adding documents.")},
                status=status.HTTP_409_CONFLICT,
            )
        if provider.status not in EDITABLE_STATUSES:
            return Response(
                {"detail": _("This listing is locked while it is being reviewed.")},
                status=status.HTTP_409_CONFLICT,
            )
        business = provider.business
        if not business.is_institution:
            return Response(
                {"detail": _("Documents are for schools and institutes.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        kind = request.data.get("kind", "")
        if kind not in BusinessDocument.Kind.values:
            return Response({"kind": [_("Choose which document this is.")]}, status=400)
        number = (request.data.get("number") or "").strip()[:100]
        if business.documents.count() >= MAX_BUSINESS_DOCUMENTS:
            return Response(
                {"detail": _("That is as many documents as one institution can add.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        upload = request.FILES.get("document")
        refusal = validate_image_upload(upload)
        if refusal is not None:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # One of each kind waiting to be checked: a second photo of the
            # same certificate replaces the first rather than queueing beside it.
            replaced = [
                row.file
                for row in business.documents.filter(
                    kind=kind, status=BusinessDocument.Status.PENDING
                )
            ]
            business.documents.filter(kind=kind, status=BusinessDocument.Status.PENDING).delete()
            document = BusinessDocument(
                business=business, kind=kind, number=number, uploaded_by=account
            )
            document.file = upload
            try:
                document.save()
            except Exception:
                logger.exception("Business document upload failed for account %s", account.pk)
                return Response(
                    {"detail": _("That file could not be read. Try another.")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if kind == BusinessDocument.Kind.CTVET_REGISTRATION and number:
                _note_ctvet_claim(provider, number)
        for old in replaced:
            if old:
                try:
                    old.delete(save=False)
                except OSError:
                    logger.warning("Could not remove a replaced business document", exc_info=True)

        business.refresh_from_db()
        return Response(business_payload(provider, account), status=status.HTTP_201_CREATED)


class TrainerBusinessDocumentDeleteView(APIView):
    """Take back a document that has not been checked yet."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def delete(self, request, document_id):
        from .trainer_profiles import (
            EDITABLE_STATUSES,
            TrainerProfileConflict,
            business_payload,
            get_owned_profile,
        )
        from .trainer_views import IsActiveTrainer, _account

        if not IsActiveTrainer().has_permission(request, self):
            return Response({"detail": _("Not a trainer.")}, status=status.HTTP_403_FORBIDDEN)
        account = _account(request)
        try:
            provider = get_owned_profile(account)
        except TrainerProfileConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        if provider is None or provider.status not in EDITABLE_STATUSES:
            return Response(
                {"detail": _("This listing is locked while it is being reviewed.")},
                status=status.HTTP_409_CONFLICT,
            )
        document = provider.business.documents.filter(pk=document_id).first()
        if document is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if document.status != BusinessDocument.Status.PENDING:
            # A checked document is part of the record of that check.
            return Response(
                {"detail": _("A document that has been checked cannot be removed.")},
                status=status.HTTP_409_CONFLICT,
            )
        file = document.file
        document.delete()
        if file:
            try:
                file.delete(save=False)
            except OSError:
                logger.warning("Could not remove a business document", exc_info=True)
        return Response(business_payload(provider, account), status=status.HTTP_200_OK)
