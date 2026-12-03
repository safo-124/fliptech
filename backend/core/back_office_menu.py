"""The back office's menu, by job rather than by how the code is organised.

Django's own app list groups tables by Python app ("Providers", "Core",
"Axes"), which is how the code is laid out and not how anyone works. This
menu groups the tables staff use day to day by what they are for (Training,
Marketplace, Money, People), in plain words, with a red count beside the
ones that have work waiting (the same counts the Today page lists; see
core/today.py). Everything else, the rarely touched and the technical, stays
reachable under "All tables & settings" in the sidebar: nothing is hidden
from anyone who could open it before.

A link is shown only to staff who may view or change that table, the same
rule Django's app list uses, so the menu never offers a page that would
refuse them.
"""

from django.urls import NoReverseMatch, reverse

# (group, [(label, admin URL name or (app_label, model_name), count key)])
MENU = [
    (
        "Training",
        [
            ("Workshops", ("providers", "provider"), "workshops"),
            ("Trainers", ("providers", "traineraccount"), "trainers"),
            ("Site visits", ("providers", "verification"), ""),
            ("Enquiries", ("enquiries", "enquiry"), "enquiries"),
            ("Courses & intakes", ("catalog", "programme"), "catalog"),
            ("Online courses", ("courses", "courseoffer"), ""),
            ("Videos", ("providers", "providervideo"), "videos"),
            ("Reviews", ("providers", "centrereview"), ""),
            ("Complaints", ("providers", "complaint"), "complaints"),
        ],
    ),
    (
        "Marketplace",
        [
            ("Sellers", ("marketplace", "selleraccount"), "sellers"),
            ("Products", ("marketplace", "product"), "product_reports"),
            ("Orders", ("marketplace", "order"), "order_problems"),
        ],
    ),
    (
        "Money",
        [
            ("Money", "admin:money", ""),
            ("Payouts", "admin:payouts", "payouts_stuck"),
        ],
    ),
    (
        "People",
        [
            ("Learners", ("trainees", "traineeaccount"), ""),
            ("Buyers", ("accounts", "customeraccount"), ""),
            ("Staff", ("auth", "user"), ""),
        ],
    ),
]

# The pages that are not a table: who may see each.
PAGE_PERMISSIONS = {
    "admin:money": ("marketplace.view_order", "courses.view_coursepurchase"),
    "admin:payouts": ("marketplace.view_order",),
}


def _may_open(user, app_label, model_name):
    return user.has_perm(f"{app_label}.view_{model_name}") or user.has_perm(
        f"{app_label}.change_{model_name}"
    )


def _link(user, target):
    """(url, the path prefix that marks it current), or None if not allowed."""
    try:
        if isinstance(target, tuple):
            app_label, model_name = target
            if not _may_open(user, app_label, model_name):
                return None
            url = reverse(f"admin:{app_label}_{model_name}_changelist")
            return url, url
        if not any(user.has_perm(perm) for perm in PAGE_PERMISSIONS.get(target, ())):
            return None
        url = reverse(target)
        return url, url
    except NoReverseMatch:
        return None


def build(request, counts):
    """The menu for this request's user: groups of {label, url, count,
    active}, empty groups left out."""
    user = request.user
    path = request.path
    groups = []
    for title, entries in MENU:
        items = []
        for label, target, key in entries:
            link = _link(user, target)
            if link is None:
                continue
            url, prefix = link
            items.append(
                {
                    "label": label,
                    "url": url,
                    "count": counts.get(key, 0) if key else 0,
                    "active": path.startswith(prefix),
                }
            )
        if items:
            groups.append({"title": title, "items": items})
    return groups
