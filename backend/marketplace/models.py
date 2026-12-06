"""Who sells on Skills Hub, and what they sell.

The marketplace is the third pillar: trainees find training, anyone can learn
online, and the people on this site sell what they make. Most of them are the
workshops already listed — a tailor who teaches sewing also sells bags — but
not all. Somebody who makes soap and teaches nobody is a seller too.

Why a SellerAccount rather than a flag on TrainerAccount or another Provider
---------------------------------------------------------------------------

A `Provider` is a training workshop. It carries programmes, intakes, site
visits, government registration and a place in the training directory. A soap
maker with no classes has none of that, and putting one in the Provider table
would either show an empty workshop in training search or add an `exclude()`
to every query that must not show it — the thin-listing problem Section 04
warns about, created deliberately.

A flag on `TrainerAccount` fails the other way: a seller-only person has no
trainer account, and giving them one would put them in the trainer
confirmation queue and a dashboard about listings and intakes they do not
have.

So selling is its own identity. A workshop that also sells gets a
SellerAccount linked to its Provider; a person who only sells gets one with
`provider` left null. Products hang off the seller either way, which is what
lets one marketplace list both without a branch in every query.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from phonenumber_field.modelfields import PhoneNumberField

from core.images import strip_exif, stripped_name
from core.models import TimeStampedModel
from enquiries.models import generate_reference


def _private_storage():
    """Where ID documents go: never a public URL. See providers.models."""
    from providers.models import private_storage

    return private_storage()


class SellerAccount(TimeStampedModel):
    """A passwordless, phone-verified identity that may list products.

    Unlike a trainer, a seller does not wait for staff. Once the shop has a
    name and a place, they put their own products on sale; staff see
    everything that goes up (the back office's newest-first product list)
    and take down anything that should not be there. Confirming a seller is
    a note that someone has looked; declining one stops them selling and
    hides their whole shelf. Money is guarded separately: buyers pay a seller
    on the site only once their ID is checked, and new sellers' payments are
    held and capped (trust.py).
    """

    class Approval(models.TextChoices):
        # Selling already: staff have not looked yet (see the docstring).
        PENDING = "pending", "Waiting for confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="seller_account",
    )

    # The phone is the identity, as everywhere else on this site: it is what a
    # buyer messages on WhatsApp, so an account without one has no way to be
    # reached about an order.
    phone = PhoneNumberField(unique=True)
    # Empty until the number is proven with a code. An account made with a
    # password (while SMS codes cannot be relied on) starts without it.
    phone_verified_at = models.DateTimeField(null=True, blank=True)

    # A second way in, not a second account. Null rather than blank so the
    # uniqueness constraint ignores every account that has not added one; a
    # blank string would collide on the second.
    email = models.EmailField(unique=True, null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)

    # What a buyer sees above the product. Not the person's legal name: a
    # market trader is known by the stall, and "Ama Crafts" is the thing
    # somebody remembers and searches for.
    # Blank until they fill it in. The account is created the moment a phone
    # is verified, the way a trainer's is, so nobody is told "finish this
    # form" before they can even sign in. `may_sell` is what requires it.
    business_name = models.CharField(max_length=200, blank=True)
    about = models.TextField(
        blank=True,
        help_text="A few lines about what they make. Shown on the seller's products.",
    )

    # Where the goods are. A buyer in Tema needs to know a bag is in Adenta
    # before they ask about it, because at this stage the seller arranges
    # delivery themselves and distance is the whole cost.
    area = models.ForeignKey(
        "geography.Area",
        on_delete=models.PROTECT,
        related_name="sellers",
        null=True,
        blank=True,
    )

    # Set when the seller is a workshop already listed for training. Null for
    # somebody who only sells. OneToOne because a workshop is one business:
    # two seller accounts against one Provider would split its products in
    # half with no way for a buyer to see them together.
    provider = models.OneToOneField(
        "providers.Provider",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="seller_account",
        help_text="The training listing this seller is, when they are also a workshop.",
    )

    is_active = models.BooleanField(default=True)

    # Section 10: a lawful basis for holding personal data is recorded, not
    # assumed.
    data_consent_at = models.DateTimeField(null=True, blank=True)

    approval_status = models.CharField(
        max_length=20,
        choices=Approval.choices,
        default=Approval.PENDING,
        db_index=True,
    )
    approval_decided_at = models.DateTimeField(null=True, blank=True)
    approval_decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    approval_note = models.CharField(
        max_length=300,
        blank=True,
        help_text="Shown to the seller when a sign-up is declined.",
    )

    # A wide picture across the top of the shop page. A Shop plan benefit:
    # stored for anyone, shown only while their plan is running.
    banner = models.ImageField(upload_to="shops/%Y/%m/", blank=True)

    # Where a buyer's money goes when they pay on the site: a Paystack split
    # subaccount, as a trainer's course money does (courses/models.py).
    # Only the last four digits of the number are kept here; Paystack holds
    # the rest.
    paystack_subaccount = models.CharField(max_length=64, blank=True)
    payout_bank_code = models.CharField(max_length=40, blank=True)
    payout_bank_name = models.CharField(max_length=120, blank=True)
    payout_account_last4 = models.CharField(max_length=4, blank=True)
    payout_account_name = models.CharField(max_length=120, blank=True)
    # A Paystack transfer recipient for the same account, used only when
    # buyer protection holds payments (MARKETPLACE_HOLD_PAYMENTS): the money
    # then reaches the seller by transfer once the buyer has it.
    paystack_recipient = models.CharField(max_length=64, blank=True)

    # What delivery costs, added at checkout. Null: the seller does not
    # deliver through the site (the buyer collects, or they agree it by
    # phone). Zero: free delivery.
    delivery_fee = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    delivery_area = models.CharField(
        max_length=120, blank=True, help_text='Where that fee applies, e.g. "Within Accra".'
    )

    # The "Verified maker" badge: a member of staff visited and saw the
    # work being made. Paid for by the seller (a SellerPayment), set by staff.
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    verification_note = models.CharField(max_length=300, blank=True)

    # Made-to-order work can be bought online for a deposit: this share of
    # the goods at checkout, the rest when the seller says it is ready.
    # Null: made-to-order is ask-only, as before.
    deposit_percent = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(10), MaxValueValidator(90)]
    )

    # Pay on collection: for pickup, the buyer pays this share online to hold
    # the order and the rest in cash when they collect. Null: not offered.
    collect_deposit_percent = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(10), MaxValueValidator(50)]
    )

    # The ID check, needed before taking payments on the site (when
    # MARKETPLACE_REQUIRE_ID is on). The document is private and replaced,
    # never kept in several copies; staff check it against the name on the
    # payout account.
    class IdStatus(models.TextChoices):
        NONE = "none", "Not sent"
        SUBMITTED = "submitted", "Sent, waiting for a check"
        CHECKED = "checked", "Checked"
        REJECTED = "rejected", "Not accepted"

    id_status = models.CharField(max_length=12, choices=IdStatus.choices, default=IdStatus.NONE)
    id_document = models.FileField(
        upload_to="seller-ids/%Y/%m/", storage=_private_storage, blank=True
    )
    id_submitted_at = models.DateTimeField(null=True, blank=True)
    id_checked_at = models.DateTimeField(null=True, blank=True)
    id_note = models.CharField(max_length=300, blank=True)

    # Student prices: a workshop's own trainees (enrolled there, or bought
    # its online course) pay this much less, applied at checkout without a
    # code. Only for a shop that is a workshop; see students.py.
    student_discount_percent = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(5), MaxValueValidator(50)]
    )

    # Away mode: Buy now is off and the shop says when they are back, so a
    # seller who is travelling is not sent orders they cannot fill.
    away_until = models.DateField(null=True, blank=True)
    away_note = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["business_name"]
        permissions = [
            ("confirm_seller", "Can confirm or decline seller sign-ups"),
            ("verify_seller", "Can mark a seller as a verified maker after a visit"),
        ]

    def __str__(self):
        return self.business_name or str(self.phone)

    @property
    def is_confirmed(self):
        return self.approval_status == self.Approval.CONFIRMED

    @property
    def is_declined(self):
        return self.approval_status == self.Approval.DECLINED

    @property
    def may_sell(self):
        """Everything that has to be true before a product of theirs is public.

        Switched on, not declined by staff, and the shop actually filled in: a
        buyer needs a name to recognise and a place to collect from, and a
        product with neither is not a listing. No wait for staff: see the
        class docstring. ProductQuerySet.visible() is the same rule in SQL,
        and a test holds the two together.
        """
        return bool(self.is_active and not self.is_declined and self.business_name and self.area_id)

    @property
    def is_away(self):
        return bool(self.away_until and self.away_until >= timezone.localdate())

    @property
    def takes_payments(self):
        """Whether buyers may pay this seller on the site: a payout account,
        and the ID check passed where it is required."""
        if not self.payout_ready:
            return False
        return self.id_status == self.IdStatus.CHECKED or not settings.MARKETPLACE_REQUIRE_ID

    @property
    def level(self):
        """The three levels a buyer is shown: confirmed (can list and answer:
        every seller who may sell, whether or not staff have looked yet),
        payments (ID checked, can be paid), verified (staff visited)."""
        if self.verified_at:
            return "verified"
        if self.takes_payments:
            return "payments"
        return "confirmed"

    @property
    def payout_ready(self):
        """Whether a buyer can pay this seller on the site: a split
        subaccount, or, while buyer protection holds payments, a transfer
        recipient to send their share to."""
        if settings.MARKETPLACE_HOLD_PAYMENTS:
            return bool(self.paystack_recipient)
        return bool(self.paystack_subaccount)


class ProductQuerySet(models.QuerySet):
    def visible(self):
        """What the public marketplace may show.

        Every clause is load-bearing. A product is published, *and* its
        seller is still allowed to sell — so suspending a seller takes their
        whole shelf down in one action rather than leaving published products
        behind it. This is SellerAccount.may_sell expressed in SQL; the two
        are held together by a test, because a rule that drifts between the
        Python and the query is how something stays visible after the object
        says it should not be.
        """
        return (
            self.filter(
                status=Product.Status.PUBLISHED,
                seller__is_active=True,
                seller__area__isnull=False,
            )
            .exclude(seller__business_name="")
            .exclude(seller__approval_status=SellerAccount.Approval.DECLINED)
        )


class Product(TimeStampedModel):
    """Something a seller makes, listed for a buyer to enquire about.

    There is no cart and no checkout. A buyer messages the seller, the same
    way a trainee enquires about a course, because a payment integration has
    its own onboarding and compliance lead time and this does not need to wait
    for it. The price is shown so nobody has to ask what should be on a label.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        # Taken down by staff. Distinct from the seller withdrawing it, which
        # is a return to DRAFT: a buyer who complains and a seller who sold out
        # are different events and the queue must tell them apart.
        SUSPENDED = "suspended", "Taken down by staff"

    class Condition(models.TextChoices):
        NEW = "new", "New"
        USED = "used", "Used"

    class Availability(models.TextChoices):
        """Not a stock count.

        A number nobody updates is worse than no number: a seller on a phone
        between customers will not keep "12 in stock" true, and a buyer who
        travels for a bag that went last week does not come back. These three
        are answerable honestly at a glance, which is the only kind of answer
        that stays accurate.
        """

        AVAILABLE = "available", "Ready now"
        MADE_TO_ORDER = "made_to_order", "Made to order"
        SOLD_OUT = "sold_out", "Sold out"

    seller = models.ForeignKey(
        SellerAccount,
        on_delete=models.CASCADE,
        related_name="products",
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220)
    description = models.TextField(blank=True)

    # Cedis, like every other price on the site. Null means "ask" — a real
    # pattern here for something made to order, and more honest than inventing
    # a number the seller would have to argue down.
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Leave empty for 'price on request'.",
    )

    # A sale: the price it was, shown crossed out beside `price`. Only shown
    # when it is higher than the price, so it can never say "was less".
    was_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )

    # The same trades that organise training, so a tailoring workshop's bags
    # sit under tailoring and one taxonomy serves both pillars.
    trade = models.ForeignKey(
        "catalog.Trade",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="products",
    )
    # A trade that is not listed, in the seller's words (trade left empty).
    trade_other = models.CharField(max_length=80, blank=True)

    availability = models.CharField(
        max_length=20,
        choices=Availability.choices,
        default=Availability.AVAILABLE,
        db_index=True,
    )
    # How many are left, when the seller counts them. Null: not counted.
    # Paid orders take from it; at 0 the product shows as sold out.
    stock = models.PositiveIntegerField(null=True, blank=True)
    # Made to order: about how many days the seller needs to make it, shown
    # as "About N days" in the basket and at checkout. Null: not said.
    make_days = models.PositiveSmallIntegerField(null=True, blank=True)

    # Second-hand tools: a trainee who has finished their course sells the
    # kit on. Said on every card, so nobody buys used thinking it is new.
    condition = models.CharField(
        max_length=10,
        choices=Condition.choices,
        default=Condition.NEW,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    # Why a product was taken down, for the seller and for whoever reviews the
    # decision later. Staff-written, never the seller's.
    staff_note = models.CharField(max_length=300, blank=True)

    # When it first went on show: what the shop's followers are told about.
    published_at = models.DateTimeField(null=True, blank=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["seller", "slug"],
                name="unique_product_slug_per_seller",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        """Publishing asks about the seller, not just the product.

        Checked here as well as in the view so a row written from the back
        office or a management command cannot route around it.
        """
        super().clean()
        if self.status == self.Status.PUBLISHED and self.seller_id and not self.seller.may_sell:
            raise ValidationError(
                {
                    "status": "This seller cannot sell right now (switched off, declined, "
                    "or the shop has no name or place), so their products cannot be published."
                }
            )


class ProductPhoto(TimeStampedModel):
    """A picture of the thing itself, served from the public bucket."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="photos",
    )
    image = models.ImageField(upload_to="products/%Y/%m/")
    caption = models.CharField(max_length=200, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    # Phone photographs carry GPS. Somebody photographing a bag on their own
    # table is publishing their home address unless this happens.
    exif_stripped = models.BooleanField(default=False)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["display_order", "created_at"]

    def __str__(self):
        return f"Photo of {self.product.name}"

    def save(self, *args, **kwargs):
        # `_committed` is False only for a freshly assigned upload, so editing
        # a caption does not re-encode the photograph on every save.
        if self.image and not self.image._committed and not self.exif_stripped:
            cleaned = strip_exif(self.image)
            if cleaned is not None:
                self.image.save(stripped_name(self.image.name), cleaned, save=False)
                self.exif_stripped = True
        super().save(*args, **kwargs)


class PendingProductPhoto(TimeStampedModel):
    """A photo taken before its item is saved.

    "Add an item" opens the camera first: the seller photographs the thing,
    and each picture uploads straight away, while they type the name and
    price. They wait here until "Put on sale" or "Save as draft", which moves
    them onto the new item (the same file, no second upload). Ones left by a
    form never finished are deleted after a day (marketplace_daily).
    """

    seller = models.ForeignKey(
        SellerAccount,
        on_delete=models.CASCADE,
        related_name="pending_photos",
    )
    image = models.ImageField(upload_to="products/%Y/%m/")
    # Phone photographs carry GPS, as for ProductPhoto.
    exif_stripped = models.BooleanField(default=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Photo waiting for an item from {self.seller}"

    def save(self, *args, **kwargs):
        if self.image and not self.image._committed and not self.exif_stripped:
            cleaned = strip_exif(self.image)
            if cleaned is not None:
                self.image.save(stripped_name(self.image.name), cleaned, save=False)
                self.exif_stripped = True
        super().save(*args, **kwargs)


class ProductEnquiry(TimeStampedModel):
    """A buyer asking a seller about something they make.

    No cart and no checkout. Money passes between the two of them, as it does
    in a market today — but the asking passes through here, because otherwise
    nobody can answer "is anyone buying?". That question is the whole reason
    this model exists rather than a wa.me link on the product page: a link
    works and leaves no trace, and a marketplace you cannot measure is one you
    cannot decide anything about.

    Verification is the same bargain the training enquiry makes: no account,
    but one code per browser session, shared with the training flow. A buyer
    who asked about a course an hour ago does not type another.
    """

    class State(models.TextChoices):
        SENT = "sent", "Sent to seller"
        SPAM = "spam", "Marked as spam"

    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="enquiries")
    # SET_NULL, not CASCADE. A seller tidying their shelf must not delete the
    # evidence that people were asking — that is the number the marketplace
    # is judged on.
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enquiries",
    )
    # What they asked about, kept as text so the row still means something
    # after the product itself is gone.
    product_name = models.CharField(max_length=200)

    buyer_phone = PhoneNumberField(db_index=True)
    buyer_name = models.CharField(max_length=120, blank=True)
    message = models.TextField(blank=True)

    reference_code = models.CharField(
        max_length=12, unique=True, default=generate_reference, editable=False
    )
    state = models.CharField(max_length=20, choices=State.choices, default=State.SENT)
    phone_verified_at = models.DateTimeField()

    # When the buyer was texted a link to review the seller. Once only, set
    # by `manage.py marketplace_daily`.
    review_requested_at = models.DateTimeField(null=True, blank=True)
    # When the seller said they replied (or opened the reply on WhatsApp from
    # their dashboard). Feeds the "usually replies within a day" badge.
    replied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "product enquiries"
        indexes = [models.Index(fields=["seller", "-created_at"])]

    def __str__(self):
        return f"{self.reference_code} about {self.product_name}"


class SellerNotice(TimeStampedModel):
    """A WhatsApp message the system asks staff to send a seller.

    The same arrangement as OwnerNotice, and for the same reason: a
    business-initiated WhatsApp message needs Cloud API credentials nobody
    has yet, so the system queues it and an officer sends it from their own
    phone with a wa.me link.

    Its own model rather than OwnerNotice because that one hangs off a
    Provider, and half the sellers have no workshop.
    """

    class Kind(models.TextChoices):
        NEW_ENQUIRY = "new_enquiry", "Someone asked about a product"
        NEW_ORDER = "new_order", "Someone paid for a product"

    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="notices")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    enquiry = models.ForeignKey(
        ProductEnquiry,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="alerts",
    )
    order = models.ForeignKey(
        "Order",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="alerts",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One alert per enquiry, so a retried request cannot have the
            # seller messaged twice about the same question.
            models.UniqueConstraint(
                fields=["enquiry"],
                condition=models.Q(enquiry__isnull=False),
                name="one_seller_alert_per_enquiry",
            ),
            models.UniqueConstraint(
                fields=["order"],
                condition=models.Q(order__isnull=False),
                name="one_seller_alert_per_order",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.seller}"


# --------------------------------------------------------------------------
# Numbers a seller can act on


class ProductViewDay(models.Model):
    """How many browsers opened a product's page on one day.

    One row per product per day rather than one per view: a seller wants
    "40 people looked this week", and a row per view is a table that grows
    with every bot. Each browser counts once a day (marketplace/stats.py).
    """

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="view_days")
    day = models.DateField()
    views = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "day"], name="one_product_view_count_per_day"
            ),
        ]

    def __str__(self):
        return f"{self.product_id} on {self.day}: {self.views}"


# --------------------------------------------------------------------------
# Money: what a seller pays Fliiptech, and what a buyer pays a seller


def payment_reference(prefix):
    """Unguessable, and prefixed so Paystack's webhook knows whose it is:
    fc- a course, fm- a seller paying Fliiptech, fo- a buyer's order."""
    return f"{prefix}-{secrets.token_hex(10)}"


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Waiting for payment"
    PAID = "paid", "Paid"
    FAILED = "failed", "Not paid"


class SellerPaymentQuerySet(models.QuerySet):
    def running(self, at=None):
        at = at or timezone.now()
        return self.filter(status=PaymentStatus.PAID, starts_at__lte=at, ends_at__gt=at)

    def boosts(self):
        return self.filter(kind__in=SellerPayment.BOOST_KINDS)

    def plans(self):
        return self.filter(kind=SellerPayment.Kind.PLAN_MONTH)


class SellerPayment(TimeStampedModel):
    """A seller paying Fliiptech: a boost for one product, or a month of
    the Shop plan.

    One model for both because they are the same thing to Paystack and to
    the books: an amount, a reference and a period. The period is set when
    the payment is confirmed, not when it starts, so time spent on
    Paystack's page is not time lost from what was bought. A second boost
    or month bought while one is running starts where it ends.

    No automatic renewal. Mobile money cannot be charged again without the
    person approving it on their phone, so each period is paid for when it
    is wanted, and `marketplace_daily` reminds them a few days before.
    """

    class Kind(models.TextChoices):
        BOOST_WEEK = "boost_week", "Boost for a week"
        BOOST_MONTH = "boost_month", "Boost for a month"
        PLAN_MONTH = "plan_month", "Shop plan for a month"
        LEAD = "lead", "A quote request's contact details"
        VERIFICATION = "verification", "A verification visit"

    BOOST_KINDS = (Kind.BOOST_WEEK, Kind.BOOST_MONTH)
    DAYS = {Kind.BOOST_WEEK: 7, Kind.BOOST_MONTH: 30, Kind.PLAN_MONTH: 30}

    reference = models.CharField(max_length=40, unique=True)
    seller = models.ForeignKey(SellerAccount, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # The boosted product. SET_NULL: a seller deleting a product must not
    # delete the record that they paid.
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="boosts"
    )
    # A boost the Shop plan gave for free, pointing at that month's plan.
    # One per month, which is what makes this a field and not a flag.
    plan_credit_of = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="free_boost",
    )
    amount_pesewas = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="GHS")
    status = models.CharField(
        max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, db_index=True
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    gateway_response = models.CharField(max_length=200, blank=True)
    channel = models.CharField(max_length=30, blank=True)
    # When the "your plan ends soon" text went, so it goes once.
    reminded_at = models.DateTimeField(null=True, blank=True)
    # The quote request a LEAD payment unlocks.
    quote = models.ForeignKey(
        "QuoteRequest", on_delete=models.SET_NULL, null=True, blank=True, related_name="payments"
    )

    objects = SellerPaymentQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "kind", "ends_at"])]

    def __str__(self):
        return f"{self.get_kind_display()} — {self.seller} ({self.get_status_display()})"

    @property
    def amount(self):
        return self.amount_pesewas / 100

    def start(self, now=None):
        """Set the period: from now, or from the end of the one running."""
        now = now or timezone.now()
        same = SellerPayment.objects.running(now).exclude(pk=self.pk)
        if self.kind in self.BOOST_KINDS:
            same = same.boosts().filter(product_id=self.product_id)
        else:
            same = same.plans().filter(seller_id=self.seller_id)
        latest = same.order_by("-ends_at").values_list("ends_at", flat=True).first()
        self.starts_at = max(now, latest) if latest else now
        self.ends_at = self.starts_at + timedelta(days=self.DAYS[self.kind])


