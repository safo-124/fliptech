"""The marketplace API: signing in as a seller, a seller's own shelf, and what
a buyer can browse.

Three groups of endpoints, and the boundary between them is the point. The
public ones read `Product.objects.visible()` and nothing else, so there is one
place to get wrong rather than one per view. The seller's own endpoints are
scoped to `own_seller_account(request)` and never take an id from the caller
that selects whose products are touched.
"""

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db import transaction
from django.db.models import Case, Exists, F, IntegerField, OuterRef, Q, Value, When
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django_ratelimit.core import is_ratelimited
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.identities import phone_vouched_for
from core.images import strip_exif, validate_image_upload
from core.media import public_url
from core.network import canonical_client_ip, ratelimit_client_ip
from enquiries.email_otp import may_copy_code_to
from enquiries.models import PhoneVerification
from enquiries.otp import OTPError, request_code, verify_code
from enquiries.serializers import OTPRequestSerializer

from . import seller_messages
from .auth import (
    SellerAccountDisabled,
    SellerAccountElsewhere,
    account_for_verified_phone,
    code_address_for,
    other_number_message,
    own_seller_account,
    start_selling,
)
from .models import (
    Conversation,
    PaymentStatus,
    Product,
    ProductEnquiry,
    ProductOption,
    ProductPhoto,
    SellerAccount,
    SellerPayment,
    SellerReview,
    plan_running,
)
from .rules import extras_on, payable_q
from .serializers import (
    OwnEnquirySerializer,
    OwnProductSerializer,
    ProductCardSerializer,
    ProductDetailSerializer,
    ProductEnquiryInputSerializer,
    ProductPhotoSerializer,
    PublicReviewSerializer,
    SellerCardSerializer,
    SellerOTPVerifySerializer,
    SellerProfileSerializer,
    pickup_point,
)

PURPOSE = PhoneVerification.Purpose.SELLER_ACCESS

# A shelf, not a catalogue. Twenty is the search page's size and the same
# reasoning applies: nobody scrolls past it on a phone on prepaid data.
PAGE_SIZE = 20
MAX_PHOTOS_PER_PRODUCT = 6


class IsActiveSeller(BasePermission):
    message = "A verified seller session is required."

    def has_permission(self, request, view):
        return own_seller_account(request) is not None


def _account(request):
    account = own_seller_account(request)
    if account is None:
        raise PermissionDenied(_("A verified seller session is required."))
    return account


def _session_payload(request):
    account = own_seller_account(request)
    if account is None:
        return {"authenticated": False, "seller": None}
    return {
        "authenticated": True,
        "seller": SellerProfileSerializer(account).data,
    }


# --------------------------------------------------------------------------
# Signing in


@method_decorator(ensure_csrf_cookie, name="dispatch")
class SellerSessionView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request):
        # Same CSRF bootstrap contract as the other two session endpoints, so
        # a page that only renders the shop can still make its first write.
        get_token(request._request)
        return Response(_session_payload(request))


