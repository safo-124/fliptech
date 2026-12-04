"""What the marketplace sends and accepts.

Two audiences, two shapes. A buyer browsing gets what is on the label and
nothing about the seller's account; a seller reading their own shelf gets the
draft and taken-down rows too, plus the staff note explaining a takedown —
which is the one piece of staff writing they are meant to see.
"""

from drf_spectacular.utils import extend_schema_field
from phonenumber_field.serializerfields import PhoneNumberField
from rest_framework import serializers

from core.media import public_url
from providers.trainer_serializers import RejectUnknownFieldsMixin

from .fees import shown_price
from .models import (
    DiscountCode,
    Order,
    OrderItem,
    Product,
    ProductEnquiry,
    ProductOption,
    ProductPhoto,
    ProductReport,
    SellerAccount,
    SellerReview,
)
from .rules import collect_percent, delivers, deposit_percent, made_to_order_buyable


class SellerOTPVerifySerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    challenge_id = serializers.UUIDField()
    phone = PhoneNumberField()
    code = serializers.CharField(min_length=4, max_length=8, trim_whitespace=True)


class ProductPhotoSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_image(self, obj):
        # Not the plain ImageField: DRF would build the URL from the request,
        # and a server-rendered request arrives on loopback. See core/media.py.
        return public_url(obj.image.url, self.context.get("request")) if obj.image else None

    class Meta:
        model = ProductPhoto
        fields = ["id", "image", "caption", "display_order"]


class SellerCardSerializer(serializers.ModelSerializer):
    """The seller as a buyer sees them: a name, a place, and whether there is
    a workshop behind them.

    No phone number. Contacting a seller goes through a route that can be
    counted and moderated, and printing the number on the page would route
    around it — and hand every scraper a list of Ghanaian mobile numbers.
    """

    area = serializers.CharField(source="area.name", read_only=True)
    area_slug = serializers.CharField(source="area.slug", read_only=True)
    region = serializers.CharField(source="area.region.name", read_only=True)
    workshop = serializers.SerializerMethodField()
    rating = serializers.SerializerMethodField()
    replies_fast = serializers.SerializerMethodField()
    verified = serializers.SerializerMethodField()
    away_until = serializers.SerializerMethodField()
    away_note = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DateField(allow_null=True))
    def get_away_until(self, obj):
        """Only while it is still ahead: a past date is not "away"."""
        return obj.away_until.isoformat() if obj.is_away else None

    @extend_schema_field(serializers.CharField())
    def get_away_note(self, obj):
        return obj.away_note if obj.is_away else ""

    @extend_schema_field(serializers.BooleanField())
    def get_replies_fast(self, obj):
        """The "usually replies within a day" badge (marketplace/reviews.py)."""
        from .reviews import fast_repliers

        fast = self.context.get("fast")
        if fast is None:
            fast = fast_repliers([obj.pk])
        return obj.pk in fast

    @extend_schema_field(serializers.BooleanField())
    def get_verified(self, obj):
        """A member of staff visited and saw the work being made."""
        return obj.verified_at is not None

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_rating(self, obj):
        """{"average", "count"} from buyers' reviews, or None with none yet.

        A list passes every seller's rating in the context, worked out in
        one query; anything else asks for this one.
        """
        from .reviews import rating_for

        ratings = self.context.get("ratings")
        if ratings is not None:
            return ratings.get(obj.pk)
        return rating_for(obj)

    student_discount = serializers.SerializerMethodField()

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_student_discount(self, obj):
        """Percent off for the workshop's own trainees, shown to everyone so a
        trainee knows to sign in; only a shop that is a workshop has one."""
        return obj.student_discount_percent if obj.provider_id else None

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_workshop(self, obj):
        """The training listing, when this seller is also a workshop.

        It is the strongest thing a buyer can be told: this is not an
        anonymous account, it is a place with an address that Fliiptech may
        have visited, and here is the page.
        """
        if not obj.provider_id:
            return None
        provider = obj.provider
        return {
            "name": provider.name,
            "slug": provider.slug,
            "area_slug": provider.area.slug,
        }

    class Meta:
        model = SellerAccount
        fields = [
            "id",
            "business_name",
            "about",
            "area",
            "area_slug",
            "region",
            "workshop",
            "rating",
            "replies_fast",
            "verified",
            "delivery_fee",
            "delivery_area",
            "deposit_percent",
            "student_discount",
            "collect_deposit_percent",
            "level",
            "away_until",
            "away_note",
        ]

    def to_representation(self, instance):
        """Delivery and the extras only while they are switched on
        (marketplace/rules.py); the seller's own settings are kept."""
        data = super().to_representation(instance)
        if not delivers(instance):
            data["delivery_fee"] = None
            data["delivery_area"] = ""
        data["deposit_percent"] = deposit_percent(instance)
        data["collect_deposit_percent"] = collect_percent(instance)
        return data