def plan_running(seller, at=None):
    """The Shop plan payment covering now, or None."""
    return SellerPayment.objects.running(at).plans().filter(seller=seller).first()


class CheckoutPayment(TimeStampedModel):
    """One payment for a basket with several sellers in it.

    Each seller still gets their own Order (their dashboard, buyer protection,
    refunds and problems all stay per seller); this is the one charge that
    pays for all of them, so the buyer approves one MoMo prompt instead of
    one per seller. Paystack splits it as it is paid (a dynamic multi-split,
    courses/paystack.split_for): each seller paid by split gets their share,
    and Fliiptech's account keeps its commission and the shares of sellers
    whose money is held until the buyer has the goods.

    Confirmed by the same rule as every payment here (marketplace/payments):
    only Paystack saying it succeeded, for exactly this amount.
    """

    reference = models.CharField(max_length=40, unique=True)
    buyer_phone = PhoneNumberField(db_index=True)
    buyer_name = models.CharField(max_length=120)
    # The sum of the orders' first payments, in pesewas.
    amount_pesewas = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="GHS")
    status = models.CharField(
        max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, db_index=True
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    gateway_response = models.CharField(max_length=200, blank=True)
    channel = models.CharField(max_length=30, blank=True)
    # The split sent to Paystack, as sent: what staff check a settlement against.
    split = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference}: GH₵{self.amount_pesewas / 100:.2f}"


