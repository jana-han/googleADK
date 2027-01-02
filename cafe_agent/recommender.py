"""A small, explainable recommendation engine.

It scores every item that is not already in the order, then returns the top
few with the reason that scored highest. Signals:

    the guest's usual at this time of day      (order history)
    items they have ordered before             (order history)
    what suits the time of day                 (context: morning, lunch...)
    what suits the weather                     (context: hot, cold, rainy)
    how they feel today                        (the mood they told the host)
    a missing course, hand-picked pairings, their taste, what they looked at

Swap this for a real model later: the agent only depends on recommend_items()
returning item, price and reason.
"""

from .menu import CATEGORIES, ITEM_MOODS, MENU, MOODS, PAIRINGS, base_item, upgrade_of

W_USUAL = 3.5  # in the guest's usual order for this time of day
W_MOOD = 4.5  # suits how the guest said they feel today
W_MISSING_COURSE = 3.0  # the order has food but no drink / side
W_PAIRING = 2.5  # a hand-picked pairing with something in the order
W_WEATHER = 2.0  # warming when cold or wet, refreshing when hot
W_TASTE = 2.0  # matches the guest's taste preference
W_PERIOD = 1.5  # suits the time of day
W_VIEWED = 1.5  # the guest asked about it but has not ordered it
W_FAVOURITE = 1.0  # ordered before, at any time
W_COOLING = 1.0  # a cooling drink when the order is spicy
W_STARTER = 1.0  # nothing to eat yet: lead with food...
W_MEAL_STARTER = 2.5  # ...and lead harder at mealtimes
P_WRONG_WEATHER = -3.0  # a hot drink on a hot day, an iced one in the cold
P_WRONG_TIME_FOOD = -2.5  # a burger at breakfast
P_WRONG_TIME_DRINK = -1.0  # a cola at breakfast
P_SECOND_DRINK = -2.5  # they already have a drink
P_SECOND_MAIN = -3.0  # they already have something to eat

COURSE_REASON = {
    "sides": "every main needs a side",
    "drinks": "something to drink with it",
    "desserts": "to finish the meal",
}

PERIOD_PHRASE = {
    "morning": "a morning favourite",
    "lunch": "popular at lunchtime",
    "afternoon": "an afternoon pick-me-up",
    "evening": "popular in the evening",
}

FOOD = ("breakfast", "mains")

STARTER_REASONS = {"a good place to start", "something to eat with it"}

GENERIC_REASONS = STARTER_REASONS | set(COURSE_REASON.values()) | set(PERIOD_PHRASE.values())

TASTE_REASON = {"spicy": "you like spicy food", "vegetarian": "vegetarian, as you prefer"}


def _weather_signal(info: dict, weather: dict) -> tuple[float, str] | None:
    tags = info["tags"]
    feel, wet, summary = weather.get("feel"), weather.get("wet"), weather.get("summary", "")
    if not feel:
        return None
    drink = info["category"] == "drinks"
    if (feel == "cold" or wet) and "warming" in tags:
        return W_WEATHER, f"it's {summary}, so something warming" if drink else f"warm and filling on a {summary} day"
    if feel == "hot" and "refreshing" in tags:
        return W_WEATHER, f"it's {summary}, so something cold" if drink else f"light and fresh on a {summary} day"
    if feel == "hot" and "hot_drink" in tags:
        return P_WRONG_WEATHER, ""
    if feel == "cold" and "cold_drink" in tags:
        return P_WRONG_WEATHER, ""
    return None


def _times(n: int) -> str:
    return "once" if n == 1 else "twice" if n == 2 else f"{n} times"


