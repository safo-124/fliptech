"""The eighth trade category: Agriculture, Agribusiness & Agro-Processing.

Farming is one of the biggest sources of work in Ghana and fitted none of
the seven. This adds the category (last in order), its first trades, and
moves Food processing into it from Hospitality & Culinary Arts: turning crops
into products is agro-processing; cooking, baking and catering stay where
they are. Gardening stays in Personal, Home & Lifestyle (a home garden, not
a farm).

Nothing is deleted. A trade that already exists (by slug or by name) is
placed rather than made again, and only when staff have not placed it
elsewhere, so running this again changes nothing they chose. Workshops,
courses and products follow their trade, so those under Food processing
move with it.
"""

from django.db import migrations

SLUG = "agriculture-agribusiness"

CATEGORY = {
    "name": "Agriculture, Agribusiness & Agro-Processing",
    "icon": "sprout",
    "description": "Growing, rearing and processing: crop and vegetable farming, poultry, "
    "livestock, fish farming, beekeeping, agro-processing and running a farm as a business.",
    "synonyms": ["agriculture", "agric", "agro", "farm", "farming", "farmer", "agribusiness"],
    "display_order": 70,
}

# slug, name, words people search for
TRADES = [
    (
        "crop-farming",
        "Crop farming",
        ["farming", "farmer", "crops", "maize", "cassava", "yam", "plantain", "cocoa"],
    ),
    (
        "vegetable-farming",
        "Vegetable and greenhouse farming",
        ["vegetables", "greenhouse", "tomato", "pepper", "onion", "okro", "irrigation"],
    ),
    (
        "poultry-farming",
        "Poultry farming",
        ["poultry", "chicken", "chickens", "layers", "broilers", "eggs", "birds"],
    ),
    (
        "livestock-rearing",
        "Livestock rearing",
        ["livestock", "goats", "sheep", "pigs", "piggery", "cattle", "rabbits"],
    ),
    ("fish-farming", "Fish farming", ["fish", "aquaculture", "tilapia", "catfish", "pond"]),
    ("snail-farming", "Snail farming", ["snail", "snails", "snailery"]),
    ("mushroom-farming", "Mushroom farming", ["mushroom", "mushrooms"]),
    ("beekeeping", "Beekeeping", ["bees", "honey", "apiculture", "beekeeper"]),
    (
        "agro-processing",
        "Agro-processing",
        ["gari", "palm oil", "shea butter", "juice", "processing", "cassava processing"],
    ),
    (
        "agribusiness",
        "Agribusiness and farm management",
        ["agribusiness", "farm management", "agric business"],
    ),
]

MOVED = "food-processing"
MOVED_FROM = "hospitality-culinary"


def add(apps, schema_editor):
    TradeCategory = apps.get_model("catalog", "TradeCategory")
    Trade = apps.get_model("catalog", "Trade")
    category, _created = TradeCategory.objects.get_or_create(slug=SLUG, defaults=CATEGORY)
    for slug, name, synonyms in TRADES:
        trade = (
            Trade.objects.filter(slug=slug).first()
            or Trade.objects.filter(name__iexact=name).first()
        )
        if trade is None:
            Trade.objects.create(
                slug=slug, name=name, category=category, colour="leaf", synonyms=synonyms
            )
        elif trade.category_id is None:
            trade.category = category
            trade.save(update_fields=["category"])
    Trade.objects.filter(slug=MOVED, category__slug__in=[MOVED_FROM]).update(category=category)
    Trade.objects.filter(slug=MOVED, category__isnull=True).update(category=category)


def remove(apps, schema_editor):
    """Back as it was: Food processing to Hospitality, and the category
    gone. The trades stay (anything listed under them keeps its trade)."""
    TradeCategory = apps.get_model("catalog", "TradeCategory")
    Trade = apps.get_model("catalog", "Trade")
    back = TradeCategory.objects.filter(slug=MOVED_FROM).first()
    Trade.objects.filter(slug=MOVED, category__slug=SLUG).update(category=back)
    TradeCategory.objects.filter(slug=SLUG).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0011_category_sprout_icon"),
    ]

    operations = [migrations.RunPython(add, remove)]