class Order(TimeStampedModel):
    """A buyer paying a seller for a product, on the site.

    One or more items from one seller (OrderItem), plus delivery, less any
    discount code. `product`, `product_name`, `unit_price` and `quantity`
    summarise it for lists: the first item, and the number of things.

    Two ways the money moves, chosen by MARKETPLACE_HOLD_PAYMENTS when the
    order is made and kept on it as `held`:

      Split (default): Paystack pays the seller's subaccount in the same
      charge and Fliiptech's commission is the main account's share.
      Held (buyer protection): Fliiptech's account takes the whole payment
      and transfers the seller's share once the buyer has the goods, or a
      few days after handover with no problem raised (marketplace/payouts.py).

    Everything the buyer saw is copied onto the order, so it still means
    what it said after the seller edits or deletes the product.
    """

    class Fulfilment(models.TextChoices):
        PICKUP = "pickup", "Collect from the seller"
        DELIVERY = "delivery", "Seller delivers"

    class Plan(models.TextChoices):
        FULL = "full", "Paid in full"
        DEPOSIT = "deposit", "Deposit, then the balance when ready"
        COLLECT = "collect", "Deposit online, the rest in cash on collection"
        # "Order from the maker": a seller who cannot take payment on the site
        # yet. No money passes through Fliiptech; the order tells the seller
        # what was asked for, and they agree payment and pickup in the chat.
        DIRECT = "direct", "Pay the maker directly"

    class Balance(models.TextChoices):
        NONE = "none", "No balance"
        WAITING = "waiting", "Being made"
        DUE = "due", "Ready: balance due"
        PAID = "paid", "Balance paid"

    class Stage(models.TextChoices):
        NEW = "new", "Paid, not yet handed over"
        DELIVERED = "delivered", "Handed over"
        RECEIVED = "received", "Buyer has it"
        PROBLEM = "problem", "Buyer reported a problem"
        REFUNDED = "refunded", "Refunded by staff"

    class Payout(models.TextChoices):
        SPLIT = "split", "Paid to the seller by Paystack's split"
        HELD = "held", "Held until the buyer has it"
        SENDING = "sending", "Transfer to the seller started"
        RELEASED = "released", "Transferred to the seller"
        FAILED = "failed", "Transfer failed"
        REFUNDED = "refunded", "Refunded to the buyer"

    reference = models.CharField(max_length=40, unique=True)
    seller = models.ForeignKey(SellerAccount, on_delete=models.PROTECT, related_name="orders")
    # Paid together with other sellers' orders in one payment, when it was.
    # The order's own reference is then never sent to Paystack; the
    # checkout's is (marketplace/checkout.py).
    checkout = models.ForeignKey(
        CheckoutPayment, on_delete=models.PROTECT, null=True, blank=True, related_name="orders"
    )
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    product_name = models.CharField(max_length=200)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(200)]
    )
    # What the first payment charged: items + delivery - discount, or, for a
    # deposit order, the deposit alone. The balance is a second payment.
    amount_pesewas = models.PositiveIntegerField()
    plan = models.CharField(max_length=10, choices=Plan.choices, default=Plan.FULL)
    balance_pesewas = models.PositiveIntegerField(default=0)
    balance_status = models.CharField(max_length=10, choices=Balance.choices, default=Balance.NONE)
    balance_reference = models.CharField(max_length=40, unique=True, null=True, blank=True)
    balance_paid_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    # Fliiptech's share of the balance, taken when it is paid; the rest of
    # commission_pesewas is taken with the deposit.
    balance_commission_pesewas = models.PositiveIntegerField(default=0)
    delivery_pesewas = models.PositiveIntegerField(default=0)
    discount_pesewas = models.PositiveIntegerField(default=0)
    discount_code = models.CharField(max_length=30, blank=True)
    # Learn and buy: the bundle this order paid for, and the part of the
    # amount that was the course, which is unlocked when the order is paid.
    bundle = models.ForeignKey(
        "Bundle", on_delete=models.SET_NULL, null=True, blank=True, related_name="orders"
    )
    course_pesewas = models.PositiveIntegerField(default=0)
    # Fliiptech's share, in pesewas, fixed when the order is made.
    commission_pesewas = models.PositiveIntegerField(default=0)
    # The part of it the buyer paid on top of the seller's prices, as buyer
    # protection (marketplace/fees.py). 0 when the seller paid it out of
    # their price, as every order before the buyer paid it did.
    buyer_fee_pesewas = models.PositiveIntegerField(default=0)
    currency = models.CharField(max_length=3, default="GHS")

    buyer_phone = PhoneNumberField(db_index=True)
    buyer_name = models.CharField(max_length=120)
    fulfilment = models.CharField(
        max_length=10, choices=Fulfilment.choices, default=Fulfilment.PICKUP
    )
    # Where to deliver, or anything else the seller should know.
    note = models.TextField(blank=True, max_length=500)

    status = models.CharField(
        max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, db_index=True
    )
    stage = models.CharField(max_length=10, choices=Stage.choices, default=Stage.NEW)
    paid_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    gateway_response = models.CharField(max_length=200, blank=True)
    channel = models.CharField(max_length=30, blank=True)
    review_requested_at = models.DateTimeField(null=True, blank=True)

    # Buyer protection.
    payout = models.CharField(max_length=10, choices=Payout.choices, default=Payout.SPLIT)
    received_at = models.DateTimeField(null=True, blank=True)
    problem = models.TextField(blank=True, max_length=1000)
    problem_at = models.DateTimeField(null=True, blank=True)
    # The seller's side of a reported problem, due within 48 hours, before
    # staff decide (release or refund in the back office).
    problem_reply = models.TextField(max_length=1000, blank=True)
    problem_replied_at = models.DateTimeField(null=True, blank=True)
    transfer_reference = models.CharField(max_length=40, blank=True)
    transfer_note = models.CharField(max_length=200, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["seller", "-created_at"])]

    def __str__(self):
        return f"{self.reference}: {self.product_name} x{self.quantity}"

    @property
    def total_pesewas(self):
        """Everything the buyer pays: the first payment and any balance."""
        return self.amount_pesewas + self.balance_pesewas

    @property
    def paid_pesewas(self):
        balance = self.balance_pesewas if self.balance_status == self.Balance.PAID else 0
        return self.amount_pesewas + balance

    @property
    def fully_paid(self):
        return self.status == PaymentStatus.PAID and self.balance_status in (
            self.Balance.NONE,
            self.Balance.PAID,
        )

    @property
    def seller_commission_pesewas(self):
        """The part of Fliiptech's share that came out of the seller's prices:
        all of it, unless the buyer paid it as buyer protection."""
        return self.commission_pesewas - self.buyer_fee_pesewas

    @property
    def seller_share_pesewas(self):
        return self.total_pesewas - self.commission_pesewas

    @property
    def cash_pesewas(self):
        """What the buyer pays the seller in person, on collection. It never
        passes through Paystack, so the site neither holds nor pays it."""
        return self.balance_pesewas if self.plan == self.Plan.COLLECT else 0

    @property
    def online_share_pesewas(self):
        """The seller's share of what is paid on the site: what a held order
        transfers to them, and what "Your money" counts. Their whole share
        less the cash they collect themselves."""
        return self.seller_share_pesewas - self.cash_pesewas

    @property
    def amount(self):
        return self.amount_pesewas / 100