def recommend_items(
    cart: dict,
    taste: str = "",
    viewed: list | None = None,
    focus: str | None = None,
    context: dict | None = None,
    habits: dict | None = None,
    limit: int = 3,
    mood: str = "",
) -> list[dict]:
    """focus is an item the guest asked about ("what goes with the fries?");
    it is treated as if it were in the order. context is the session's
    context (period, weather); habits is OrderHistory.insights()."""
    viewed = viewed or []
    context = context or {}
    habits = habits or {}
    period = context.get("period", "")
    weather = context.get("weather") or {}
    # Upgraded lines ("Flat White (Large)") count as their menu item.
    usual_meta = habits.get("usual") or {}
    usual = {base_item(i): q for i, q in usual_meta.get("items", {}).items()}
    usual_counts = {base_item(i): n for i, n in usual_meta.get("counts", {}).items()}
    favourites: dict[str, int] = {}
    for f in habits.get("favourites", []):
        favourites[base_item(f["item"])] = favourites.get(base_item(f["item"]), 0) + f["times"]

    in_cart = {base_item(i) for i in cart} | ({focus} if focus in MENU else set())
    have = {MENU[i]["category"] for i in in_cart if i in MENU}
    covered = set()  # a meal comes with fries and a drink
    for line in cart:
        covered |= set((upgrade_of(line) or {}).get("includes", []))
    have |= covered
    has_food = bool(have & set(FOOD))
    spicy_order = any("spicy" in MENU[i]["tags"] for i in in_cart if i in MENU)

    scored = []
    for item, info in MENU.items():
        if item in in_cart or info["category"] in covered:
            continue
        # A vegetarian guest never gets meat suggested.
        if taste == "vegetarian" and "vegetarian" not in info["tags"]:
            continue

        signals: list[tuple[float, str]] = []
        cat = info["category"]
        fits_period = period in info.get("best_for", [])

        if item in usual:
            n = usual_counts.get(item, usual_meta["times"])
            signals.append((W_USUAL, f"your usual {period} order ({n} of your last {usual_meta['out_of']})"))
        elif item in favourites:
            signals.append((W_FAVOURITE, f"you've had it {_times(favourites[item])} before"))

        if not has_food and cat in FOOD and (fits_period or not period):
            reason = "something to eat with it" if in_cart else "a good place to start"
            weight = W_MEAL_STARTER if period in ("morning", "lunch", "evening") else W_STARTER
            signals.append((weight, reason))
        if has_food and cat == "drinks" and "drinks" not in have:
            signals.append((W_MISSING_COURSE, COURSE_REASON["drinks"]))
        if "mains" in have and cat == "sides" and "sides" not in have:
            signals.append((W_MISSING_COURSE, COURSE_REASON["sides"]))
        if {"mains", "sides", "drinks"} <= have and cat == "desserts":
            signals.append((W_MISSING_COURSE, COURSE_REASON["desserts"]))
        for ordered in in_cart:
            reason = PAIRINGS.get(ordered, {}).get(item)
            if reason and cat not in covered:
                signals.append((W_PAIRING, f"{reason} (pairs with the {ordered})"))
        if fits_period:
            signals.append((W_PERIOD, PERIOD_PHRASE[period]))
        weather_signal = _weather_signal(info, weather)
        if weather_signal:
            signals.append(weather_signal)
        # (vegetarian is already a filter above, so it adds no score)
        if taste and taste != "vegetarian" and taste in info["tags"]:
            signals.append((W_TASTE, TASTE_REASON.get(taste, f"you said you like {taste}")))
        if mood in ITEM_MOODS.get(item, []):
            signals.append((W_MOOD, MOODS[mood]["reason"]))
        if item in viewed:
            signals.append((W_VIEWED, "you asked about it earlier"))
        if spicy_order and "cooling" in info["tags"]:
            signals.append((W_COOLING, "cools things down after something spicy"))

        positive = [s for s in signals if s[0] > 0]
        if not positive:
            continue
        # Something that does not suit the time of day needs a strong reason.
        wanted = item in usual or mood in ITEM_MOODS.get(item, []) or (
            cat == "desserts" and {"mains", "sides", "drinks"} <= have
        )
        if period and not fits_period and not wanted:
            signals.append((P_WRONG_TIME_DRINK if cat == "drinks" else P_WRONG_TIME_FOOD, ""))
        if cat == "drinks" and "drinks" in have and item not in usual:
            signals.append((P_SECOND_DRINK, ""))
        if cat == "mains" and has_food and item not in usual:
            signals.append((P_SECOND_MAIN, ""))
        score = sum(w for w, _ in signals)
        if score <= 0:
            continue
        # Generic reasons ("something to drink with it") only show when there
        # is nothing more specific, such as the weather or a usual order.
        telling = [s for s in positive if s[1] not in GENERIC_REASONS] or positive
        best_reason = max(telling, key=lambda s: s[0])[1]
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
            {"item": item, "price": MENU[item]["price"], "reason": reason, "score": round(score, 2)}
        )
        if len(picks) == limit:
            break
    return picks
