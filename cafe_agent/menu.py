"""The café menu and helpers to find items in free text.

In production, load this from your catalog service or database. It is plain
data here so the demo runs anywhere.
"""

import re

CURRENCY = "$"

# category order is also the order a meal is usually built in
CATEGORIES = ["breakfast", "mains", "sides", "drinks", "desserts"]

# Times of day an item suits, used by the recommender:
#   morning  5:00-10:59     lunch  11:00-14:59
#   afternoon 15:00-17:29   evening 17:30 onwards
# Tags used for weather: "warming" (good when cold or wet), "refreshing"
# (good when hot), "hot_drink" and "cold_drink".

MENU: dict[str, dict] = {
    # breakfast
    "Butter Croissant": {
        "price": 3.20,
        "category": "breakfast",
        "tags": ["vegetarian"],
        "best_for": ["morning", "afternoon"],
        "description": "Flaky, all-butter and baked this morning.",
        "aliases": ["croissant"],
    },
    "Avocado Toast": {
        "price": 7.50,
        "category": "breakfast",
        "tags": ["vegetarian"],
        "best_for": ["morning"],
        "description": "Smashed avocado, chilli flakes and lime on sourdough.",
        "aliases": ["avo toast", "avocado"],
    },
    "Bacon & Egg Roll": {
        "price": 6.50,
        "category": "breakfast",
        "tags": ["warming"],
        "best_for": ["morning"],
        "description": "Smoked bacon and a fried egg in a soft brioche roll.",
        "aliases": ["bacon and egg roll", "bacon roll", "egg roll", "breakfast roll"],
    },
    # mains
    "Spicy Chicken Burger": {
        "price": 9.50,
        "category": "mains",
        "tags": ["spicy"],
        "best_for": ["lunch", "evening"],
        "description": "Crispy chicken, chipotle mayo and pickled jalapeños.",
        "aliases": ["chicken burger", "spicy burger", "spicy chicken"],
    },
    "Classic Beef Burger": {
        "price": 9.00,
        "category": "mains",
        "tags": [],
        "best_for": ["lunch", "evening"],
        "description": "Beef patty, cheddar, lettuce, tomato and house sauce.",
        "aliases": ["beef burger", "classic burger", "cheeseburger"],
    },
    "Jalapeño Halloumi Wrap": {
        "price": 8.75,
        "category": "mains",
        "tags": ["spicy", "vegetarian"],
        "best_for": ["lunch", "evening"],
        "description": "Grilled halloumi, jalapeño salsa and slaw in a warm wrap.",
        "aliases": ["halloumi wrap", "jalapeno wrap", "jalapeño wrap", "halloumi"],
    },
    "Veggie Wrap": {
        "price": 8.00,
        "category": "mains",
        "tags": ["vegetarian"],
        "best_for": ["lunch"],
        "description": "Roasted peppers, hummus, spinach and feta.",
        "aliases": ["veg wrap", "vegetable wrap"],
    },
    "Margherita Flatbread": {
        "price": 8.50,
        "category": "mains",
        "tags": ["vegetarian"],
        "best_for": ["lunch", "evening"],
        "description": "Tomato, mozzarella and basil on a stone-baked flatbread.",
        "aliases": ["flatbread", "margherita", "pizza"],
    },
    "Tomato Basil Soup": {
        "price": 6.25,
        "category": "mains",
        "tags": ["vegetarian", "warming"],
        "best_for": ["lunch", "evening"],
        "description": "Slow-roasted tomato soup with basil oil and warm sourdough.",
        "aliases": ["soup", "tomato soup"],
    },
    # sides
    "Fries": {
        "price": 3.00,
        "category": "sides",
        "tags": ["vegetarian"],
        "best_for": ["lunch", "evening"],
        "description": "Skin-on fries with sea salt.",
        "aliases": ["chips", "regular fries", "plain fries"],
    },
    "Peri-Peri Fries": {
        "price": 3.50,
        "category": "sides",
        "tags": ["spicy", "vegetarian"],
        "best_for": ["lunch", "evening"],
        "description": "Fries tossed in smoky peri-peri seasoning.",
        "aliases": ["peri peri fries", "spicy fries", "peri-peri", "peri peri"],
    },
    "Side Salad": {
        "price": 3.25,
        "category": "sides",
        "tags": ["vegetarian", "refreshing"],
        "best_for": ["lunch", "evening"],
        "description": "Mixed leaves, cucumber and lemon dressing.",
        "aliases": ["salad"],
    },
    # drinks
    "Cola": {
        "price": 2.50,
        "category": "drinks",
        "tags": ["vegetarian", "cold_drink", "refreshing"],
        "best_for": ["lunch", "evening"],
        "description": "Ice-cold cola.",
        "aliases": ["coke", "soda"],
    },
    "Iced Tea": {
        "price": 2.80,
        "category": "drinks",
        "tags": ["vegetarian", "cooling", "cold_drink", "refreshing"],
        "best_for": ["lunch", "afternoon"],
        "description": "Peach iced tea, lightly sweetened.",
        "aliases": ["ice tea", "peach tea"],
    },
    "Mango Lassi": {
        "price": 3.50,
        "category": "drinks",
        "tags": ["vegetarian", "cooling", "cold_drink", "refreshing"],
        "best_for": ["lunch", "evening"],
        "description": "Mango and yoghurt smoothie. Great with anything spicy.",
        "aliases": ["lassi", "mango smoothie"],
    },
    "Flat White": {
        "price": 3.20,
        "category": "drinks",
        "tags": ["vegetarian", "hot_drink", "warming"],
        "best_for": ["morning", "afternoon"],
        "description": "Double espresso with silky steamed milk.",
        "aliases": ["coffee", "flat-white"],
    },
    "Cappuccino": {
        "price": 3.40,
        "category": "drinks",
        "tags": ["vegetarian", "hot_drink", "warming"],
        "best_for": ["morning", "afternoon"],
        "description": "Espresso with a deep cap of foamed milk.",
        "aliases": ["capuccino", "cappucino"],
    },
    "Hot Chocolate": {
        "price": 3.60,
        "category": "drinks",
        "tags": ["vegetarian", "hot_drink", "warming"],
        "best_for": ["afternoon", "evening"],
        "description": "Rich dark hot chocolate, topped with whipped cream.",
        "aliases": ["hot choc", "cocoa"],
    },
    "Iced Latte": {
        "price": 3.80,
        "category": "drinks",
        "tags": ["vegetarian", "cold_drink", "refreshing"],
        "best_for": ["morning", "afternoon"],
        "description": "Double espresso over ice with cold milk.",
        "aliases": ["iced coffee", "latte", "ice latte"],
    },
    "Fresh Lemonade": {
        "price": 3.20,
        "category": "drinks",
        "tags": ["vegetarian", "cold_drink", "refreshing"],
        "best_for": ["lunch", "afternoon"],
        "description": "Squeezed lemons, mint and a little sugar, over ice.",
        "aliases": ["lemonade"],
    },
    # desserts
    "Chocolate Brownie": {
        "price": 3.75,
        "category": "desserts",
        "tags": ["vegetarian"],
        "best_for": ["afternoon", "evening"],
        "description": "Warm, fudgy and served with a pinch of sea salt.",
        "aliases": ["brownie", "chocolate"],
    },
    "Lemon Cheesecake": {
        "price": 4.25,
        "category": "desserts",
        "tags": ["vegetarian"],
        "best_for": ["afternoon", "evening"],
        "description": "Baked cheesecake with a sharp lemon curd top.",
        "aliases": ["cheesecake"],
    },
}