class ProductCardSerializer(serializers.ModelSerializer):
    """A product in a list. One photo, not the gallery."""

    seller = SellerCardSerializer(read_only=True)
    trade = serializers.SerializerMethodField()
    photo = serializers.SerializerMethodField()
    sponsored = serializers.SerializerMethodField()
    distance_km = serializers.SerializerMethodField()
    buy_online = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    was_price = serializers.SerializerMethodField()
    protection = serializers.SerializerMethodField()

    few_left = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_price(self, obj):
        """What a buyer pays: the seller's price, with buyer protection on
        top where the buyer pays it (fees.py)."""
        price = shown_price(obj.price, obj.seller)
        return f"{price:.2f}" if price is not None else None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_protection(self, obj):
        """The buyer protection in that price, for "incl. GH₵2.00 buyer
        protection"; None where there is none."""
        shown = shown_price(obj.price, obj.seller)
        if shown is None or shown == obj.price:
            return None
        return f"{shown - obj.price:.2f}"

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_few_left(self, obj):
        """ "Only 3 left", when the seller counts stock and few remain."""
        return obj.stock if obj.stock is not None and 0 < obj.stock <= 5 else None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_was_price(self, obj):
        """The crossed-out price, only when it is really higher."""
        if obj.was_price and obj.price is not None and obj.was_price > obj.price:
            return f"{shown_price(obj.was_price, obj.seller):.2f}"
        return None

    @extend_schema_field(serializers.BooleanField())
    def get_sponsored(self, obj):
        """A boost is running. Shown as "Sponsored" so nobody mistakes a paid
        place at the top for the best product."""
        boosted = getattr(obj, "boosted", None)
        if boosted is None:
            from .models import SellerPayment

            return SellerPayment.objects.running().boosts().filter(product=obj).exists()
        return bool(boosted)

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_distance_km(self, obj):
        """How far the seller's area is, when the buyer said where they are."""
        distance = getattr(obj, "distance", None)
        return round(distance.km, 1) if distance is not None else None

    @extend_schema_field(serializers.BooleanField())
    def get_buy_online(self, obj):
        """Whether "Buy now" is offered: payments on, the seller can be
        paid and is not away, a price to pay, and something ready now, or
        made to order by a seller who takes deposits."""
        from courses import paystack

        seller = obj.seller
        sellable = obj.availability == Product.Availability.AVAILABLE or (
            obj.availability == Product.Availability.MADE_TO_ORDER and made_to_order_buyable(seller)
        )
        return bool(
            paystack.enabled()
            and seller.takes_payments
            and not seller.is_away
            and obj.price
            and sellable
        )

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_trade(self, obj):
        if not obj.trade_id:
            return None
        return {"name": obj.trade.name, "slug": obj.trade.slug, "colour": obj.trade.colour}

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_photo(self, obj):
        first = next(iter(obj.photos.all()), None)
        if first is None or not first.image:
            return None
        return public_url(first.image.url, self.context.get("request"))

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "price",
            "was_price",
            "protection",
            "availability",
            "condition",
            "few_left",
            "trade",
            "photo",
            "seller",
            "sponsored",
            "distance_km",
            "buy_online",
            "created_at",
            # The sitemap's last-changed date, so search engines come back
            # to a product whose price or stock changed.
            "updated_at",
        ]


class ProductOptionSerializer(serializers.ModelSerializer):
    label = serializers.CharField(max_length=80)

    class Meta:
        model = ProductOption
        fields = ["id", "label", "price", "available"]


