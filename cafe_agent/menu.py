"""The café menu and helpers to find items in free text.

In production, load this from your catalog service or database. It is plain
data here so the demo runs anywhere.
"""

import re

CURRENCY = "$"

# category order is also the order a meal is usually built in
CATEGORIES = ["mains", "sides", "drinks", "desserts"]

MENU: dict[str, dict] = {
    # mains
    "Spicy Chicken Burger": {
        "price": 9.50,
        "category": "mains",
        "tags": ["spicy"],
        "description": "Crispy chicken, chipotle mayo and pickled jalapeños.",
        "aliases": ["chicken burger", "spicy burger", "spicy chicken"],
    },
    "Classic Beef Burger": {
        "price": 9.00,
        "category": "mains",
        "tags": [],
        "description": "Beef patty, cheddar, lettuce, tomato and house sauce.",
        "aliases": ["beef burger", "classic burger", "cheeseburger"],
    },
    "Jalapeño Halloumi Wrap": {
        "price": 8.75,
        "category": "mains",
        "tags": ["spicy", "vegetarian"],
        "description": "Grilled halloumi, jalapeño salsa and slaw in a warm wrap.",
        "aliases": ["halloumi wrap", "jalapeno wrap", "jalapeño wrap", "halloumi"],
    },
    "Veggie Wrap": {
        "price": 8.00,
        "category": "mains",
        "tags": ["vegetarian"],
        "description": "Roasted peppers, hummus, spinach and feta.",
        "aliases": ["veg wrap", "vegetable wrap"],
    },
    "Margherita Flatbread": {
        "price": 8.50,
        "category": "mains",
        "tags": ["vegetarian"],
        "description": "Tomato, mozzarella and basil on a stone-baked flatbread.",
        "aliases": ["flatbread", "margherita", "pizza"],
    },
    # sides
    "Fries": {
        "price": 3.00,
        "category": "sides",
        "tags": ["vegetarian"],
        "description": "Skin-on fries with sea salt.",
        "aliases": ["chips", "regular fries", "plain fries"],
    },
    "Peri-Peri Fries": {
        "price": 3.50,
        "category": "sides",
        "tags": ["spicy", "vegetarian"],
        "description": "Fries tossed in smoky peri-peri seasoning.",
        "aliases": ["peri peri fries", "spicy fries", "peri-peri", "peri peri"],
    },
    "Side Salad": {
        "price": 3.25,
        "category": "sides",
        "tags": ["vegetarian"],
        "description": "Mixed leaves, cucumber and lemon dressing.",
        "aliases": ["salad"],
    },
    # drinks
    "Cola": {
        "price": 2.50,
        "category": "drinks",
        "tags": ["vegetarian"],
        "description": "Ice-cold cola.",
        "aliases": ["coke", "soda"],
    },
    "Iced Tea": {
        "price": 2.80,
        "category": "drinks",
        "tags": ["vegetarian", "cooling"],
        "description": "Peach iced tea, lightly sweetened.",
        "aliases": ["ice tea", "peach tea"],
    },
    "Mango Lassi": {
        "price": 3.50,
        "category": "drinks",
        "tags": ["vegetarian", "cooling"],
        "description": "Mango and yoghurt smoothie. Great with anything spicy.",
        "aliases": ["lassi", "mango smoothie"],
    },
    "Flat White": {
        "price": 3.20,
        "category": "drinks",
        "tags": ["vegetarian"],
        "description": "Double espresso with silky steamed milk.",
        "aliases": ["coffee", "flat-white"],
    },
    # desserts
    "Chocolate Brownie": {
        "price": 3.75,
        "category": "desserts",
        "tags": ["vegetarian"],
        "description": "Warm, fudgy and served with a pinch of sea salt.",
        "aliases": ["brownie", "chocolate"],
    },
    "Lemon Cheesecake": {
        "price": 4.25,
        "category": "desserts",
        "tags": ["vegetarian"],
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
    "Flat White": {"Chocolate Brownie": "coffee and chocolate"},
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
