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

TASTE_WORDS = {
    "spicy": ["spicy", "spice", "hot food", "heat", "chilli", "chili"],
    "vegetarian": ["vegetarian", "veggie", "veg ", "no meat", "meat-free", "vegan"],
}


def price_of(item: str) -> float:
    return MENU[item]["price"]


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