@method_decorator(csrf_protect, name="dispatch")
class SellerOTPRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=OTPRequestSerializer, responses={200: None})
    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]

        if is_ratelimited(
            request, group="seller-otp-request", key=ratelimit_client_ip, rate="5/m", increment=True
        ):
            return Response(
                {"detail": _("Too many requests. Wait a minute and try again.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        copy_to, proven = code_address_for(phone)
        if copy_to and not proven and not may_copy_code_to(copy_to):
            copy_to = None
        try:
            challenge = request_code(
                phone,
                ip_address=canonical_client_ip(request),
                purpose=PURPOSE,
                # The same code, also sent to the address on the account. The
                # response is identical either way, so it reveals nothing
                # about whether an account or an address exists.
                email=copy_to,
            )
        except OTPError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        return Response(
            {
                "challenge_id": str(challenge.challenge_id),
                "expires_in_seconds": settings.OTP_TTL_SECONDS,
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class SellerOTPVerifyView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(request=SellerOTPVerifySerializer, responses={200: None})
    def post(self, request):
        serializer = SellerOTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Symmetric with the request endpoint. Each challenge caps its own
        # guesses, but nothing would stop a caller burning challenges at
        # 5/min and taking a fresh allowance of guesses with each.
        if is_ratelimited(
            request, group="seller-otp-verify", key=ratelimit_client_ip, rate="10/m", increment=True
        ):
            return Response(
                {"detail": _("Too many attempts. Wait a minute and try again.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # Somebody already signed in — a trainer ticking "I also sell" —
        # keeps their login and gains a seller account on it. Checked before
        # verification so the branch is visible rather than implied.
        existing_user = (
            request.user if request.user.is_authenticated and not request.user.is_staff else None
        )
        # Before the code is checked, so a number that cannot be used here
        # does not spend it.
        if existing_user is not None:
            held = SellerAccount.objects.filter(user=existing_user).only("phone").first()
            if held is not None and str(held.phone) != str(serializer.validated_data["phone"]):
                return Response({"detail": other_number_message()}, status=status.HTTP_409_CONFLICT)

        try:
            verification = verify_code(
                serializer.validated_data["phone"],
                serializer.validated_data["code"],
                purpose=PURPOSE,
                challenge_id=serializer.validated_data["challenge_id"],
            )
            account = account_for_verified_phone(
                phone=verification.phone,
                verified_at=verification.verified_at,
                user=existing_user,
            )
        except OTPError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except SellerAccountDisabled as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SellerAccountElsewhere as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        if existing_user is None:
            # login() cycles the session key, preventing fixation. Skipped
            # when they were already signed in: re-logging the same user in
            # would throw away the trainer session they are standing on.
            login(
                request._request,
                account.user,
                backend="django.contrib.auth.backends.ModelBackend",
            )
            request.user = account.user
        get_token(request._request)
        return Response(_session_payload(request))


# --------------------------------------------------------------------------
# A trainer who also sells


@method_decorator(csrf_protect, name="dispatch")
class StartSellingView(APIView):
    """Turn selling on for a trainer who is already signed in.

    No second code. Their phone was verified to get into this session and it
    is the same number — asking again would be theatre, and on a paused SMS
    gateway it would be theatre somebody has to relay by hand.

    No second account either: the SellerAccount hangs off the user they
    already have, so one login carries both capabilities. The shop is
    prefilled from the workshop, because for a workshop that is what the shop
    is — the same name, the same place.

    Like any seller, the shop can put things on sale straight away; staff see
    what goes up and take down what should not be there (see SellerAccount).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        from providers.models import TrainerAccount
        from providers.trainer_profiles import get_owned_profile

        try:
            trainer = request.user.trainer_account
        except TrainerAccount.DoesNotExist:
            raise PermissionDenied(_("A verified trainer session is required.")) from None
        if not trainer.is_active:
            raise PermissionDenied(_("This trainer account has been disabled."))

        provider = get_owned_profile(trainer)
        try:
            account = start_selling(
                user=request.user,
                phone=trainer.phone,
                verified_at=trainer.phone_verified_at,
                provider=provider,
            )
        except SellerAccountDisabled as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SellerAccountElsewhere as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        # Name, area and ID are taken from the workshop by start_selling
        # (adopt_workshop), filling blanks only.
        return Response(SellerProfileSerializer(account).data)


# --------------------------------------------------------------------------
# The seller's own shop


@method_decorator(csrf_protect, name="dispatch")
class SellerProfileView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(SellerProfileSerializer(_account(request)).data)

    @extend_schema(request=SellerProfileSerializer, responses={200: None})
    def patch(self, request):
        account = _account(request)
        serializer = SellerProfileSerializer(account, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(SellerProfileSerializer(account).data)


def _unique_slug(seller, name):
    """A slug unique within this seller's own shelf.

    Per-seller, not global: two tailors both selling an "Ankara bag" is the
    ordinary case, and a global constraint would make the second rename a
    product for a reason she cannot see.
    """
    base = slugify(name)[:200] or "product"
    slug = base
    n = 2
    taken = set(seller.products.values_list("slug", flat=True))
    while slug in taken:
        suffix = f"-{n}"
        slug = f"{base[: 200 - len(suffix)]}{suffix}"
        n += 1
    return slug


@method_decorator(csrf_protect, name="dispatch")
class OwnProductsView(APIView):
    """Everything this seller has listed, in any state, and how to add one."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(responses={200: None})
    def get(self, request):
        account = _account(request)
        products = account.products.prefetch_related("photos").select_related("trade")
        return Response({"results": OwnProductSerializer(products, many=True).data})

    @extend_schema(request=OwnProductSerializer, responses={201: None})
    def post(self, request):
        """Add an item, in one request from the quick form.

        Besides the product's own fields it takes `photos` (ids of photos
        already uploaded to the waiting area, in order), `options` (labels
        such as sizes or colours) and `publish`. With `publish`, the item goes
        on sale if the shop may sell; otherwise it is saved as a draft and
        `not_published` says exactly why, so nothing is lost either way.
        """
        account = _account(request)
        serializer = OwnProductSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if data.get("trade") is None:
            # The shop's own trade, so the seller need not choose it.
            data["trade"] = default_trade(account)
        photo_ids = _ids(request.data.get("photos"))[:MAX_PHOTOS_PER_PRODUCT]
        labels = _labels(request.data.get("options"))
        with transaction.atomic():
            product = Product(seller=account, slug=_unique_slug(account, data["name"]), **data)
            # Created as a draft; publishing below goes through the same
            # checks as the Publish button.
            product.status = Product.Status.DRAFT
            product.save()
            attach_pending_photos(account, product, photo_ids, request.user)
            for position, label in enumerate(labels):
                ProductOption.objects.create(product=product, label=label, display_order=position)

        payload = {}
        if request.data.get("publish") is True:
            refusal = publish_refusal(account, product)
            if refusal is None:
                publish(product)
            else:
                payload["not_published"] = {"detail": refusal[0], "code": refusal[1]}
        product = account.products.prefetch_related("photos", "options").get(pk=product.pk)
        return Response(
            {**OwnProductSerializer(product).data, **payload}, status=status.HTTP_201_CREATED
        )


def _ids(raw):
    """A list of whole numbers from the request, ignoring anything else."""
    if not isinstance(raw, list):
        return []
    ids = []
    for value in raw:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number not in ids:
            ids.append(number)
    return ids


def _labels(raw):
    """Sizes or colours as typed: "S, M, L" or ["Red", "Blue"]."""
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, list):
        return []
    labels = []
    for value in raw:
        label = str(value).strip()[:60]
        if label and label.lower() not in {existing.lower() for existing in labels}:
            labels.append(label)
    return labels[:20]


def default_trade(account):
    """The trade a new item starts in: the workshop's (its first active
    course), else the trade of the shop's latest item, else none."""
    if account.provider_id:
        programme = (
            account.provider.programmes.filter(is_active=True, trade__is_active=True)
            .order_by("pk")
            .only("trade_id")
            .first()
        )
        if programme is not None:
            return programme.trade
    latest = account.products.exclude(trade=None).order_by("-created_at").first()
    return latest.trade if latest else None


def attach_pending_photos(account, product, ids, user):
    """Move the seller's waiting photos onto the item, in the order given.
    The same file: nothing is uploaded or re-encoded again."""
    from .models import PendingProductPhoto

    waiting = {photo.pk: photo for photo in account.pending_photos.filter(pk__in=ids)}
    start = product.photos.count()
    room = max(MAX_PHOTOS_PER_PRODUCT - start, 0)
    chosen = [waiting[pk] for pk in ids if pk in waiting][:room]
    for position, photo in enumerate(chosen, start=start):
        ProductPhoto.objects.create(
            product=product,
            image=photo.image.name,
            exif_stripped=True,
            display_order=position,
            uploaded_by=photo.uploaded_by or user,
        )
    # The rows go; the files now belong to the item.
    PendingProductPhoto.objects.filter(pk__in=[photo.pk for photo in chosen]).delete()
    return len(chosen)


def publish_refusal(account, product):
    """Why this item cannot go on sale now, as (message, code), or None.

    Three different reasons, three different things to do about it, so they
    are not collapsed into one message. The quick form shows the message
    under "Saved as a draft".
    """
    if not account.may_sell:
        if not account.business_name or not account.area_id:
            return (
                _("Add your shop name and where you are before listing anything."),
                "shop_details",
            )
        if account.is_declined:
            return (
                _(
                    "This shop was not approved, so nothing can go on sale. Get in touch "
                    "if you think this is a mistake."
                ),
                "declined",
            )
        return (_("This seller account cannot list products."), "cannot_sell")
    if product.status == Product.Status.SUSPENDED:
        return (
            _("This product was taken down by staff and cannot be put back from here."),
            "suspended",
        )
    if product.status != Product.Status.PUBLISHED and over_free_limit(account):
        return (
            _(
                "A free shop can show %(limit)s products at a time. Take one "
                "down, or get the Shop plan to show as many as you like."
            )
            % {"limit": settings.MARKETPLACE_FREE_PRODUCT_LIMIT},
            "free_limit",
        )
    return None


def publish(product):
    product.status = Product.Status.PUBLISHED
    fields = ["status", "updated_at"]
    if product.published_at is None:
        # What the shop's followers are told about, once.
        product.published_at = timezone.now()
        fields.append("published_at")
    product.save(update_fields=fields)


def _owned_product(request, pk):
    """Scoped by seller, so an id belonging to somebody else is a 404 and not
    a 403 — which would confirm the product exists."""
    account = _account(request)
    product = account.products.filter(pk=pk).prefetch_related("photos").first()
    if product is None:
        raise NotFound(_("No such product."))
    return account, product


@method_decorator(csrf_protect, name="dispatch")
class OwnProductView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        _seller, product = _owned_product(request, pk)
        return Response(OwnProductSerializer(product).data)

    @extend_schema(request=OwnProductSerializer, responses={200: None})
    def patch(self, request, pk):
        _seller, product = _owned_product(request, pk)
        was = product.availability
        serializer = OwnProductSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            serializer.save()
            # Back from sold out: the people waiting are texted.
            from .alerts import after_availability_change

            after_availability_change(product, was)
        return Response(OwnProductSerializer(product).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        """Gone for good, at the seller's own hand.

        A product nobody has enquired about carries no record worth keeping,
        and a shelf that only grows is a shelf nobody tidies. Withdrawing to
        draft is the softer action and it is a different endpoint.
        """
        _seller, product = _owned_product(request, pk)
        product.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class ProductPublishView(APIView):
    """Put a product up, or take it back down.

    Its own endpoint rather than a field on PATCH, so there is one place that
    explains why publishing can be refused — and so a careless client cannot
    publish a half-finished draft by sending the whole object back.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, pk):
        account, product = _owned_product(request, pk)
        refusal = publish_refusal(account, product)
        if refusal is not None:
            detail, code = refusal
            payload = {"detail": detail}
            if code == "free_limit":
                payload["code"] = code
            http = status.HTTP_409_CONFLICT if code == "free_limit" else status.HTTP_403_FORBIDDEN
            return Response(payload, status=http)
        publish(product)
        return Response(OwnProductSerializer(product).data)

    @extend_schema(responses={200: None})
    def delete(self, request, pk):
        """Withdraw: back to draft, keeping everything."""
        _seller, product = _owned_product(request, pk)
        if product.status == Product.Status.SUSPENDED:
            return Response(
                {"detail": _("This product was taken down by staff.")},
                status=status.HTTP_403_FORBIDDEN,
            )
        product.status = Product.Status.DRAFT
        product.save(update_fields=["status", "updated_at"])
        return Response(OwnProductSerializer(product).data)


@method_decorator(csrf_protect, name="dispatch")
class ProductPhotosView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(request=None, responses={201: None})
    def post(self, request, pk):
        _seller, product = _owned_product(request, pk)
        upload = request.FILES.get("image")
        if upload is None:
            return Response({"detail": _("Choose a picture.")}, status=status.HTTP_400_BAD_REQUEST)
        # It returns the refusal, it does not raise one. Wrapping this in a
        # try/except meant every check inside it passed silently and a PDF
        # was accepted as a photograph.
        refusal = validate_image_upload(upload)
        if refusal:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)

        # The size and content-type checks above both trust what the client
        # said. This is the one that does not: Pillow either reads the file
        # or it does not, and a .jpg that is really a PDF does not.
        if strip_exif(upload) is None:
            return Response(
                {"detail": _("That file is not an image we can read.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        upload.seek(0)

        if product.photos.count() >= MAX_PHOTOS_PER_PRODUCT:
            return Response(
                {
                    "detail": _("A product can have %(n)d pictures. Remove one first.")
                    % {"n": MAX_PHOTOS_PER_PRODUCT}
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            photo = ProductPhoto.objects.create(
                product=product,
                image=upload,
                uploaded_by=request.user,
                display_order=product.photos.count(),
            )
        return Response(
            ProductPhotoSerializer(photo, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


MAX_PENDING_PHOTOS = 12


@method_decorator(csrf_protect, name="dispatch")
class PendingPhotosView(APIView):
    """Photos for an item not saved yet: uploaded as they are taken, and
    attached when the item is (OwnProductsView, `photos`)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(request=None, responses={201: None})
    def post(self, request):
        from .models import PendingProductPhoto

        account = _account(request)
        upload = request.FILES.get("image")
        if upload is None:
            return Response({"detail": _("Choose a picture.")}, status=status.HTTP_400_BAD_REQUEST)
        refusal = validate_image_upload(upload)
        if refusal:
            return Response({"detail": refusal}, status=status.HTTP_400_BAD_REQUEST)
        if strip_exif(upload) is None:
            return Response(
                {"detail": _("That file is not an image we can read.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        upload.seek(0)
        if account.pending_photos.count() >= MAX_PENDING_PHOTOS:
            return Response(
                {"detail": _("Save the item first, then add more pictures.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        photo = PendingProductPhoto.objects.create(
            seller=account, image=upload, uploaded_by=request.user
        )
        return Response(
            {"id": photo.pk, "image": public_url(photo.image.url, request)},
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name="dispatch")
class PendingPhotoView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        photo = _account(request).pending_photos.filter(pk=pk).first()
        if photo is None:
            raise NotFound(_("No such picture."))
        photo.image.delete(save=False)
        photo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class ProductPhotoView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(responses={204: None})
    def delete(self, request, pk, photo_id):
        _seller, product = _owned_product(request, pk)
        photo = product.photos.filter(pk=photo_id).first()
        if photo is None:
            raise NotFound(_("No such picture."))
        photo.image.delete(save=False)
        photo.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------
# What a buyer sees


def over_free_limit(account):
    """Whether one more published product would pass the free shop's limit.

    Only while payments are on: with no way to buy the Shop plan, a limit
    would be a wall with no door. Products already up when the limit came in
    stay up; it only stops new ones.
    """
    from courses import paystack

    if not paystack.enabled() or plan_running(account) is not None:
        return False
    published = account.products.filter(status=Product.Status.PUBLISHED).count()
    return published >= settings.MARKETPLACE_FREE_PRODUCT_LIMIT


def _public_products():
    """The one queryset every public view reads.

    Written once so there is a single place to get the visibility rule wrong,
    rather than one per view. Each product says whether a boost is running
    for it and whether its shop is on the Shop plan, which is all the
    ordering and the "Sponsored" label need.
    """
    now = timezone.now()
    running = SellerPayment.objects.filter(
        status=PaymentStatus.PAID, starts_at__lte=now, ends_at__gt=now
    )
    return (
        Product.objects.visible()
        .select_related(
            "seller", "seller__area", "seller__area__region", "seller__provider", "trade"
        )
        .prefetch_related("photos", "options")
        .annotate(
            boosted=Exists(running.boosts().filter(product=OuterRef("pk"))),
            on_plan=Exists(running.plans().filter(seller=OuterRef("seller"))),
        )
    )


def _near(raw):
    """A point from "lat,lng", or None for anything that is not one in Ghana's
    neighbourhood. Loose bounds: a wrong point is a wrong sort, not a leak."""
    try:
        lat, lng = (float(part) for part in str(raw or "").split(","))
    except ValueError:
        return None
    if not (-5 <= lat <= 15 and -10 <= lng <= 10):
        return None
    return Point(lng, lat, srid=4326)


def _with_ratings(serializer_class, items, request, **kwargs):
    """Serialize products with every seller's rating fetched in one query."""
    from .reviews import fast_repliers, ratings_for

    items = list(items)
    sellers = {item.seller_id for item in items}
    context = {
        "request": request,
        "ratings": ratings_for(sellers),
        "fast": fast_repliers(sellers),
    }
    return serializer_class(items, many=True, context=context, **kwargs).data


def _flag(params, name):
    return (params.get(name) or "").lower() in {"1", "true", "yes", "on"}


def _price(raw):
    """A price bound from the query string, or None when it is not one."""
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() and value >= 0 else None


def _with_seller_rating(products):
    """Each product carries its shop's average rating and number of reviews
    (from shown reviews only), for the rating filter and the best-rated sort.
    Ratings are per shop: a buyer reviews the seller, not one product."""
    from django.db.models import Avg, Count, FloatField, IntegerField, Subquery
    from django.db.models.functions import Coalesce

    shown = SellerReview.objects.filter(
        seller=OuterRef("seller"), visibility=SellerReview.Visibility.SHOWN
    ).values("seller")
    return products.annotate(
        seller_rating=Subquery(
            shown.annotate(value=Avg("rating")).values("value")[:1], output_field=FloatField()
        ),
        seller_reviews=Coalesce(
            Subquery(
                shown.annotate(value=Count("pk")).values("value")[:1], output_field=IntegerField()
            ),
            0,
        ),
    )


def _filter_products(products, params):
    """The marketplace's filters, shared by the website, the app and anyone
    reading the API. Each is optional and they combine with AND.

    - sold_by: "trainers" (the shop is also a training workshop on the site)
      or "makers" (a shop with no workshop behind it).
    - workshop: a Provider id, its shop's products; seller: a shop's id.
    - min_price, max_price: in cedis, inclusive. Products with no price
      ("ask for the price") are left out once either is given.
    - pay_online: products a buyer can pay for here (the "Buy now" rule).
    - delivers: the seller set a delivery fee. verified: Fliiptech visited.
    - on_sale: a real reduction, the crossed-out price above the price.
    """
    from courses import paystack

    sold_by = params.get("sold_by")
    if sold_by == "trainers":
        products = products.filter(seller__provider__isnull=False)
    elif sold_by == "makers":
        products = products.filter(seller__provider__isnull=True)

    workshop = params.get("workshop") or ""
    if workshop.isdigit():
        products = products.filter(seller__provider_id=int(workshop))
    seller = params.get("seller") or ""
    if seller.isdigit():
        products = products.filter(seller_id=int(seller))

    low, high = _price(params.get("min_price")), _price(params.get("max_price"))
    if low is not None and high is not None and low > high:
        low, high = high, low
    if low is not None:
        products = products.filter(price__gte=low)
    if high is not None:
        products = products.filter(price__lte=high)

    if _flag(params, "delivers"):
        products = products.filter(seller__delivery_fee__isnull=False)
    if _flag(params, "verified"):
        products = products.filter(seller__verified_at__isnull=False)
    if _flag(params, "on_sale"):
        products = products.filter(
            price__isnull=False, was_price__isnull=False, was_price__gt=F("price")
        )
    if params.get("min_rating") or params.get("sort") == "rating":
        products = _with_seller_rating(products)
        try:
            least = float(params.get("min_rating") or 0)
        except ValueError:
            least = 0
        if least > 0:
            products = products.filter(seller_rating__gte=min(least, 5))

    if params.get("condition") in (Product.Condition.NEW, Product.Condition.USED):
        products = products.filter(condition=params["condition"])

    if _flag(params, "pay_online"):
        # ProductCardSerializer.get_buy_online, in SQL.
        if not paystack.enabled():
            return products.none()
        made_to_order = Q(availability=Product.Availability.MADE_TO_ORDER)
        if extras_on():
            made_to_order &= Q(seller__deposit_percent__gt=0)
        products = (
            products.filter(payable_q("seller__"), price__isnull=False)
            .filter(Q(availability=Product.Availability.AVAILABLE) | made_to_order)
            .exclude(seller__away_until__gte=timezone.localdate())
        )
    return products


def browse(params):
    """The marketplace's products for a set of query parameters: the
    filters, the search and the order. The list view, saved-search alerts
    and anything else that asks "what matches?" share it."""
    products = _public_products()

    trade = params.get("trade")
    if trade:
        products = products.filter(trade__slug=trade)

    # A whole group of trades (catalog TradeCategory).
    category = params.get("category")
    if category:
        products = products.filter(trade__category__slug=category)

    # One of the eight pictures at the top of the page (kinds.py).
    kind = params.get("kind")
    if kind:
        from .kinds import kind_q

        match = kind_q(kind)
        if match is not None:
            products = products.filter(match)

    area = params.get("area")
    if area:
        products = products.filter(seller__area__slug=area)

    region = params.get("region")
    if region:
        products = products.filter(seller__area__region__slug=region)

    # "Saved for later": the ids this browser kept, in any order.
    wanted = [part for part in (params.get("ids") or "").split(",") if part.isdigit()]
    if wanted:
        products = products.filter(pk__in=wanted[:50])

    availability = params.get("availability")
    if availability:
        products = products.filter(availability=availability)

    products = _filter_products(products, params)

    # Full-text search, so "bags" finds "bag" and a match in the name
    # ranks above one in the description; the plain substring match is
    # kept alongside it for part-words and names Postgres does not stem.
    query = (params.get("q") or "").strip()[:100]
    if query:
        vector = (
            SearchVector("name", weight="A", config="english")
            + SearchVector("seller__business_name", weight="B", config="english")
            + SearchVector("description", weight="C", config="english")
        )
        search = SearchQuery(query, search_type="websearch", config="english")
        # The match itself (the document @@ the query), not rank > 0:
        # Postgres ranks a document that does not match at 1e-20, so
        # "rank > 0" let every product through every search.
        products = products.annotate(document=vector, rank=SearchRank(vector, search)).filter(
            Q(document=search)
            | Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(seller__business_name__icontains=query)
        )

    near = _near(params.get("near"))
    if near is not None:
        products = products.annotate(distance=Distance("seller__area__centroid", near))

    # Sold-out items sort last rather than being hidden: seeing that a
    # maker's work goes is a reason to ask them, and hiding it makes a
    # busy shop look empty.
    products = products.annotate(
        gone=Case(
            When(availability=Product.Availability.SOLD_OUT, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )
    )
    sort = params.get("sort")
    if sort == "price":
        return products.order_by("gone", F("price").asc(nulls_last=True), "-created_at")
    if sort == "-price":
        return products.order_by("gone", F("price").desc(nulls_last=True), "-created_at")
    if sort == "newest":
        return products.order_by("gone", "-created_at")
    if sort == "rating":
        # Best rated first; more reviews break a tie, so one 5-star
        # review does not beat fifty 4.9s. Unrated shops come last.
        return products.order_by(
            "gone", F("seller_rating").desc(nulls_last=True), "-seller_reviews", "-created_at"
        )
    if sort == "nearest" and near is not None:
        return products.order_by("gone", F("distance").asc(nulls_last=True), "-created_at")
    # The default: Shop plan shops first, then the rest, newest first within
    # each. Boosted products are not simply put first: the list gives them
    # sponsored spots, at most one in every eight (ProductListView,
    # marketplace/promotion.py). A buyer who chose a sort gets that sort,
    # boosts or not; "Sponsored" still marks them.
    if query:
        # A search ranks by how well each product matches; boosts and
        # the plan still break ties.
        return products.order_by("gone", "-rank", "-on_plan", "-created_at")
    return products.order_by("gone", "-on_plan", "-created_at")


class ProductListView(ListAPIView):
    """Browse the marketplace. Filters mirror the training search's names so
    one set of query parameters is learned, not two."""

    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ProductCardSerializer

    def get_queryset(self):
        return browse(self.request.query_params)

    def list(self, request, *args, **kwargs):
        params = request.query_params
        # The default order gives boosted products sponsored spots, at most
        # one in every eight (marketplace/promotion.py). Not for a sort the
        # buyer chose, a saved list, or one shop's products.
        if not (params.get("sort") or params.get("ids") or params.get("seller")):
            response = self._slotted(request)
        else:
            page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
            response = self.get_paginated_response(
                _with_ratings(ProductCardSerializer, page, request)
            )
        if params.get("q") and params.get("page") in (None, "", "1"):
            from search.log import record

            record(params.get("q"), "market", response.data.get("count", 0), request)
        return response

    def _slotted(self, request):
        from rest_framework.utils.urls import remove_query_param, replace_query_param

        from .promotion import slotted_page

        page_size = self.paginator.get_page_size(request) or settings.REST_FRAMEWORK["PAGE_SIZE"]
        try:
            page = max(1, int(request.query_params.get("page") or 1))
        except ValueError:
            page = 1
        items, count = slotted_page(self.get_queryset(), page, page_size)
        url = request.build_absolute_uri()
        last = max(1, -(-count // page_size))
        return Response(
            {
                "count": count,
                "next": replace_query_param(url, "page", page + 1) if page < last else None,
                "previous": (
                    None
                    if page == 1
                    else (
                        remove_query_param(url, "page")
                        if page == 2
                        else replace_query_param(url, "page", page - 1)
                    )
                ),
                "results": _with_ratings(ProductCardSerializer, items, request),
            }
        )


class SponsoredProductsView(APIView):
    """Sponsored products for the home page: up to two (?limit=, at most
    four), picked at random from every product with a boost running, so
    each paying seller gets seen. Always shown labelled "Sponsored"."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request):
        from .promotion import HOME_SLOTS, sponsored

        try:
            limit = max(1, min(4, int(request.query_params.get("limit") or HOME_SLOTS)))
        except ValueError:
            limit = HOME_SLOTS
        products = sponsored(_public_products(), limit)
        return Response({"results": _with_ratings(ProductCardSerializer, products, request)})


class ProductDetailView(RetrieveAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ProductDetailSerializer
    lookup_field = "pk"

    def get_queryset(self):
        return _public_products()


class CourseToolsView(APIView):
    """ "Tools you need" for a course, as marketplace products.

    The ones the trainer chose, when they chose any; otherwise suggestions:
    products whose names match the course's own "what you need" lines, in
    the course's trades first. Its own endpoint rather than part of the
    cached course page, so a product selling out shows at once.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    SUGGESTIONS = 4

    @extend_schema(responses={200: None})
    def get(self, request, area_slug, slug):
        from courses.models import CourseOffer

        offers = (
            CourseOffer.objects.select_related("provider")
            .filter(provider__area__slug=area_slug, provider__slug=slug)
            .order_by("created_at", "pk")
        )
        # ?course=<slug>: one of the centre's other online courses.
        wanted = request.query_params.get("course") or ""
        offer = offers.first()
        if wanted and offer is not None:
            offer = offers.exclude(pk=offer.pk).filter(slug=wanted).first()
        if offer is None:
            return Response({"chosen": False, "tools": [], "products": []})
        tools = [line.strip(" -•\t") for line in offer.tools.splitlines() if line.strip(" -•\t")]

        chosen = list(_public_products().filter(pk__in=offer.tool_products.values("pk")))
        if chosen:
            products = sorted(chosen, key=lambda product: product.availability == "sold_out")
        else:
            products = self._suggest(offer, tools)
        return Response(
            {
                "chosen": bool(chosen),
                "tools": tools[:20],
                "products": _with_ratings(ProductCardSerializer, products, request),
            }
        )

    def _suggest(self, offer, tools):
        if not tools:
            return []
        query = Q()
        for line in tools[:8]:
            words = [word for word in line.split() if len(word) > 2][:4]
            if words:
                query |= Q(name__icontains=" ".join(words)) | Q(name__icontains=words[0])
        if not query:
            return []
        trades = set(offer.provider.programmes.values_list("trade_id", flat=True))
        matches = (
            _public_products()
            .filter(query)
            .exclude(availability=Product.Availability.SOLD_OUT)
            .annotate(
                same_trade=Case(
                    When(trade_id__in=trades, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                ),
                own_shop=Case(
                    When(seller__provider_id=offer.provider_id, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                ),
            )
            .order_by("own_shop", "same_trade", "-boosted", "-created_at")
        )
        return list(matches[: self.SUGGESTIONS])


class TrainerShopsView(APIView):
    """Training workshops that also sell: the shops with a workshop behind
    them, most products first, each with a cover photo and its count.

    The marketplace's strongest promise is "made by somebody who teaches it",
    and this is where a buyer sees who those people are.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    LIMIT = 12

    @extend_schema(responses={200: None})
    def get(self, request):
        from django.db.models import Count

        visible = Product.objects.visible()
        sellers = list(
            SellerAccount.objects.filter(provider__isnull=False, products__in=visible)
            .annotate(
                product_count=Count("products", filter=Q(products__in=visible), distinct=True)
            )
            .select_related("area", "area__region", "provider", "provider__area")
            .order_by("-product_count", "business_name")[: self.LIMIT]
        )
        covers = {}
        for product in (
            _public_products().filter(seller__in=sellers).order_by("-boosted", "-created_at")
        ):
            if product.seller_id not in covers:
                first = next(iter(product.photos.all()), None)
                covers[product.seller_id] = (
                    public_url(first.image.url, request) if first and first.image else None
                )
        counts = {seller.pk: seller.product_count for seller in sellers}
        cards = SellerCardSerializer(sellers, many=True, context={"request": request}).data
        for card in cards:
            card["photo"] = covers.get(card["id"])
            card["product_count"] = counts[card["id"]]
        return Response({"results": cards})


class ShopsView(APIView):
    """Every shop with something on show, for the marketplace's Shops view:
    shops with a training workshop behind them first (their strongest
    promise, "made by somebody who teaches it"), then the most items. Each
    card has up to four of its product photos, its count and whether a
    trainer runs it. ?limit= keeps it short for a row (at most 60)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    PHOTOS = 4

    @extend_schema(responses={200: None})
    def get(self, request):
        from django.db.models import BooleanField, Case, Count, Value, When

        try:
            limit = max(1, min(60, int(request.query_params.get("limit") or 60)))
        except ValueError:
            limit = 60
        visible = Product.objects.visible()
        sellers = list(
            SellerAccount.objects.filter(products__in=visible)
            .annotate(
                product_count=Count("products", filter=Q(products__in=visible), distinct=True),
                is_trainer=Case(
                    When(provider__isnull=False, then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField(),
                ),
            )
            .select_related("area", "area__region", "provider", "provider__area")
            .order_by("-is_trainer", "-product_count", "business_name")[:limit]
        )
        photos = {seller.pk: [] for seller in sellers}
        for product in (
            _public_products().filter(seller__in=sellers).order_by("-boosted", "-created_at")
        ):
            first = next(iter(product.photos.all()), None)
            shelf = photos[product.seller_id]
            if first and first.image and len(shelf) < self.PHOTOS:
                shelf.append(public_url(first.image.url, request))
        extra = {seller.pk: seller for seller in sellers}
        cards = SellerCardSerializer(sellers, many=True, context={"request": request}).data
        for card in cards:
            seller = extra[card["id"]]
            card["photos"] = photos[seller.pk]
            card["photo"] = photos[seller.pk][0] if photos[seller.pk] else None
            card["product_count"] = seller.product_count
            card["is_trainer"] = seller.is_trainer
        return Response({"results": cards})


class HeroShopsView(APIView):
    """Shops for the home page's slideshow: up to five (?limit=, at most five)
    with at least HERO_MIN_ITEMS items on show and a photo, shops with a
    training workshop behind them first. Which ones turns every hour, so each
    shop gets its turn, and within the hour every visitor sees the same ones.
    Each comes with one photo: its newest product's first (a boosted one's,
    if any)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    HERO_MIN_ITEMS = 3

    @extend_schema(responses={200: None})
    def get(self, request):
        import random

        from django.db.models import Count

        from .promotion import _hour_seed

        try:
            limit = max(1, min(5, int(request.query_params.get("limit") or 5)))
        except ValueError:
            limit = 5
        visible = Product.objects.visible()
        rows = list(
            SellerAccount.objects.filter(products__in=visible)
            .annotate(
                product_count=Count("products", filter=Q(products__in=visible), distinct=True),
                pictured=Exists(
                    ProductPhoto.objects.filter(
                        product__seller=OuterRef("pk"), product__in=visible
                    ).exclude(image="")
                ),
            )
            .filter(product_count__gte=self.HERO_MIN_ITEMS, pictured=True)
            .values_list("pk", "provider_id", "product_count")
        )
        counts = {pk: count for pk, _provider, count in rows}
        trainers = sorted(pk for pk, provider, _count in rows if provider is not None)
        others = sorted(pk for pk, provider, _count in rows if provider is None)
        turn = random.Random(_hour_seed())
        turn.shuffle(trainers)
        turn.shuffle(others)
        chosen = (trainers + others)[:limit]

        sellers = {
            seller.pk: seller
            for seller in SellerAccount.objects.filter(pk__in=chosen).select_related(
                "area", "area__region", "provider", "provider__area"
            )
        }
        photo = {}
        for product in (
            _public_products().filter(seller__in=chosen).order_by("-boosted", "-created_at")
        ):
            if product.seller_id in photo:
                continue
            first = next((p for p in product.photos.all() if p.image), None)
            if first:
                photo[product.seller_id] = public_url(first.image.url, request)
        ordered = [sellers[pk] for pk in chosen if pk in sellers and pk in photo]
        cards = SellerCardSerializer(ordered, many=True, context={"request": request}).data
        for card, seller in zip(cards, ordered, strict=True):
            card["photo"] = photo[seller.pk]
            card["product_count"] = counts[seller.pk]
            card["is_trainer"] = seller.provider_id is not None
        return Response({"results": cards})


class SellerDetailView(APIView):
    """A seller's shop front: who they are, and everything of theirs on sale."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        seller = (
            SellerAccount.objects.select_related("area", "area__region", "provider")
            .filter(pk=pk)
            .first()
        )
        # A seller nobody may see is a 404, not an empty shop: an empty shop
        # confirms the account exists.
        if seller is None or not seller.may_sell:
            raise NotFound(_("No such seller."))
        products = _public_products().filter(seller=seller).order_by("-boosted", "-created_at")
        plan = plan_running(seller)
        reviews = seller.reviews.filter(visibility=SellerReview.Visibility.SHOWN)[:20]
        return Response(
            {
                "seller": SellerCardSerializer(seller, context={"request": request}).data,
                "products": ProductCardSerializer(
                    products, many=True, context={"request": request}
                ).data,
                # Shop plan benefits, shown only while the plan is running.
                "on_plan": plan is not None,
                "banner": (
                    public_url(seller.banner.url, request) if plan and seller.banner else None
                ),
                "reviews": PublicReviewSerializer(reviews, many=True).data,
                # Where to collect, for the checkout's "Collect" choice.
                "pickup": pickup_point(seller),
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class ProductEnquiryCreateView(APIView):
    """Ask a seller about a product.

    Anyone can, with no account — but not with no proof. The number has to
    have been verified by this browser, which is the same bargain the
    training enquiry makes and, deliberately, the *same* session trust: a
    buyer who asked about a welding course an hour ago does not type another
    code to ask about a bag. One verification, both pillars.

    Why verified at all, when it is only a question? Because the seller is
    told on WhatsApp by a member of staff, and an unverified form is a way to
    have Fliiptech send messages to strangers on somebody else's behalf.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(request=ProductEnquiryInputSerializer, responses={201: None})
    def post(self, request, pk):
        serializer = ProductEnquiryInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]

        product = _public_products().filter(pk=pk).first()
        if product is None:
            raise NotFound(_("No such product."))

        if not phone_vouched_for(request, phone):
            return Response(
                {"detail": _("Verify this phone number before asking about a product.")},
                status=status.HTTP_403_FORBIDDEN,
            )

        if is_ratelimited(
            request,
            group="product-enquiry",
            key=ratelimit_client_ip,
            rate="10/h",
            increment=True,
        ):
            return Response(
                {"detail": _("Too many enquiries. Try again later.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        from .chat import account_for_chat, open_product_chat

        message = serializer.validated_data.get("message", "")
        with transaction.atomic():
            enquiry = ProductEnquiry.objects.create(
                seller=product.seller,
                product=product,
                # Kept as text as well as a link, so the row still says what
                # it was about after the seller tidies the product away.
                product_name=product.name,
                buyer_phone=phone,
                buyer_name=serializer.validated_data.get("name", ""),
                message=message,
                phone_verified_at=timezone.now(),
            )
            # The question goes into the chat with the shop, which tells the
            # seller at once (in the app, or by text) and keeps both numbers
            # private. The row above is what the marketplace counts.
            account = account_for_chat(request, phone, enquiry.phone_verified_at)
            conversation = None
            if account is not None:
                if serializer.validated_data.get("name") and not account.display_name:
                    account.display_name = serializer.validated_data["name"][:120]
                    account.save(update_fields=["display_name", "updated_at"])
                conversation = open_product_chat(
                    product, account, message.strip() or _("Is this still available?")
                )
            else:
                # A switched-off account cannot chat: the old way, a text
                # with the buyer's number, so the seller still hears of it.
                transaction.on_commit(lambda: seller_messages.text_enquiry(enquiry))
            # Staff see it straight away without a chat, or after a day with
            # no reply in one (seller_messages.alerts_waiting).
            seller_messages.queue_enquiry_alert(enquiry)

        return Response(
            {
                "reference_code": enquiry.reference_code,
                "conversation_id": conversation.pk if conversation else None,
                "detail": (
                    _("Your question is in your messages. The seller will reply there.")
                    if conversation
                    else _("Your question has been sent. The seller will be told.")
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class OwnEnquiriesView(APIView):
    """The questions people have asked this seller.

    Read-only, and scoped to the signed-in seller. Spam is left out: staff
    marked it spam, and showing a seller the thing staff decided to shield
    them from would undo the decision.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveSeller]

    @extend_schema(responses={200: None})
    def get(self, request):
        account = _account(request)
        enquiries = (
            account.enquiries.filter(state=ProductEnquiry.State.SENT)
            .prefetch_related("alerts")
            .order_by("-created_at")[:100]
        )
        chats = {
            str(phone): pk
            for phone, pk in Conversation.objects.filter(
                seller=account, buyer__isnull=False
            ).values_list("buyer__phone", "pk")
        }
        return Response(
            {
                "results": OwnEnquirySerializer(
                    enquiries, many=True, context={"request": request, "chats": chats}
                ).data
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class SellerLogoutView(APIView):
    """End the session.

    Its own view rather than reusing the trainer's, which is generic enough
    to work: a seller posting to /api/trainer/logout/ reads as a mistake, and
    the next person to touch either would have to work out whether it was.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        logout(request._request)
        return Response({"authenticated": False, "seller": None})