class OrderItem(models.Model):
    """One line of an order, as the buyer saw it when they paid."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="order_items"
    )
    product_name = models.CharField(max_length=200)
    option_label = models.CharField(max_length=80, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(20)]
    )

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        option = f" ({self.option_label})" if self.option_label else ""
        return f"{self.quantity} x {self.product_name}{option}"


# --------------------------------------------------------------------------
# Choices on a product, and discounts


class ProductOption(models.Model):
    """A size, colour or version of a product, each with its own price if
    it differs ("Size L", "Red, large"). One list, not a grid: a market
    seller thinks "small, medium, large", not "size × colour"."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="options")
    label = models.CharField(max_length=80)
    # Empty: the product's own price.
    price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    available = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["product", "label"], name="unique_option_label"),
        ]

    def __str__(self):
        return f"{self.product.name}: {self.label}"


class DiscountCode(TimeStampedModel):
    """A seller's own code, a percentage off everything of theirs.

    The seller shares it (WhatsApp status, a flyer at the stall); a buyer
    types it at Buy now. The discount comes out of the seller's share, and
    Fliiptech's commission is on what is actually paid.
    """

    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="codes")
    code = models.CharField(max_length=30)
    percent = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(90)]
    )
    ends_on = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    uses = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["seller", "code"], name="unique_code_per_seller"),
        ]

    def __str__(self):
        return f"{self.code} ({self.percent}% off, {self.seller})"

    def usable(self, today=None):
        today = today or timezone.localdate()
        return self.active and (self.ends_on is None or self.ends_on >= today)


