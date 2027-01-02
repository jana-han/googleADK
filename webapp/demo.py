"""A scripted concierge for trying the interface without an API key.

It is not a model. It reads a message with simple rules, then calls the same
tools the real agents use, so the order, total and suggestions on screen come
from the real code. Use it to explore the interface and to work on the front
end offline. Free-form requests outside its rules get a short help message.
"""

import re
from typing import Any, cast

from google.adk.tools.tool_context import ToolContext

from order_assistant_agent import state as keys
from order_assistant_agent import tools
from order_assistant_agent.catalog import ITEMS, MENU, format_price
from order_assistant_agent.config import CURRENCY

# (agent label, text). The labels match the ones the live backend shows.
Said = tuple[str, str]

NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
NOT_NAMES = {"Hungry", "Looking", "Ready", "Here", "Fine", "Good", "Done", "Back"}
ADD_WORDS = ("add", "order", "get me", "i'll have", "i will have", "i want", "give me", "i'd like")
REMOVE_WORDS = ("remove", "drop", "delete", "take off", "cancel")
RECOMMEND_WORDS = (
    "recommend",
    "suggest",
    "goes with",
    "go with",
    "go well",
    "goes well",
    "pair",
    "what else",
    "anything else",
)
SUMMARY_WORDS = ("that's all", "thats all", "i'm done", "summar", "checkout", "check out", "review")
MENU_WORDS = ("menu", "what do you have", "what's available", "what can i")

NAME_PATTERN = re.compile(r"(?i:i'm|i am|my name is|this is)\s+([A-Z][A-Za-z'-]*)")
TASTE_PATTERN = re.compile(
    r"(?i:\b(?:like|love|prefer|enjoy|into)\s+(?:the\s+|my\s+)?(spicy|vegetarian)\b"
    r"|\bi(?:'m| am)\s+(vegetarian)\b)"
)
NUMBER_TOKEN = "|".join(["\\d+", *NUMBER_WORDS])

HELP = (
    "I can show the menu, add or remove items, suggest what goes with your order "
    "and review it. Try “Add two Veggie Wraps”."
)


class _Context:
    """Just enough of a tool context for the tools: a state dict."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state


def _plural(name: str, quantity: int) -> str:
    return name if quantity == 1 or name.endswith("s") else f"{name}s"


def _has(text: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in text for phrase in phrases)


def _money(amount: str) -> str:
    return f"{CURRENCY}{amount}"


class DemoConcierge:
    """Holds one session's state and answers messages with the real tools."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {}

    @property
    def _ctx(self) -> ToolContext:
        return cast(ToolContext, _Context(self.state))

    def respond(self, text: str) -> list[Said]:
        """Returns the replies for one user message."""
        lowered = text.lower()
        replies = self._profile(text)
        items = self._mentioned_items(lowered)

        if items and _has(lowered, REMOVE_WORDS):
            replies.append(self._remove(items))
        elif items and _has(lowered, ADD_WORDS):
            replies.append(self._add(items))
        elif _has(lowered, RECOMMEND_WORDS):
            replies.append(self._recommend())
        elif _has(lowered, SUMMARY_WORDS):
            replies.append(self._summary())
        elif _has(lowered, MENU_WORDS):
            replies.append(self._menu())
        elif items:
            replies.append(self._describe(items[0][0]))

        if not replies and "thank" in lowered:
            return [("Concierge", "You're welcome.")]
        return replies or [("Concierge", HELP)]

    def _profile(self, text: str) -> list[Said]:
        name_match = NAME_PATTERN.search(text)
        name = name_match.group(1) if name_match else None
        if name in NOT_NAMES:
            name = None
        taste_match = TASTE_PATTERN.search(text)
        taste = next((g for g in taste_match.groups() if g), None) if taste_match else None
        if name is None and taste is None:
            return []

        who: str | None = name or self.state.get(keys.NAME)
        if who:
            tools.save_profile(who, self._ctx, taste=taste)
        else:
            self.state[keys.TASTE] = taste.lower() if taste else None
        greeting = f"Nice to meet you, {name}." if name else "Noted."
        if taste:
            greeting += f" I'll keep {taste.lower()} in mind."
        return [("Concierge", greeting)]

    def _mentioned_items(self, lowered: str) -> list[tuple[str, int]]:
        """Finds menu items in a message, each with the quantity said before it."""
        found: list[tuple[str, int]] = []
        for item in ITEMS:
            full = item.name.lower()
            last_word = full.split()[-1]
            pattern = re.compile(
                rf"(?:\b({NUMBER_TOKEN})\s+)?\b(?:{re.escape(full)}|{re.escape(last_word)})s?\b"
            )
            match = pattern.search(lowered)
            if match:
                said = match.group(1)
                quantity = 1 if not said else int(said) if said.isdigit() else NUMBER_WORDS[said]
                found.append((item.name, quantity))
        return found

    def _add(self, items: list[tuple[str, int]]) -> Said:
        parts: list[str] = []
        for name, quantity in items:
            tools.record_view(name, self._ctx)
            result = tools.add_item(name, self._ctx, quantity=quantity)
            if result["status"] == "cart_full":
                limit = result["max_units"]
                return ("Menu", f"That would make the order too large. The limit is {limit} items.")
            if result["status"] == "invalid_quantity":
                return ("Menu", f"You can add up to {result['max_per_call']} at a time.")
            parts.append(f"{quantity} {_plural(name, quantity)}")
        return ("Menu", f"Added {' and '.join(parts)}. Your total is {self._total()}.")

    def _remove(self, items: list[tuple[str, int]]) -> Said:
        parts: list[str] = []
        for name, quantity in items:
            result = tools.remove_item(name, self._ctx, quantity=quantity)
            if result["status"] == "not_in_cart":
                return ("Menu", f"{name} isn't in your order.")
            parts.append(f"{quantity} {_plural(name, quantity)}")
        return ("Menu", f"Removed {' and '.join(parts)}. Your total is {self._total()}.")

    def _recommend(self) -> Said:
        result = tools.recommend(self._ctx)
        if result["status"] == "empty_cart":
            return ("Suggestions", "Add something first and I'll suggest what goes with it.")
        lines = [f"{s['item']}: {s['reason']}" for s in result["suggestions"]]
        return ("Suggestions", "Here's what I'd add.\n" + "\n".join(lines))

    def _summary(self) -> Said:
        cart: dict[str, int] = self.state.get(keys.CART, {})
        if not cart:
            return ("Summary", "Your order is empty. Add an item and I'll review it with you.")
        name = self.state.get(keys.NAME)
        lines = [f"{qty} x {item}" for item, qty in cart.items()]
        opening = f"Here's your order, {name}." if name else "Here's your order."
        return ("Summary", "\n".join([opening, *lines, f"Total {self._total()}"]))

    def _menu(self) -> Said:
        lines = [f"{i.name}: {_money(format_price(i.price_cents))}" for i in ITEMS]
        return ("Menu", "Here's the menu.\n" + "\n".join(lines))

    def _describe(self, name: str) -> Said:
        tools.record_view(name, self._ctx)
        price = _money(format_price(MENU[name].price_cents))
        return ("Menu", f"{name} is {price}. Say “add {name}” to order it.")

    def _total(self) -> str:
        return _money(self.state.get(keys.TOTAL, "0.00"))
