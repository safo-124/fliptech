"""The marketplace's daily jobs: asking buyers for a review, telling sellers
their Shop plan is about to end, and releasing held payments (buyer
protection) that are due, and telling shop followers about new products.

Run once a day by fliptech-freshness.service, after the freshness prompts.
Each text goes once: the row is stamped when it is sent, so running this
twice in a day (or by hand) sends nothing new.

Review requests go a few days after the question or the payment, long
enough for the handover to have happened, and only for the last month:
nobody remembers a bag they asked about in March. One text per number per
run, however many sellers they asked, so a busy buyer is not sent five.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from appsupport.notify import notify
from core.sms import send_sms
from marketplace.models import Order, PaymentStatus, ProductEnquiry, SellerPayment
from marketplace.reviews import token_for

ASK_AFTER_DAYS = 3
ASK_WITHIN_DAYS = 30
REMIND_DAYS_BEFORE = 3


def review_link(token):
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/marketplace/review/{token}"


class Command(BaseCommand):
    help = "Text buyers a review link, and remind sellers before their Shop plan ends."

    def handle(self, *args, **options):
        now = timezone.now()
        asked = self.ask_for_reviews(now)
        reminded = self.remind_plans(now)
        released = self.release_payments(now)
        from marketplace.alerts import tell_followers, tell_price_drops, tell_saved_searches

        followers = tell_followers(now)
        searches = tell_saved_searches(now)
        drops = tell_price_drops(now)
        from search.alerts import tell_training_alerts

        training = tell_training_alerts(now)
        pruned = self.prune_pending_photos(now)
        from core.money_page import check_stuck

        # Payments still "waiting" after an hour: asked about once more, in
        # case Paystack's word never reached the server.
        stuck = check_stuck(now)
        from marketplace.payout_notices import tell_staff

        # Payouts that could not be sent, after this morning's tries: one
        # email to staff, only when there are any.
        unsent = tell_staff()
        self.stdout.write(
            f"{pruned} unused waiting photo(s) deleted, "
            f"{asked} review request(s), {reminded} plan reminder(s) sent, "
            f"{released} held payment(s) released, {followers} follower(s) told of new products, "
            f"{searches} saved search(es) with new matches, {drops} price-drop text(s), "
            f"{training} training alert(s) texted, {stuck} waiting payment(s) checked, "
            f"{unsent} stuck payout(s) reported to staff."
        )

    def prune_pending_photos(self, now):
        """Photos taken for an item that was never saved: gone after a day,
        files and all (marketplace.models.PendingProductPhoto)."""
        from datetime import timedelta

        from marketplace.models import PendingProductPhoto

        stale = PendingProductPhoto.objects.filter(created_at__lt=now - timedelta(days=1))
        count = 0
        for photo in stale:
            photo.image.delete(save=False)
            photo.delete()
            count += 1
        return count

    def release_payments(self, now):
        """Buyer protection: pay sellers whose buyers have the goods, or
        whose handover is a few days old with no problem raised."""
        from marketplace import payouts

        released = 0
        for order in payouts.due_for_release(now).select_related("seller"):
            order = payouts.release(order)
            if order.payout in (Order.Payout.RELEASED, Order.Payout.SENDING):
                released += 1
            else:
                self.stderr.write(f"{order.reference}: {order.transfer_note}")
        return released

    def ask_for_reviews(self, now):
        window = (now - timedelta(days=ASK_WITHIN_DAYS), now - timedelta(days=ASK_AFTER_DAYS))
        texted = set()
        sent = 0
        # Orders first: somebody who paid has the most to say.
        orders = Order.objects.filter(
            status=PaymentStatus.PAID,
            paid_at__range=window,
            review_requested_at__isnull=True,
        ).select_related("seller")
        enquiries = ProductEnquiry.objects.filter(
            state=ProductEnquiry.State.SENT,
            created_at__range=window,
            review_requested_at__isnull=True,
        ).select_related("seller")
        for thing in [*orders, *enquiries]:
            phone = str(thing.buyer_phone)
            if phone in texted:
                continue
            is_order = isinstance(thing, Order)
            token = token_for(order=thing) if is_order else token_for(enquiry=thing)
            what = "your order of" if is_order else "your question about"
            message = (
                f"{settings.BRAND_NAME}: how was {thing.seller.business_name}? Tell other "
                f"buyers about {what} {thing.product_name}: {review_link(token)}"
            )
            notify(phone, message, send=send_sms)
            texted.add(phone)
            thing.review_requested_at = now
            thing.save(update_fields=["review_requested_at", "updated_at"])
            sent += 1
        return sent

    def remind_plans(self, now):
        sent = 0
        ending = (
            SellerPayment.objects.plans()
            .filter(
                status=PaymentStatus.PAID,
                ends_at__range=(now, now + timedelta(days=REMIND_DAYS_BEFORE)),
                reminded_at__isnull=True,
            )
            .select_related("seller")
        )
        for plan in ending:
            # Not if they have already paid for the month after.
            if (
                SellerPayment.objects.plans()
                .filter(seller=plan.seller, status=PaymentStatus.PAID, ends_at__gt=plan.ends_at)
                .exists()
            ):
                continue
            notify(
                plan.seller.phone,
                f"{settings.BRAND_NAME}: your Shop plan ends on "
                f"{timezone.localtime(plan.ends_at):%d %b}. Keep your extra products on show "
                f"by paying for another month in your seller dashboard: "
                f"{settings.PUBLIC_SITE_URL.rstrip('/')}/sell/shop",
                send=send_sms,
            )
            plan.reminded_at = now
            plan.save(update_fields=["reminded_at", "updated_at"])
            sent += 1
        return sent