# --------------------------------------------------------------------------
# Reports and bulk quotes


class ProductReport(TimeStampedModel):
    """Somebody flagging a product: a scam, a fake, something not allowed."""

    class Reason(models.TextChoices):
        SCAM = "scam", "Looks like a scam"
        NOT_AS_DESCRIBED = "not_as_described", "Not what was described"
        NOT_DELIVERED = "not_delivered", "Paid and never received"
        PROHIBITED = "prohibited", "Not allowed to be sold"
        OTHER = "other", "Something else"

    class State(models.TextChoices):
        OPEN = "open", "Waiting for staff"
        CLOSED = "closed", "Dealt with"

    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="reports"
    )
    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="reports")
    product_name = models.CharField(max_length=200)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    details = models.TextField(blank=True, max_length=1000)
    # Optional, so a buyer can be asked about it. Never shown to the seller.
    reporter_phone = PhoneNumberField(blank=True)
    state = models.CharField(
        max_length=10, choices=State.choices, default=State.OPEN, db_index=True
    )
    staff_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_reason_display()}: {self.product_name}"


class QuoteRequest(TimeStampedModel):
    """A buyer asking several makers at once for a bulk or custom job:
    "60 school uniforms by January".

    Makers in that trade see what is wanted, but not who wants it, until
    they unlock the contact: a small lead fee, or free on the Shop plan.
    Capped at a few unlocks, so a buyer is not called by twenty people.
    """

    class State(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    reference = models.CharField(
        max_length=12, unique=True, default=generate_reference, editable=False
    )
    trade = models.ForeignKey(
        "catalog.Trade", on_delete=models.PROTECT, related_name="quote_requests"
    )
    area = models.ForeignKey(
        "geography.Area", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    title = models.CharField(max_length=160)
    details = models.TextField(max_length=2000)
    quantity = models.CharField(max_length=60, blank=True)
    budget = models.CharField(max_length=60, blank=True)
    needed_by = models.DateField(null=True, blank=True)
    buyer_name = models.CharField(max_length=120)
    buyer_phone = PhoneNumberField(db_index=True)
    state = models.CharField(
        max_length=10, choices=State.choices, default=State.OPEN, db_index=True
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference}: {self.title}"


class QuoteLead(TimeStampedModel):
    """A maker who unlocked a quote request's contact details."""

    quote = models.ForeignKey(QuoteRequest, on_delete=models.CASCADE, related_name="leads")
    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="leads")
    # Free on the Shop plan; otherwise the lead fee that paid for it.
    payment = models.OneToOneField(
        SellerPayment, on_delete=models.SET_NULL, null=True, blank=True, related_name="lead"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["quote", "seller"], name="one_lead_per_seller"),
        ]

    def __str__(self):
        return f"{self.seller} on {self.quote}"


