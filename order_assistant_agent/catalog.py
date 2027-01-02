"""Mock catalog and co-purchase data.

In production, replace ITEMS with your catalog service and PAIRS with a call
to your recommendation model. Prices are whole cents to avoid float errors.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    name: str
    price_cents: int
    tags: frozenset[str] = frozenset()


ITEMS: tuple[Item, ...] = (
    Item("Spicy Chicken Burger", 950, frozenset({"spicy", "meat"})),
    Item("Hot Wings", 700, frozenset({"spicy", "meat"})),
    Item("Veggie Wrap", 800, frozenset({"vegetarian"})),
    Item("Fries", 300, frozenset({"vegetarian"})),
    Item("Cola", 250, frozenset({"drink"})),
    Item("Iced Tea", 280, frozenset({"drink"})),
)

MENU: dict[str, Item] = {item.name: item for item in ITEMS}
_BY_LOWER_NAME: dict[str, Item] = {item.name.lower(): item for item in ITEMS}

# Stand-in for a real recommendation model: items often bought together.
PAIRS: dict[str, tuple[str, ...]] = {
    "Spicy Chicken Burger": ("Fries", "Cola"),
    "Hot Wings": ("Cola", "Fries"),
    "Veggie Wrap": ("Iced Tea",),
    "Fries": ("Cola",),
}


def find_item(text: str) -> Item | None:
    """Finds a menu item by name, ignoring case and extra spaces."""
    return _BY_LOWER_NAME.get(" ".join(text.split()).lower())


def format_price(cents: int) -> str:
    """Formats whole cents as a decimal string, for example 950 -> "9.50"."""
    return f"{cents // 100}.{cents % 100:02d}"