# Hand-picked pairings, with the reason a waiter would give.
PAIRINGS: dict[str, dict[str, str]] = {
    "Spicy Chicken Burger": {
        "Peri-Peri Fries": "keeps the heat going",
        "Mango Lassi": "cools the chipotle down",
    },
    "Classic Beef Burger": {"Fries": "the classic combo", "Cola": "the classic combo"},
    "Jalapeño Halloumi Wrap": {"Mango Lassi": "balances the jalapeño"},
    "Veggie Wrap": {"Side Salad": "keeps it light", "Iced Tea": "fresh and light"},
    "Margherita Flatbread": {"Side Salad": "a fresh side", "Iced Tea": "light and fruity"},
    "Fries": {"Cola": "salty and fizzy"},
    "Flat White": {"Chocolate Brownie": "coffee and chocolate", "Butter Croissant": "the classic morning pair"},
    "Cappuccino": {"Butter Croissant": "the classic morning pair"},
    "Butter Croissant": {"Flat White": "the classic morning pair"},
    "Avocado Toast": {"Flat White": "a proper brunch", "Fresh Lemonade": "bright and fresh"},
    "Bacon & Egg Roll": {"Cappuccino": "a proper breakfast"},
    "Tomato Basil Soup": {"Side Salad": "a light lunch", "Hot Chocolate": "a cosy pairing"},
}