# --------------------------------------------------------------------------
# Reviews


class SellerReview(TimeStampedModel):
    """What a buyer said about a seller, after asking or buying.

    Only somebody who asked through the site (a verified phone) or paid on
    it can leave one, through a link texted to them, so a seller cannot
    review themselves from ten browsers. One per enquiry or order.
    """

    class Visibility(models.TextChoices):
        SHOWN = "shown", "Shown"
        HIDDEN = "hidden", "Hidden by staff"

    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="reviews")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviews"
    )
    product_name = models.CharField(max_length=200)
    enquiry = models.OneToOneField(
        ProductEnquiry, on_delete=models.SET_NULL, null=True, blank=True, related_name="review"
    )
    order = models.OneToOneField(
        Order, on_delete=models.SET_NULL, null=True, blank=True, related_name="review"
    )
    buyer_name = models.CharField(max_length=120, blank=True)
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True, max_length=600)
    # Whether they bought. Paid orders are always true; somebody who only
    # asked says, so "4 stars, didn't buy" reads for what it is.
    bought = models.BooleanField(default=False)
    visibility = models.CharField(
        max_length=10, choices=Visibility.choices, default=Visibility.SHOWN, db_index=True
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.rating}★ for {self.seller}"


# --------------------------------------------------------------------------
# Telling buyers when something changes