def pickup_point(seller):
    """Where to collect, when the shop is a training workshop: the workshop's
    own address, directions and map point, which the site already shows and
    staff may have visited. None for a shop with no workshop, which arranges
    collection with the buyer."""
    provider = seller.provider if seller.provider_id else None
    if provider is None:
        return None
    return {
        "name": provider.name,
        "address": provider.address,
        "directions": provider.directions,
        "area": provider.area.name,
        "lat": provider.location.y if provider.location else None,
        "lng": provider.location.x if provider.location else None,
        "workshop_path": f"/{provider.area.slug}/{provider.slug}",
    }


class ProductDetailSerializer(ProductCardSerializer):
    photos = ProductPhotoSerializer(many=True, read_only=True)
    options = serializers.SerializerMethodField()
    pickup = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_pickup(self, obj):
        return pickup_point(obj.seller)

    @extend_schema_field(ProductOptionSerializer(many=True))
    def get_options(self, obj):
        """Each option with the price a buyer pays for it."""
        return [
            {
                "id": option.id,
                "label": option.label,
                "price": f"{shown_price(option.price if option.price is not None else obj.price, obj.seller):.2f}"  # noqa: E501
                if (option.price is not None or obj.price is not None)
                else None,
                "available": option.available,
            }
            for option in obj.options.all()
        ]

    class Meta(ProductCardSerializer.Meta):
        fields = [
            *ProductCardSerializer.Meta.fields,
            "description",
            "photos",
            "options",
            "pickup",
            "make_days",
        ]


# --------------------------------------------------------------------------
# The seller's own view