# How the guest feels today. The host asks at the start of a visit and the
# recommender leans towards items that suit the mood.
MOODS: dict[str, dict] = {
    "light": {"label": "Something light", "emoji": "🥗", "reason": "light, as you wanted",
              "words": ["light", "peckish", "not very hungry", "not that hungry", "snack", "small"]},
    "hungry": {"label": "Really hungry", "emoji": "🍔", "reason": "hearty and filling",
               "words": ["hungry", "starving", "hearty", "filling", "famished", "big appetite", "something big"]},
    "comfort": {"label": "Comfort food", "emoji": "🍲", "reason": "proper comfort food",
                "words": ["comfort", "cosy", "cozy", "warm me up", "rough day", "bad day"]},
    "treat": {"label": "Treat myself", "emoji": "🍰", "reason": "a treat you deserve",
              "words": ["treat", "sweet", "indulge", "celebrat", "spoil", "dessert"]},
    "spicy": {"label": "Something spicy", "emoji": "🌶️", "reason": "it has a kick",
              "words": ["adventurous", "spicy", "a kick", "something hot", "fiery"]},
    "healthy": {"label": "Healthy", "emoji": "🥑", "reason": "fresh and healthy",
                "words": ["healthy", "fresh", "clean", "on a diet", "nutritious", "green"]},
    "energy": {"label": "Need energy", "emoji": "☕", "reason": "a proper pick-me-up",
               "words": ["energy", "tired", "sleepy", "wake me", "wake up", "caffeine", "pick-me-up",
                         "pick me up", "exhausted", "long day"]},
}

ITEM_MOODS: dict[str, list[str]] = {
    "Butter Croissant": ["light"],
    "Avocado Toast": ["healthy", "light"],
    "Bacon & Egg Roll": ["hungry", "comfort"],
    "Spicy Chicken Burger": ["hungry", "spicy"],
    "Classic Beef Burger": ["hungry", "comfort"],
    "Jalapeño Halloumi Wrap": ["spicy", "hungry"],
    "Veggie Wrap": ["healthy", "light"],
    "Margherita Flatbread": ["comfort", "hungry"],
    "Tomato Basil Soup": ["comfort", "light", "healthy"],
    "Fries": ["comfort", "hungry"],
    "Peri-Peri Fries": ["spicy"],
    "Side Salad": ["light", "healthy"],
    "Cola": ["energy"],
    "Iced Tea": ["light"],
    "Mango Lassi": ["healthy", "light"],
    "Flat White": ["energy"],
    "Cappuccino": ["energy", "comfort"],
    "Hot Chocolate": ["comfort", "treat"],
    "Iced Latte": ["energy"],
    "Fresh Lemonade": ["light", "healthy"],
    "Chocolate Brownie": ["treat", "comfort"],
    "Lemon Cheesecake": ["treat"],
}

