"""Link every existing row to its centre's first online course.

Until now a centre had one online course, so every lesson, purchase,
certificate, review and the rest meant that course. This names it on each
row. A centre with lessons or sales but no course page yet gets one made,
empty, as the studio would have on first open. Nothing is deleted; running
it again changes nothing.
"""

from django.db import migrations

LINKED = [
    ("courses", "CoursePurchase"),
    ("courses", "CoursePromoCode"),
    ("courses", "CourseBoost"),
    ("courses", "LessonProgress"),
    ("courses", "Certificate"),
    ("courses", "CourseReview"),
    ("courses", "LessonQuestion"),
    ("courses", "LessonPlayDay"),
    ("providers", "ProviderVideo"),
]


def link(apps, schema_editor):
    CourseOffer = apps.get_model("courses", "CourseOffer")
    Bundle = apps.get_model("marketplace", "Bundle")

    # Every centre something already points at needs a course to point to.
    needed = set()
    for app_label, name in LINKED:
        model = apps.get_model(app_label, name)
        needed |= set(model.objects.values_list("provider_id", flat=True).distinct())
    needed |= set(
        Bundle.objects.filter(seller__provider__isnull=False).values_list(
            "seller__provider_id", flat=True
        )
    )
    have = set(CourseOffer.objects.values_list("provider_id", flat=True))
    for provider_id in needed - have:
        CourseOffer.objects.create(provider_id=provider_id)

    first = {}
    for offer in CourseOffer.objects.order_by("created_at", "pk"):
        first.setdefault(offer.provider_id, offer.pk)

    for app_label, name in LINKED:
        model = apps.get_model(app_label, name)
        for provider_id, offer_id in first.items():
            model.objects.filter(provider_id=provider_id, course__isnull=True).update(
                course_id=offer_id
            )
    for bundle in Bundle.objects.filter(course__isnull=True, includes_course=True).select_related(
        "seller"
    ):
        offer_id = first.get(bundle.seller.provider_id)
        if offer_id:
            Bundle.objects.filter(pk=bundle.pk).update(course_id=offer_id)


class Migration(migrations.Migration):
    dependencies = [
        ("courses", "0006_online_courses_per_centre"),
        ("marketplace", "0022_online_courses_per_centre"),
        ("providers", "0026_online_courses_per_centre"),
    ]

    operations = [migrations.RunPython(link, migrations.RunPython.noop)]