class CedisField(serializers.DecimalField):
    """A price as a seller types it: "1,200", "GH₵ 1 200", "1200.50".

    Commas, spaces and the currency are dropped before it is read as a
    number. Empty means no price, which the shop shows as "Ask for price".
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("max_digits", 10)
        kwargs.setdefault("decimal_places", 2)
        kwargs.setdefault("min_value", 0)
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if data is None:
            return None
        text = str(data).strip()
        for noise in ("GH₵", "GHS", "GH¢", "₵", "cedis", "cedi", ",", " ", "\u00a0"):
            text = text.replace(noise, "")
        if not text:
            return None
        return super().to_internal_value(text)


class OwnProductSerializer(serializers.ModelSerializer):
    """A product as its owner sees and edits it.

    `status` is read-only here on purpose. Publishing and withdrawing are
    their own endpoints: a PATCH that can flip status means a careless client
    publishes a half-finished draft, and it gives the seller no single place
    where the rule about confirmation is explained.
    """

    photos = ProductPhotoSerializer(many=True, read_only=True)
    options = ProductOptionSerializer(many=True, read_only=True)
    price = CedisField()
    was_price = CedisField()
    status = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    visible = serializers.SerializerMethodField()

    tips = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_tips(self, obj):
        """What would most help this listing sell, as keys the dashboard
        words. Empty: nothing obvious to fix."""
        tips = []
        photos = len(obj.photos.all())
        if photos == 0:
            tips.append("add_photo")
        elif photos == 1:
            tips.append("more_photos")
        if obj.price is None:
            tips.append("add_price")
        if len(obj.description.strip()) < 40:
            tips.append("describe")
        if not obj.trade_id and not obj.trade_other:
            tips.append("trade")
        return tips

    @extend_schema_field(serializers.BooleanField())
    def get_visible(self, obj):
        """Whether a buyer can actually see it, which is not the same as
        'published'. A published product whose seller cannot sell (switched off,
        declined, shop unfinished) is invisible, and the dashboard has to be
        able to say so."""
        return obj.status == Product.Status.PUBLISHED and obj.seller.may_sell

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "price",
            "was_price",
            "trade",
            "trade_other",
            "availability",
            "condition",
            "stock",
            "make_days",
            "options",
            "status",
            "status_label",
            "staff_note",
            "visible",
            "tips",
            "photos",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["slug", "staff_note", "created_at", "updated_at"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Give the product a name.")
        return value

    def validate(self, attrs):
        # A listed trade, or none with the seller's own words ("Other").
        if attrs.get("trade") is not None:
            attrs["trade_other"] = ""
        elif "trade_other" in attrs:
            typed = " ".join((attrs.get("trade_other") or "").split())
            if typed and (len(typed) < 3 or not any(ch.isalpha() for ch in typed)):
                raise serializers.ValidationError(
                    {"trade_other": "Say what the trade is, for example Shoe making."}
                )
            attrs["trade_other"] = typed
        return attrs


class SellerProfileSerializer(serializers.ModelSerializer):
    """The seller's own account, as the dashboard reads and writes it."""

    workshop = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_workshop(self, obj):
        """The training listing this shop is, for bundles and student prices.

        trade_id is the trade the workshop teaches (its first active course),
        so a new item in a workshop's shop starts in that trade.
        """
        if not obj.provider_id:
            return None
        programme = (
            obj.provider.programmes.filter(is_active=True).order_by("pk").only("trade_id").first()
        )
        return {
            "name": obj.provider.name,
            "slug": obj.provider.slug,
            "area_slug": obj.provider.area.slug,
            "trade_id": programme.trade_id if programme else None,
        }

    phone = serializers.CharField(read_only=True)
    approval_status = serializers.CharField(read_only=True)
    approval_note = serializers.CharField(read_only=True)
    may_sell = serializers.BooleanField(read_only=True)
    ready_to_sell = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_ready_to_sell(self, obj):
        """What is still missing, as a list the dashboard can print.

        Empty means nothing is left on the seller's side. It deliberately
        reports the confirmation separately from the form, because one is
        their work and the other is a wait.
        """
        missing = []
        if not obj.business_name:
            missing.append("business_name")
        if not obj.area_id:
            missing.append("area")
        return missing

    buyer_fee_percent = serializers.SerializerMethodField()

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_buyer_fee_percent(self, obj):
        """Buyer protection added on top of this shop's prices, so the
        product form can say "Buyers see GH₵22"; None when buyers pay the
        shop's own price (fees.py)."""
        from django.conf import settings

        from .fees import charges_buyer

        return settings.MARKETPLACE_COMMISSION_PERCENT if charges_buyer(obj) else None

    def validate_business_name(self, value):
        from core.placeholders import name_problem

        problem = name_problem(value)
        if problem:
            raise serializers.ValidationError(problem)
        return value.strip()

    def validate_student_discount_percent(self, value):
        if value and not (self.instance and self.instance.provider_id):
            raise serializers.ValidationError(
                "Student prices are for shops that are training workshops on the site."
            )
        return value

    class Meta:
        model = SellerAccount
        fields = [
            "phone",
            "email",
            "business_name",
            "about",
            "area",
            "approval_status",
            "approval_note",
            "may_sell",
            "ready_to_sell",
            "delivery_fee",
            "delivery_area",
            "deposit_percent",
            "student_discount_percent",
            "collect_deposit_percent",
            "id_status",
            "level",
            "takes_payments",
            "buyer_fee_percent",
            "workshop",
            "away_until",
            "away_note",
            "verified_at",
        ]
        read_only_fields = ["phone", "email", "verified_at", "id_status", "level", "takes_payments"]


class ProductEnquiryInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    """What a buyer sends when they ask about something.

    The phone is here and not taken from the session, because the session
    holds every number this browser has proved and the caller has to say
    which of them is asking. The view checks it against that list.
    """

    phone = PhoneNumberField()
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    message = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class OwnEnquirySerializer(serializers.ModelSerializer):
    """An enquiry as the seller who received it sees it.

    `told` is here because it is the honest thing to show. A seller looking
    at a question they have not answered deserves to know whether it ever
    reached their phone — the alternative is them feeling slow about a
    message nobody passed on.
    """

    told = serializers.SerializerMethodField()
    reply_url = serializers.SerializerMethodField()

    @extend_schema_field(serializers.BooleanField())
    def get_told(self, obj):
        if self.get_conversation_id(obj):
            # A question in the chat reached the seller when it was asked.
            return True
        notice = next(iter(obj.alerts.all()), None)
        return bool(notice and notice.sent_at)

    conversation_id = serializers.SerializerMethodField()

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_reply_url(self, obj):
        from .seller_messages import seller_to_buyer

        return seller_to_buyer(obj)

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_conversation_id(self, obj):
        """The chat with this buyer, from the view's {phone: chat id}."""
        return self.context.get("chats", {}).get(str(obj.buyer_phone))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data["conversation_id"]:
            # They asked in the chat: the reply goes there, and their number
            # is theirs to share.
            data["buyer_phone"] = None
            data["reply_url"] = None
        return data

    class Meta:
        model = ProductEnquiry
        fields = [
            "id",
            "reference_code",
            "product",
            "product_name",
            "buyer_phone",
            "buyer_name",
            "message",
            "told",
            "reply_url",
            "conversation_id",
            "replied_at",
            "created_at",
        ]