# Upgrades a waiter offers once an item is ordered, best first. An upgraded
# line is its own order line, named "Item (Upgrade)", e.g. "Flat White (Large)".
_LARGE_HOT = {"name": "Large", "price": 0.60, "pitch": "make it a large"}
_LARGE_COLD = {"name": "Large", "price": 0.70, "pitch": "make it a large"}
_SHOT = {"name": "Extra shot", "price": 0.50, "pitch": "add an extra shot"}
_MEAL = {"name": "Meal", "price": 4.00, "pitch": "make it a meal with fries and a cola", "includes": ["sides", "drinks"]}
_ICE_CREAM = {"name": "With ice cream", "price": 1.00, "pitch": "add a scoop of vanilla ice cream"}
UPGRADES: dict[str, list[dict]] = {
    "Butter Croissant": [{"name": "Warm with jam", "price": 0.50, "pitch": "have it warm with jam"}],
    "Avocado Toast": [{"name": "Poached egg", "price": 1.50, "pitch": "add a poached egg"}],
    "Bacon & Egg Roll": [{"name": "Hash brown", "price": 1.20, "pitch": "add a hash brown"}],
    "Spicy Chicken Burger": [_MEAL, {"name": "Extra cheese", "price": 1.00, "pitch": "add extra cheese"}],
    "Classic Beef Burger": [_MEAL, {"name": "Double patty", "price": 2.50, "pitch": "make it a double"}],
    "Jalapeño Halloumi Wrap": [_MEAL],
    "Veggie Wrap": [_MEAL, {"name": "Add halloumi", "price": 1.50, "pitch": "add grilled halloumi"}],
    "Margherita Flatbread": [_MEAL, {"name": "Add burrata", "price": 2.00, "pitch": "add burrata"}],
    "Tomato Basil Soup": [{"name": "With sourdough", "price": 1.20, "pitch": "add warm sourdough"},
                          {"name": "Large bowl", "price": 1.50, "pitch": "make it a large bowl"}],
    "Fries": [{"name": "Large", "price": 1.00, "pitch": "make them large"}],
    "Peri-Peri Fries": [{"name": "Large", "price": 1.00, "pitch": "make them large"}],
    "Side Salad": [{"name": "Add halloumi", "price": 2.00, "pitch": "add grilled halloumi"}],
    "Cola": [_LARGE_COLD],
    "Iced Tea": [_LARGE_COLD],
    "Mango Lassi": [_LARGE_COLD],
    "Fresh Lemonade": [_LARGE_COLD],
    "Flat White": [_LARGE_HOT, _SHOT],
    "Cappuccino": [_LARGE_HOT, _SHOT],
    "Hot Chocolate": [_LARGE_HOT, {"name": "Whipped cream", "price": 0.50, "pitch": "add whipped cream"}],
    "Iced Latte": [_LARGE_COLD, _SHOT],
    "Chocolate Brownie": [_ICE_CREAM],
    "Lemon Cheesecake": [_ICE_CREAM],
}

TASTE_WORDS = {
    "spicy": ["spicy", "spice", "hot food", "heat", "chilli", "chili"],
    "vegetarian": ["vegetarian", "veggie", "veg ", "no meat", "meat-free", "vegan"],
}


_LINE = re.compile(r"^(.+?) \(([^()]+)\)$")


def split_line(key: str) -> tuple[str, str]:
    """'Flat White (Large)' -> ('Flat White', 'Large'); 'Fries' -> ('Fries', '')."""
    m = _LINE.match(key)
    if m and m.group(1) in MENU and _upgrade(m.group(1), m.group(2)):
        return m.group(1), m.group(2)
    return key, ""


def base_item(key: str) -> str:
    return split_line(key)[0]


def line_name(item: str, upgrade: str) -> str:
    return f"{item} ({upgrade})" if upgrade else item


def is_line(key: str) -> bool:
    """True for a menu item or an upgraded one."""
    return base_item(key) in MENU


def _upgrade(item: str, name: str) -> dict | None:
    for u in UPGRADES.get(item, []):
        if u["name"].lower() == name.strip().lower():
            return u
    return None


def upgrade_of(key: str) -> dict | None:
    item, upgrade = split_line(key)
    return _upgrade(item, upgrade) if upgrade else None


def upgrades_for(item: str) -> list[dict]:
    """What a waiter can offer for an item, with prices."""
    return [{k: u[k] for k in ("name", "price", "pitch")} for u in UPGRADES.get(base_item(item), [])]


