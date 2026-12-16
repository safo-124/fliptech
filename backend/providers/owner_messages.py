"""WhatsApp messages staff send to workshop owners from the back office.

Three messages go to owners today, all queued by the system and sent by a
person with a wa.me link: business-initiated WhatsApp needs Cloud API
credentials nobody has yet, and SMS is not built. When a real sender exists it
replaces the Send button and nothing else.

* "Someone has enquired" — queued with every enquiry. It lives here.
* "Your listing is live" — Section 09's last onboarding step, queued when a
  listing is published. It lives here.
* The 90-day check of fees and intake dates — see providers/freshness.py,
  which uses the helpers below for the number and the links.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from core.site_links import public_site_url
from enquiries.models import Enquiry
from enquiries.whatsapp import chat_url, provider_to_trainee

from .dashboard import make_dashboard_token
from .models import OwnerNotice, Provider, ProviderMembership


def owner_phone(provider):
    """The owner's own number when staff recorded one, else the listing's."""
    return provider.owner_phone or provider.contact_phone


def site_link(path):
    """An absolute link on the public site, or None when it has no address.

    None when PUBLIC_SITE_URL is unset: a relative path in a WhatsApp message
    is a link to nowhere, and it is better to leave the line out.
    """
    if not settings.PUBLIC_SITE_URL:
        return None
    return public_site_url(path)


def dashboard_link(provider):
    """The owner's tokenised dashboard, which needs no sign-in."""
    return site_link(f"dashboard/{make_dashboard_token(provider)}")


def listing_link(provider):
    """The public profile, at the address Section 04 gives it."""
    return site_link(f"{provider.area.slug}/{provider.slug}")


def dashboard_lines(provider):
    """The dashboard paragraph both messages end with, or "" without a site."""
    link = dashboard_link(provider)
    if not link:
        return ""
    days = settings.DASHBOARD_TOKEN_TTL_SECONDS // 86400
    return (
        f"\n\nYou can see your listing and the enquiries you have received here "
        f"(the link works for {days} days):\n{link}"
    )


def greeting(provider):
    return f"Hello {provider.owner_name}, " if provider.owner_name else "Hello, "


# --- "Someone has enquired" ---------------------------------------------------


def queue_enquiry_alert(enquiry):
    """Queue the alert for an enquiry that has just been sent.

    Called in the same transaction as the enquiry is created. One per
    enquiry: the constraint on OwnerNotice holds that even against a retry.
    """
    notice, _ = OwnerNotice.objects.get_or_create(
        enquiry=enquiry,
        defaults={"provider": enquiry.provider, "kind": OwnerNotice.Kind.NEW_ENQUIRY},
    )
    return notice


# How long an enquiry may go unanswered in the chat before staff chase it.
FOLLOW_UP_AFTER = timedelta(hours=24)


def enquiry_alerts_waiting(now=None):
    """Unsent alerts for enquiries a workshop has not answered, oldest first.

    The workshop is told in the chat the moment an enquiry arrives
    (marketplace/chat.py). Staff step in only when that has not worked: a
    day has gone by with no reply, or, at once, the workshop has nobody with
    a trainer account to reply with. Oldest first because this is the queue
    where an hour matters: a trainee who asked three workshops tends to go
    with whoever answers first. Not for an enquiry answered or marked as spam
    since, nor for a listing suspended since.
    """
    now = now or timezone.now()
    claimed = ProviderMembership.objects.filter(provider=OuterRef("provider"))
    return (
        OwnerNotice.objects.filter(
            kind=OwnerNotice.Kind.NEW_ENQUIRY,
            sent_at__isnull=True,
            provider__status=Provider.Status.PUBLISHED,
            enquiry__state=Enquiry.State.SENT,
        )
        .exclude(enquiry__outcome__replied=True)
        .annotate(claimed=Exists(claimed))
        .filter(Q(created_at__lte=now - FOLLOW_UP_AFTER) | Q(claimed=False))
        .select_related("provider", "provider__area", "enquiry", "enquiry__programme")
        .order_by("created_at", "pk")
    )


def _has_chat(enquiry):
    return enquiry.messages.exists()