# --------------------------------------------------------------------------
# Reviews and orders


class PublicReviewSerializer(serializers.ModelSerializer):
    """A review as anyone sees it: a first name at most, never the phone."""

    buyer_name = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_buyer_name(self, obj):
        return (obj.buyer_name or "").split(" ")[0][:40]

    class Meta:
        model = SellerReview
        fields = ["id", "rating", "comment", "bought", "product_name", "buyer_name", "created_at"]


class ReviewInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=600, required=False, allow_blank=True)
    bought = serializers.BooleanField(required=False, default=False)


class BasketItemSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    product = serializers.IntegerField()
    option = serializers.IntegerField(required=False, allow_null=True)
    quantity = serializers.IntegerField(min_value=1, max_value=20, default=1)


class BasketSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    """What is being priced: items from one seller, how it is handed over,
    and a discount code. Used to show the total before paying."""

    items = BasketItemSerializer(many=True, required=False)
    # One product, the Buy now on a product page. Turned into `items`.
    option = serializers.IntegerField(required=False, allow_null=True)
    quantity = serializers.IntegerField(min_value=1, max_value=20, required=False)
    fulfilment = serializers.ChoiceField(choices=Order.Fulfilment.choices, default="pickup")
    code = serializers.CharField(max_length=30, required=False, allow_blank=True)
    # Pay part online now and the rest in cash on collection, where the
    # seller offers it (SellerAccount.collect_deposit_percent).
    pay_at_collection = serializers.BooleanField(required=False, default=False)


class OrderInputSerializer(BasketSerializer):
    """What a buyer sends to pay. The phone must already be verified in
    this browser, as for asking a question."""

    phone = PhoneNumberField()
    name = serializers.CharField(max_length=120)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["fulfilment"] == Order.Fulfilment.DELIVERY and not attrs.get("note", "").strip():
            raise serializers.ValidationError({"note": "Say where it should be delivered."})
        return attrs


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = ["product", "product_name", "option_label", "unit_price", "quantity"]