def find_upgrade(item: str, text: str) -> dict | None:
    """The upgrade of item that text names: 'large', 'make it a meal', 'extra shot'."""
    lowered = text.lower()
    for u in UPGRADES.get(base_item(item), []):
        words = [u["name"].lower(), *(w for w in re.findall(r"[a-z]{4,}", u["name"].lower()) if w not in ("with", "make", "extra", "plus"))]
        if any(re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", lowered) for w in words):
            return u
    if re.search(r"\b(?:upsize|bigger|go large|larger)\b", lowered):
        return next((u for u in UPGRADES.get(base_item(item), []) if "large" in u["name"].lower()), None)
    return None


def price_of(item: str) -> float:
    base, _ = split_line(item)
    extra = upgrade_of(item)
    return round(MENU[base]["price"] + (extra["price"] if extra else 0.0), 2)


def normalize_mood(text: str) -> str:
    """Maps free text like 'I'm starving' or a mood key to a mood key, or ''."""
    lowered = f" {text.lower().strip()} "
    if lowered.strip() in MOODS:
        return lowered.strip()
    for key, mood in MOODS.items():
        if any(w in lowered for w in mood["words"]) or mood["label"].lower() in lowered:
            return key
    return ""


def money(amount: float) -> str:
    return f"{CURRENCY}{amount:.2f}"


def normalize_taste(taste: str) -> str:
    """Maps free text like 'I love spicy food' to a known taste key, or ''."""
    text = f" {taste.lower()} "
    for key, words in TASTE_WORDS.items():
        if any(w in text for w in words):
            return key
    return ""


def _search_terms() -> list[tuple[str, str]]:
    """(term, item) pairs, longest first, so 'peri-peri fries' wins over 'fries'."""
    terms = []
    for item, info in MENU.items():
        terms.append((item.lower(), item))
        for alias in info["aliases"]:
            terms.append((alias.lower(), item))
    return sorted(terms, key=lambda t: len(t[0]), reverse=True)


_TERMS = _search_terms()


def resolve_item(name: str) -> str | None:
    """Finds the menu item a user or model meant: exact, case-insensitive or alias."""
    if name in MENU:
        return name
    if split_line(name.strip())[1]:
        return base_item(name.strip())
    wanted = name.strip().lower()
    for term, item in _TERMS:
        if wanted == term:
            return item
    # 'the spicy chicken burger please' -> Spicy Chicken Burger
    found = find_items(wanted)
    return found[0][1] if len(found) == 1 else None


def find_items(text: str) -> list[tuple[int, str]]:
    """Every menu item mentioned in text, as (position, item), in reading order."""
    lowered = text.lower()
    taken = [False] * len(lowered)
    hits = []
    for term, item in _TERMS:
        for m in re.finditer(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", lowered):
            if any(taken[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            hits.append((m.start(), item))
    hits.sort()
    # the same item twice in one sentence counts once
    seen, result = set(), []
    for pos, item in hits:
        if item not in seen:
            seen.add(item)
            result.append((pos, item))
    return result


def find_lines(text: str) -> list[str]:
    """Upgraded lines named word for word, such as 'Spicy Chicken Burger (Meal)'."""
    found = []
    for item in MENU:
        for m in re.finditer(re.escape(item) + r" \(([^()]+)\)", text, re.I):
            key = line_name(item, m.group(1))
            if split_line(key)[1] and key not in found:
                found.append(line_name(item, _upgrade(item, m.group(1))["name"]))
    return found


def similar_items(text: str, limit: int = 3) -> list[str]:
    """Items sharing a word with text, e.g. 'burger' -> both burgers."""
    words = {w for w in re.findall(r"[a-zé-]+", text.lower()) if len(w) > 2}
    words -= {"the", "and", "with", "please", "some"}
    matches = []
    for item, info in MENU.items():
        names = " ".join([item, *info["aliases"]]).lower()
        if any(re.search(r"(?<![\w-])" + re.escape(w) + r"s?(?![\w-])", names) for w in words):
            matches.append(item)
    return matches[:limit]