def enquiry_message(enquiry):
    provider = enquiry.provider
    course = f'"{enquiry.programme.title}"' if enquiry.programme else "your training"
    text = (
        f"{greeting(provider)}this is {settings.BRAND_NAME} Skills Hub. Someone has enquired "
        f"about {course} at {provider.name}. Their reference is {enquiry.reference_code}."
    )
    if _has_chat(enquiry):
        # The trainee's message waits in the chat, and their number is theirs
        # to share: the owner is sent to sign in and answer it there.
        reply = site_link("inbox")
        text += "\n\nThey are waiting for your answer in your messages on the site."
        if reply:
            text += (
                f"\n\nSign in with your phone number to read and reply:\n{reply}"
                f"\n\nOr open the {settings.BRAND_NAME} app and go to Me, then Business messages."
            )
        return text + dashboard_lines(provider)
    details = []
    if enquiry.trainee_name:
        details.append(f"Name: {enquiry.trainee_name}")
    details.append(f"Phone: {enquiry.trainee_phone}")
    if enquiry.message:
        details.append(f"Their message: {enquiry.message}")
    text += "\n\n" + "\n".join(details)
    # The reply opens WhatsApp to the trainee with a greeting that names the
    # workshop and quotes the reference, because the trainee asked several.
    text += (
        "\n\nReply to them on WhatsApp, as soon as you can — trainees often ask more "
        f"than one workshop:\n{provider_to_trainee(enquiry)}"
    )
    return text + dashboard_lines(provider)


def enquiry_alert_url(notice):
    return chat_url(owner_phone(notice.provider), enquiry_message(notice.enquiry))


# --- "Your listing is live" ---------------------------------------------------


def queue_live_notice(provider):
    """Queue the notice for a listing that has just been published.

    Called inside publish_provider's transaction. One waiting notice per
    listing: publishing again before anyone sent the first does not ask staff
    to message the owner twice.
    """
    notice, _ = OwnerNotice.objects.get_or_create(
        provider=provider,
        kind=OwnerNotice.Kind.LISTING_LIVE,
        sent_at=None,
    )
    return notice


def live_notices_waiting():
    """Unsent notices for listings that are still live.

    A listing suspended before anyone told the owner it was live should not
    produce a message saying it is.
    """
    return (
        OwnerNotice.objects.filter(
            kind=OwnerNotice.Kind.LISTING_LIVE,
            sent_at__isnull=True,
            provider__status=Provider.Status.PUBLISHED,
        )
        .select_related("provider", "provider__area")
        .order_by("created_at", "pk")
    )


def live_message(provider):
    text = (
        f"{greeting(provider)}this is {settings.BRAND_NAME} Skills Hub. Your listing for "
        f"{provider.name} is now live, so trainees can find you and send enquiries."
    )
    link = listing_link(provider)
    if link:
        text += (
            f"\n\nPlease check it is right — the fees, start dates and photographs are what "
            f"trainees will see:\n{link}"
        )
    text += "\n\nIf anything is wrong, reply here and we will fix it."
    return text + dashboard_lines(provider)


def live_url(provider):
    return chat_url(owner_phone(provider), live_message(provider))


@transaction.atomic
def mark_notice_sent(notice, *, actor, now=None):
    """Stamp a notice as sent. False if someone else sent it first."""
    now = now or timezone.now()
    updated = OwnerNotice.objects.filter(pk=notice.pk, sent_at__isnull=True).update(
        sent_at=now, sent_by=actor
    )
    if updated:
        notice.sent_at = now
        notice.sent_by = actor
    return bool(updated)


def claim_message(provider):
    """What an officer sends after offering a listing to its owner.

    Not an OwnerNotice, so not on the "Messages to send" page. The three kinds
    there are queued by the system and sent later by whoever is holding the
    phone; this one is a particular officer finishing a particular decision,
    and queuing it would separate the sending from the deciding.

    It leads with the listing, not the offer. "Your workshop is on our site" is
    something the owner can check in a second; "you have been offered
    ownership" is a sentence nobody expects to read about their own yard.
    """
    text = (
        f"{greeting(provider)}this is {settings.BRAND_NAME} Skills Hub. We listed "
        f"{provider.name} after visiting, and trainees are finding you through it."
    )
    link = listing_link(provider)
    if link:
        text += f"\n\nThis is the page:\n{link}"
    text += (
        f"\n\nThe listing is yours to run, but no account is attached to it yet, so nobody "
        f"can change the fees or the start dates. Sign in with this number and it will be "
        f"waiting for you to accept:\n{site_link('/trainer/dashboard')}"
        f"\n\nThere is no code to type — signing in with this number is enough. If you would "
        f"rather the listing came down, reply here and we will take it off."
    )
    return text


def claim_url(provider, phone):
    """`phone` rather than the listing's own number: the offer was made to a
    particular number, and that is the one to tell."""
    return chat_url(phone, claim_message(provider))