class OrderSerializer(serializers.ModelSerializer):
    """An order, as its buyer or its seller sees it."""

    items = OrderItemSerializer(many=True, read_only=True)
    deposit = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()
    delivery = serializers.SerializerMethodField()
    discount = serializers.SerializerMethodField()
    protected = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_delivery(self, obj):
        return f"{obj.delivery_pesewas / 100:.2f}"

    @extend_schema_field(serializers.CharField())
    def get_discount(self, obj):
        return f"{obj.discount_pesewas / 100:.2f}"

    @extend_schema_field(serializers.BooleanField())
    def get_protected(self, obj):
        """Buyer protection: the seller is paid once the buyer has it."""
        return obj.payout != Order.Payout.SPLIT

    report_by = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_report_by(self, obj):
        """The returns window (fliiptech.com/returns): while the money is still
        held after the handover, until it goes to the seller. Null before the
        handover, once the buyer has confirmed, or with nothing held."""
        if obj.payout != Order.Payout.HELD or obj.stage != Order.Stage.DELIVERED:
            return None
        if obj.delivered_at is None:
            return None
        from datetime import timedelta

        from django.conf import settings

        return obj.delivered_at + timedelta(days=settings.MARKETPLACE_RELEASE_DAYS)

    amount = serializers.SerializerMethodField()
    commission = serializers.SerializerMethodField()
    buyer_fee = serializers.SerializerMethodField()
    buyer_phone = serializers.CharField(read_only=True)
    seller_name = serializers.CharField(source="seller.business_name", read_only=True)
    # For "Message the seller" on the buyer's order page.
    seller_id = serializers.IntegerField(read_only=True)
    seller_phone = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_amount(self, obj):
        """The whole order: the deposit and the balance together."""
        return f"{obj.total_pesewas / 100:.2f}"

    @extend_schema_field(serializers.CharField())
    def get_deposit(self, obj):
        return f"{obj.amount_pesewas / 100:.2f}"

    @extend_schema_field(serializers.CharField())
    def get_balance(self, obj):
        return f"{obj.balance_pesewas / 100:.2f}"

    @extend_schema_field(serializers.CharField())
    def get_commission(self, obj):
        """What the seller gave up: Fliiptech's share out of their prices
        (0 when the buyer paid it as buyer protection)."""
        return f"{obj.seller_commission_pesewas / 100:.2f}"

    @extend_schema_field(serializers.CharField())
    def get_buyer_fee(self, obj):
        """Buyer protection the buyer paid on top of the seller's prices."""
        return f"{obj.buyer_fee_pesewas / 100:.2f}"

    pickup = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_pickup(self, obj):
        """The workshop to collect from, for a paid order the buyer collects."""
        if obj.status != "paid" or obj.fulfilment != Order.Fulfilment.PICKUP:
            return None
        return pickup_point(obj.seller)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_seller_phone(self, obj):
        # Only once paid: the buyer needs it to arrange the handover, and an
        # unpaid order is not a reason to hand out a seller's number.
        return str(obj.seller.phone) if obj.status == "paid" else None

    class Meta:
        model = Order
        fields = [
            "reference",
            "product",
            "product_name",
            "unit_price",
            "quantity",
            "amount",
            "commission",
            "buyer_fee",
            "currency",
            "buyer_name",
            "buyer_phone",
            "fulfilment",
            "note",
            "items",
            "plan",
            "deposit",
            "balance",
            "balance_status",
            "ready_at",
            "delivery",
            "discount",
            "discount_code",
            "status",
            "stage",
            "payout",
            "protected",
            "report_by",
            "problem",
            "problem_at",
            "problem_reply",
            "problem_replied_at",
            "seller_name",
            "seller_id",
            "seller_phone",
            "pickup",
            "paid_at",
            "delivered_at",
            "received_at",
            "created_at",
        ]


class DiscountCodeSerializer(serializers.ModelSerializer):
    def validate_code(self, value):
        value = "".join(value.split()).upper()
        if not value.isalnum():
            raise serializers.ValidationError("Use letters and numbers only, like SALE10.")
        return value

    class Meta:
        model = DiscountCode
        fields = ["id", "code", "percent", "ends_on", "active", "uses"]
        read_only_fields = ["uses"]


class ProductReportInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    reason = serializers.ChoiceField(choices=ProductReport.Reason.choices)
    details = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    phone = PhoneNumberField(required=False, allow_null=True)


class QuoteInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    trade = serializers.SlugField()
    area = serializers.SlugField(required=False, allow_blank=True)
    title = serializers.CharField(max_length=160)
    details = serializers.CharField(max_length=2000)
    quantity = serializers.CharField(max_length=60, required=False, allow_blank=True)
    budget = serializers.CharField(max_length=60, required=False, allow_blank=True)
    needed_by = serializers.DateField(required=False, allow_null=True)
    name = serializers.CharField(max_length=120)
    phone = PhoneNumberField()


class BundleOrderInputSerializer(RejectUnknownFieldsMixin, serializers.Serializer):
    """What a buyer sends to pay for a bundle: who and how, not what."""

    phone = PhoneNumberField()
    name = serializers.CharField(max_length=120)
    fulfilment = serializers.ChoiceField(choices=Order.Fulfilment.choices, default="pickup")
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["fulfilment"] == Order.Fulfilment.DELIVERY and not attrs.get("note", "").strip():
            raise serializers.ValidationError({"note": "Say where it should be delivered."})
        return attrs
