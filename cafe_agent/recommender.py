"""A small, explainable recommendation engine.

It scores every item that is not already in the order, then returns the top
few with the reason that scored highest. Swap this for a real model later:
the agent only depends on recommend_items() returning item, price and reason.
"""

from .menu import CATEGORIES, MENU, PAIRINGS

# How much each signal is worth.
W_MISSING_COURSE = 3.0  # the order has a main but no side / drink
W_PAIRING = 2.5  # a hand-picked pairing with something in the order
W_TASTE = 2.0  # matches the guest's taste preference
W_VIEWED = 1.5  # the guest asked about it but has not ordered it
W_COOLING = 1.0  # a cooling drink when the order is spicy
W_STARTER = 1.0  # nothing ordered yet: lead with mains

COURSE_REASON = {
    "sides": "every main needs a side",
    "drinks": "something to drink with it",
    "desserts": "to finish the meal",
}


def recommend_items(
    cart: dict,
    taste: str = "",
    viewed: list | None = None,
    focus: str | None = None,
    limit: int = 3,
) -> list[dict]:
    """focus is an item the guest asked about ("what goes with the fries?");
    it is treated as if it were in the order."""
    viewed = viewed or []
    in_cart = set(cart) | ({focus} if focus in MENU else set())
    have = {MENU[i]["category"] for i in in_cart if i in MENU}
    spicy_order = any("spicy" in MENU[i]["tags"] for i in in_cart if i in MENU)

    scored = []
    for item, info in MENU.items():
        if item in in_cart:
            continue
        # A vegetarian guest never gets meat suggested.
        if taste == "vegetarian" and "vegetarian" not in info["tags"]:
            continue

        signals: list[tuple[float, str]] = []
        cat = info["category"]

        if "mains" not in have and cat == "mains":
            reason = "a main to go with it" if in_cart else "a good place to start"
            signals.append((W_STARTER, reason))
        if "mains" in have and cat in ("sides", "drinks") and cat not in have:
            signals.append((W_MISSING_COURSE, COURSE_REASON[cat]))
        if {"mains", "sides", "drinks"} <= have and cat == "desserts":
            signals.append((W_MISSING_COURSE, COURSE_REASON[cat]))
        for ordered in in_cart:
            reason = PAIRINGS.get(ordered, {}).get(item)
            if reason:
                signals.append((W_PAIRING, f"{reason} (pairs with the {ordered})"))
        if taste and taste in info["tags"]:
            signals.append((W_TASTE, f"you said you like {taste}"))
        if item in viewed:
            signals.append((W_VIEWED, "you asked about it earlier"))
        if spicy_order and "cooling" in info["tags"]:
            signals.append((W_COOLING, "cools things down after something spicy"))

        if not signals:
            continue
        score = sum(w for w, _ in signals)
        best_reason = max(signals, key=lambda s: s[0])[1]
        scored.append((score, CATEGORIES.index(cat), item, best_reason))

    # highest score first; ties go to the course that comes first in a meal
    scored.sort(key=lambda s: (-s[0], s[1], s[2]))
    picks, cats_used = [], {}
    for score, _, item, reason in scored:
        cat = MENU[item]["category"]
        # at most two suggestions from one category keeps the list varied
        if cats_used.get(cat, 0) >= 2:
            continue
        cats_used[cat] = cats_used.get(cat, 0) + 1
        picks.append(
            {
                "item": item,
                "price": MENU[item]["price"],
                "reason": reason,
                "score": round(score, 2),
            }
        )
        if len(picks) == limit:
            break
    return picks