class StockAlert(models.Model):
    """ "Tell me when it's back": a phone waiting for a sold-out product."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="stock_alerts")
    phone = PhoneNumberField()
    created_at = models.DateTimeField(auto_now_add=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "phone"], name="one_alert_per_phone"),
        ]

    def __str__(self):
        return f"{self.phone} waiting for {self.product_id}"


class ShopFollow(models.Model):
    """A signed-in buyer following a shop, told about new products in one
    text a day at most (marketplace_daily)."""

    account = models.ForeignKey(
        "accounts.CustomerAccount", on_delete=models.CASCADE, related_name="follows"
    )
    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="followers")
    created_at = models.DateTimeField(auto_now_add=True)
    last_told_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account", "seller"], name="follow_a_shop_once"),
        ]

    def __str__(self):
        return f"{self.account} follows {self.seller}"


class SavedSearch(models.Model):
    """A search a signed-in buyer keeps, and is texted about: "tell me when
    sewing machines under GH₵500 appear". The parameters are the same as
    /api/products/'s, so the alert finds what the search page would show.
    marketplace_daily texts at most once a day per search."""

    # The marketplace parameters a saved search may keep. Paging, sorting and
    # "near me" change the order, not what matches, so they are left out.
    KEYS = (
        "q",
        "trade",
        "area",
        "region",
        "sold_by",
        "min_price",
        "max_price",
        "condition",
        "availability",
        "min_rating",
        "pay_online",
        "delivers",
        "verified",
        "on_sale",
    )
    LIMIT = 10

    account = models.ForeignKey(
        "accounts.CustomerAccount", on_delete=models.CASCADE, related_name="saved_searches"
    )
    params = models.JSONField(default=dict)
    label = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)
    # Products that went on show after this are "new" to this search.
    checked_at = models.DateTimeField(default=timezone.now)
    last_told_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.account}: {self.label}"

    @classmethod
    def clean_params(cls, raw):
        """Only the known keys, as short strings, empties dropped."""
        if not isinstance(raw, dict):
            return {}
        return {
            key: str(raw[key]).strip()[:100]
            for key in cls.KEYS
            if raw.get(key) not in (None, "", False)
        }


class Conversation(models.Model):
    """A chat between one signed-in person and one business, kept on the site
    so neither has to hand out a phone number. One thread per pair; each
    message may say which product or which enquiry it is about.

    The business is a shop (`seller`) or a training workshop (`provider`),
    never both. A workshop chat usually starts with an enquiry
    (enquiries/views.py) and is answered by whoever holds a trainer account
    on the workshop. `buyer` is the person on the other side whichever it
    is: someone buying from a shop, or a trainee asking about a course.
    """

    seller = models.ForeignKey(
        SellerAccount,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="conversations",
    )
    provider = models.ForeignKey(
        "providers.Provider",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="conversations",
    )
    # Empty once the person closes their account (accounts/closing.py): the
    # chat stays with the shop or workshop as their record, with nobody on
    # the other end to reply to.
    buyer = models.ForeignKey(
        "accounts.CustomerAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="conversations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(default=timezone.now, db_index=True)
    buyer_read_at = models.DateTimeField(null=True, blank=True)
    seller_read_at = models.DateTimeField(null=True, blank=True)
    # When each side was last texted about a new message, so a quick back
    # and forth is one text, not one per message.
    buyer_texted_at = models.DateTimeField(null=True, blank=True)
    seller_texted_at = models.DateTimeField(null=True, blank=True)
    # Blocked (marketplace/chat.py, _block): either side may stop the other
    # reaching them here. While either is set nobody can send anything in
    # this chat (a message, a number, an enquiry, a product question), so
    # nobody is texted about it either. Only the side that blocked can
    # unblock. Staff see both on a reported chat.
    person_blocked_at = models.DateTimeField("blocked by the person", null=True, blank=True)
    business_blocked_at = models.DateTimeField("blocked by the business", null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(seller__isnull=False, provider__isnull=True)
                    | models.Q(seller__isnull=True, provider__isnull=False)
                ),
                name="chat_with_a_shop_or_a_workshop",
            ),
            models.UniqueConstraint(
                fields=["seller", "buyer"],
                condition=models.Q(seller__isnull=False),
                name="one_chat_per_buyer_and_shop",
            ),
            models.UniqueConstraint(
                fields=["provider", "buyer"],
                condition=models.Q(provider__isnull=False),
                name="one_chat_per_person_and_workshop",
            ),
        ]
        permissions = [
            ("read_chats", "Can read people's chats, to look into a report"),
        ]

    def __str__(self):
        return f"{self.buyer or 'Closed account'} and {self.business_name}"

    @property
    def business_name(self):
        return self.seller.business_name if self.seller_id else self.provider.name


class Message(models.Model):
    class Sender(models.TextChoices):
        BUYER = "buyer", "The person"
        SELLER = "seller", "The shop or workshop"

    class Kind(models.TextChoices):
        TEXT = "text", "Message"
        ENQUIRY = "enquiry", "Enquiry about a course"
        # The sender's own number, shared on purpose: numbers are hidden
        # until somebody chooses to give theirs.
        PHONE = "phone", "Shared their phone number"

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    sender = models.CharField(max_length=10, choices=Sender.choices)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.TEXT)
    body = models.TextField(max_length=1000)
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The enquiry this message carries, shown as a course card. Its reply
    # marks the enquiry replied (chat._post).
    enquiry = models.ForeignKey(
        "enquiries.Enquiry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="messages",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.sender}: {self.body[:40]}"


class ChatReport(TimeStampedModel):
    """Somebody telling staff a chat went wrong: a scam, a request for money
    up front, abuse. Staff read the chat to decide (only with the read_chats
    permission); the other side is never told who reported it."""

    class Reason(models.TextChoices):
        SCAM = "scam", "Looks like a scam"
        MONEY = "money", "Asked for money that was not agreed"
        ABUSE = "abuse", "Rude, abusive or unwanted"
        OTHER = "other", "Something else"

    class State(models.TextChoices):
        OPEN = "open", "Waiting for staff"
        CLOSED = "closed", "Dealt with"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="reports")
    by = models.CharField(max_length=10, choices=Message.Sender.choices)
    reason = models.CharField(max_length=10, choices=Reason.choices)
    details = models.TextField(blank=True, max_length=1000)
    state = models.CharField(
        max_length=10, choices=State.choices, default=State.OPEN, db_index=True
    )
    staff_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_reason_display()}: chat {self.conversation_id}"


class Bundle(TimeStampedModel):
    """Learn and buy: a workshop's online course and the tool kit from its
    own shop, sold together for less, in one payment to the workshop.

    Only a shop that is a training workshop has bundles, and only with its
    own products and its own course: one payment goes to one seller, and
    the course is unlocked when it is paid (payments.confirm_order).
    """

    seller = models.ForeignKey(SellerAccount, on_delete=models.CASCADE, related_name="bundles")
    title = models.CharField(max_length=120)
    blurb = models.CharField(max_length=300, blank=True)
    percent_off = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(0), MaxValueValidator(50)]
    )
    includes_course = models.BooleanField(default=True)
    # Which of the workshop's online courses it includes. Empty: its first.
    course = models.ForeignKey(
        "courses.CourseOffer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bundles",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if self.course_id is None and self.includes_course:
            from courses.models import primary_offer_id

            provider_id = (
                SellerAccount.objects.filter(pk=self.seller_id)
                .values_list("provider_id", flat=True)
                .first()
            )
            self.course_id = primary_offer_id(provider_id)
        super().save(*args, **kwargs)


class BundleItem(models.Model):
    bundle = models.ForeignKey(Bundle, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="bundle_items")
    quantity = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["bundle", "product"], name="a_product_once_per_bundle"),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product_id} in {self.bundle_id}"


class Basket(models.Model):
    """The shopping basket, kept on the server so the website and the app
    show the same one and every rule (stock, prices, own items) is applied
    in one place (marketplace/basket.py).

    Signed in, it belongs to the customer account. Signed out, it belongs to
    a random token the device keeps (local storage on the website, secure
    storage on the phone) and sends as X-Basket-Token; on sign-in it is
    merged into the account's basket and the token's basket is deleted.
    """

    account = models.OneToOneField(
        "accounts.CustomerAccount",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="basket",
    )
    # Only a hash is kept: the token works like a password for the basket.
    token_hash = models.CharField(max_length=64, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(account__isnull=False) | models.Q(token_hash__isnull=False),
                name="a_basket_has_an_owner",
            ),
        ]

    def __str__(self):
        return f"Basket {self.pk} ({'account ' + str(self.account_id) if self.account_id else 'device'})"


class BasketLine(models.Model):
    """One thing in a basket. The price is a snapshot from when it was put
    in, so a later change can be pointed out ("Price changed from GH₵X to
    GH₵Y"); what is charged is always the price at checkout."""

    basket = models.ForeignKey(Basket, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="in_baskets")
    option = models.ForeignKey(
        ProductOption, on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    quantity = models.PositiveSmallIntegerField(default=1)
    price_snapshot = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["added_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["basket", "product", "option"],
                name="a_basket_line_once",
            ),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product_id} in basket {self.basket_id}"
