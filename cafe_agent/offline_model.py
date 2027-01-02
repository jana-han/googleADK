"""A rule-based stand-in for Gemini, so the demo runs without an API key.

It plugs into ADK exactly where Gemini does (a BaseLlm), so everything else is
real: the runner, agent transfer, tool calls, state and {placeholders}. It only
understands simple requests, such as:

    "Hi, I'm Priya and I like spicy food"     "I'm feeling really hungry"
    "Show me the drinks"                        "Tell me about the halloumi wrap"
    "Add two fries and a cola"                  "Yes, make it a meal" / "No thanks"
    "What goes with it?"                        "Remove the cola"
    "Checkout"                                  "Confirm"
    "Where's my order?"

How it decides: it reads the guest's latest message and splits it into
actions, each owned by one agent. Within a turn, actions run in order. An agent
calls the tool for the next action if it owns it, otherwise it hands off to
the agent that does. Once every action is done, the last agent replies using
the tool results, the way an LLM would.
"""

import re
from dataclasses import dataclass, field
from typing import AsyncGenerator

from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

from .menu import (
    MOODS,
    UPGRADES,
    find_items,
    find_lines,
    find_upgrade,
    line_name,
    MENU,
    money,
    normalize_mood,
    normalize_taste,
)

QUOTE_START = "<<<BEGIN_QUOTED_AGENT_CONTENT>>>"
QUOTE_END = "<<<END_QUOTED_AGENT_CONTENT>>>"

HOST, MENU_AGENT, RECOMMENDER, CHECKOUT = (
    "cafe_host",
    "menu_agent",
    "recommender_agent",
    "checkout_agent",
)
TOOL_OWNER = {
    "save_profile": HOST,
    "set_mood": HOST,
    "get_guest_context": HOST,
    "get_past_orders": HOST,
    "order_usual": MENU_AGENT,
    "reorder_last": MENU_AGENT,
    "show_menu": MENU_AGENT,
    "describe_item": MENU_AGENT,
    "add_item": MENU_AGENT,
    "upgrade_item": MENU_AGENT,
    "remove_item": MENU_AGENT,
    "recommend": RECOMMENDER,
    "review_order": CHECKOUT,
    "place_order": CHECKOUT,
    "order_status": CHECKOUT,
}

NUMBERS = {
    "a": 1, "an": 1, "one": 1, "another": 1, "two": 2, "three": 3,
    "four": 4, "five": 5, "six": 6, "a couple of": 2, "couple of": 2,
}

NOT_NAMES = {
    "a", "an", "the", "not", "done", "finished", "ready", "hungry", "good",
    "fine", "okay", "ok", "looking", "after", "here", "back", "vegetarian",
    "vegan", "veggie", "spicy", "just", "so", "very", "really", "starving",
    "thinking", "interested", "new", "sure", "also", "into", "allergic",
    "happy", "great", "all", "in", "on", "after", "going", "trying",
    "feeling", "craving", "tired", "sleepy", "peckish", "famished", "exhausted",
    "in", "after", "up", "fine", "well",
}

MOOD_QUESTION = (
    "How are you feeling today: something light, really hungry, comfort food, "
    "a treat, something spicy, healthy, or a pick-me-up?"
)
MOOD_LINE = {
    "light": "Something light, got it.",
    "hungry": "Hungry? Let's fix that.",
    "comfort": "Comfort food it is.",
    "treat": "You deserve a treat.",
    "spicy": "Something with a kick, coming up.",
    "healthy": "Fresh and healthy, got it.",
    "energy": "A pick-me-up, coming right up.",
}
KITCHEN_LINE = {
    "received": "The kitchen has your order {id} and will start on it in a moment.",
    "preparing": "Your order {id} is being prepared right now. It should be ready in about {mins} minutes.",
    "ready": "Good news: your order {id} is ready!",
    "served": "Your order {id} has been served. Enjoy!",
}

RE = {
    "split": re.compile(r"[.;!?\n]+|\bthen\b|,\s*and\b|,(?=\s*(?:add|remove|tell|show|what|and|check|confirm|i'?ll|i'?d|can i|could i|give me|get me))", re.I),
    "verb_and": re.compile(
        r"\band\s+(?=(?:add|remove|take|tell|show|what|recommend|suggest|check|confirm|"
        r"i'?ll|i'?d|give|get|describe|drop|place)\b)",
        re.I,
    ),
    "name": re.compile(
        r"\b(?:i'?m|i am|my name is|my name's|call me|this is|name'?s)\s+([a-z][a-z'-]{1,20})",
        re.I,
    ),
    "menu": re.compile(
        r"\bmenu\b|what (?:do|have) you (?:have|got)|what'?s (?:on|good|there)|\boptions\b|"
        r"what can i (?:get|order|have)|\b(?:show|list|see)\b.*\b(?:mains?|sides?|drinks?|desserts?|food|items?)\b|"
        r"\b(?:any|which|what|have|got)\b.*\b(?:mains?|sides?|drinks?|desserts?|sweets?)\b",
        re.I,
    ),
    "recommend": re.compile(
        r"something (?:warm|warming|hot|cold|cool|refreshing|light|sweet)|"
        r"go(?:es)? (?:well )?with|\brecommend|\bsuggest|\bpair|what else|anything else|"
        r"what should i (?:get|have|add|order)|surprise me|your (?:pick|favourite|favorite)",
        re.I,
    ),
    "usual": re.compile(
        r"\b(?:the|my) usual\b|\busual (?:order|please)\b|same as (?:always|usual)", re.I
    ),
    "reorder": re.compile(
        r"same as last time|same again|\b(?:repeat|reorder)\b|order (?:it |that )?again|"
        r"last order again|what i had last time",
        re.I,
    ),
    "history": re.compile(
        r"what did i (?:order|have|get)|past orders|order history|\bmy (?:last |previous |past )?orders\b|"
        r"previous orders|what have i (?:ordered|had)",
        re.I,
    ),
    "about_me": re.compile(
        r"what(?:'s| is) my usual|what do i usually|\bweather\b|how(?:'s| is) it outside|"
        r"is it (?:hot|cold|raining|sunny)",
        re.I,
    ),
    "checkout": re.compile(
        r"check ?out|that'?s (?:all|it|everything)|i'?m (?:done|finished|ready to (?:order|pay))|"
        r"\bsummar|\bplace (?:the |my )?order|\bbill\b|\bpay\b|\bfinish|complete (?:the |my )?order|"
        r"review (?:the |my )?order|nothing else",
        re.I,
    ),
    "feeling": re.compile(
        r"\bfeel(?:ing)?\b|\bin the mood\b|\bmood\b|\bi'?m (?:so |really |very |quite )?"
        r"(?:hungry|starving|tired|peckish|famished|exhausted|sleepy)|\bfancy\b|\bcraving\b",
        re.I,
    ),
    "status": re.compile(
        r"where(?:'s| is) my (?:order|food)|how long|is (?:it|my order|my food) ready|order status|"
        r"status of my order|still waiting|ready yet",
        re.I,
    ),
    "upgrade_verb": re.compile(r"\b(?:make|upgrade|upsize|go large|turn|change)\b", re.I),
    "decline": re.compile(
        r"^\s*(?:no|nope|nah|no thanks?|no thank you|not today|i'?m (?:good|fine|ok)|that'?s fine|just (?:the|that))\b",
        re.I,
    ),
    "confirm": re.compile(
        r"^\s*(?:yes|yep|yeah|yup|sure|confirm(?:ed)?|go ahead|place it|please do|do it|"
        r"sounds good|perfect|correct|looks good|ok(?:ay)?)\b|\bconfirm\b|\bplace (?:it|the order|my order)\b",
        re.I,
    ),
    "remove": re.compile(
        r"\b(?:remove|take off|take out|drop|delete|cancel|no more|get rid of|minus|without)\b", re.I
    ),
    "view": re.compile(
        r"tell me (?:more )?about|what'?s in|what is|what are|describe|how (?:spicy|big|much)|"
        r"more about|\bis (?:the |it )?.*\b(?:spicy|vegetarian|veggie)\b|info on|details",
        re.I,
    ),
    "add": re.compile(
        r"\b(?:add|i'?ll (?:have|take|get)|i'?d like|i want|get me|give me|can i (?:get|have)|"
        r"could i (?:get|have)|order|grab|plus|another|one more|i'?ll go with|make it)\b",
        re.I,
    ),
    "preference": re.compile(
        r"\bi (?:like|love|prefer|enjoy|eat|only eat|am)\b|\bi'?m (?:a |into )?(?:vegetarian|vegan|veggie)|"
        r"\binto\b|fan of|preference|\bno meat\b|meat-free|\bvegan\b|\bvegetarian\b|"
        r"\b(?:spicy|hot) food\b|\bi'?m (?:a )?(?:spice|chilli|chili) (?:lover|fan)",
        re.I,
    ),
    "it": re.compile(r"\b(?:it|that|this one|that one)\b", re.I),
    "them": re.compile(r"\b(?:them|those|both|all of them|all three|all two)\b", re.I),
    "qty": re.compile(
        r"(\d+|a couple of|couple of|another|one|two|three|four|five|six|an|a)\s+(?:[\w-]+\s+){0,2}$",
        re.I,
    ),
    "called": re.compile(r"\[(\w+)\] called tool `(\w+)`"),
    "said": re.compile(r"\[(\w+)\] said:"),
    "category": re.compile(r"\b(mains?|sides?|drinks?|desserts?|sweets?|food)\b", re.I),
}

CATEGORY_WORDS = {
    "main": "mains", "mains": "mains", "food": "mains", "side": "sides",
    "sides": "sides", "drink": "drinks", "drinks": "drinks",
    "dessert": "desserts", "desserts": "desserts", "sweet": "desserts",
    "sweets": "desserts",
}


PERIOD_WORDS = {
    "morning": "in the morning",
    "lunch": "at lunch",
    "afternoon": "in the afternoon",
    "evening": "in the evening",
}


@dataclass
class Action:
    tool: str
    args: dict = field(default_factory=dict)

    @property
    def owner(self) -> str:
        return TOOL_OWNER[self.tool]


@dataclass
class Turn:
    """What the model can see of the current turn."""

    message: str = ""
    history_text: list[str] = field(default_factory=list)  # before the message
    last_agent_text: str = ""  # what an agent last said before the message
    prev_guest_message: str = ""  # the guest's message before this one
    first_message: bool = False  # the first thing the guest said this session
    own_calls: list[tuple[str, dict]] = field(default_factory=list)
    own_results: list[tuple[str, dict]] = field(default_factory=list)
    calls_this_turn: int = 0  # tool calls by any agent, not counting transfers


# ---------------------------------------------------------------------------
# Reading the request
# ---------------------------------------------------------------------------


def _quoted(text: str) -> str:
    if QUOTE_START in text:
        return text.split(QUOTE_START, 1)[1].split(QUOTE_END, 1)[0].strip()
    return text


def _is_guest_message(content: types.Content) -> bool:
    if content.role != "user" or not content.parts:
        return False
    texts = [p.text for p in content.parts if p.text]
    if not texts:
        return False
    text = texts[0]
    return QUOTE_START not in text and not text.startswith("For context:")


def read_turn(contents: list[types.Content]) -> Turn:
    turn = Turn()
    last = max((i for i, c in enumerate(contents) if _is_guest_message(c)), default=-1)
    if last < 0:
        return turn
    turn.message = " ".join(p.text for p in contents[last].parts if p.text)
    turn.first_message = not any(_is_guest_message(c) for c in contents[:last])

    for content in contents[:last]:
        if _is_guest_message(content):
            turn.prev_guest_message = " ".join(p.text for p in content.parts if p.text)
        for part in content.parts or []:
            if part.function_call and part.function_call.args:
                turn.history_text.append(str(part.function_call.args.get("item", "")))
            if part.text:
                turn.history_text.append(_quoted(part.text))
                if content.role == "model":
                    turn.last_agent_text = part.text
                elif RE["said"].search(part.text):
                    turn.last_agent_text = _quoted(part.text)

    for content in contents[last + 1 :]:
        for part in content.parts or []:
            if part.function_call and part.function_call.name != "transfer_to_agent":
                turn.own_calls.append((part.function_call.name, dict(part.function_call.args or {})))
                turn.calls_this_turn += 1
            if part.function_response and part.function_response.name != "transfer_to_agent":
                turn.own_results.append(
                    (part.function_response.name, dict(part.function_response.response or {}))
                )
            if part.text:
                m = RE["called"].search(part.text)
                if m and m.group(2) != "transfer_to_agent":
                    turn.calls_this_turn += 1
    return turn


# ---------------------------------------------------------------------------
# Understanding the message
# ---------------------------------------------------------------------------


def _clauses(message: str) -> list[str]:
    clauses = []
    for chunk in RE["split"].split(message):
        clauses.extend(RE["verb_and"].split(chunk))
    return [c.strip(" ,") for c in clauses if c and c.strip(" ,")]


def _quantity(clause: str, pos: int, default: int) -> int:
    m = RE["qty"].search(clause[:pos])
    if not m:
        return default
    word = m.group(1).lower()
    return int(word) if word.isdigit() else NUMBERS.get(word, default)


def _last_item(texts: list[str]) -> str | None:
    for text in reversed(texts):
        found = find_items(text)
        if found:
            return found[-1][1]
    return None


FILLER = re.compile(
    r"\b(?:the|a|an|some|please|me|my|to|order|one|for|i|you|can|could|would|like|have|"
    r"is|it'?s|about|more|tell|what'?s|whats|in|of|oh|and|also|just|too)\b",
    re.I,
)


def _leftover(clause: str) -> str:
    """The words left after removing verbs and filler: what the guest named."""
    text = clause
    for key in ("add", "remove", "view"):
        text = RE[key].sub(" ", text)
    text = FILLER.sub(" ", text)
    return re.sub(r"[^\w' -]+", " ", text).strip(" -'").strip()


def _pick_option(message: str, options: list[str]) -> str | None:
    """Which of options the guest picked, by a word only that option has."""
    words = set(re.findall(r"[a-zé-]+", message.lower())) - {"the", "one", "a", "please"}
    if re.search(r"\b(?:first|1st)\b", message, re.I) and options:
        return options[0]
    if re.search(r"\b(?:second|2nd|last|other)\b", message, re.I) and len(options) > 1:
        return options[1] if "second" in message.lower() or "2nd" in message else options[-1]
    hits = []
    for item in options:
        names = set(re.findall(r"[a-zé-]+", " ".join([item, *MENU[item]["aliases"]]).lower()))
        shared = {w for w in names if any(w == x or w == x + "s" for x in words)}
        if shared and not all(any(w in other.lower() for w in shared) for other in options if other != item):
            hits.append(item)
    return hits[0] if len(hits) == 1 else None


def _listed_items(text: str) -> list[str]:
    """Items an agent just listed: the first item on each bullet line, so an
    item named inside a reason ("pairs with the Veggie Wrap") is not picked."""
    picked = []
    for line in text.splitlines():
        if re.match(r"\s*(?:[-*\u2022]|\d+[.)])\s", line):
            found = find_items(line)
            if found and found[0][1] not in picked:
                picked.append(found[0][1])
    return picked or [i for _, i in find_items(text)]


def offered_upgrade(text: str) -> tuple[str, list[str]] | None:
    """The item and upgrades a waiter just offered: "Would you like to make it
    a large for $0.60 more?" -> ("Flat White", ["Large", "Extra shot"])."""
    m = re.search(r"would you like to (.+?) for \$[\d.]+ more", text, re.I)
    if not m:
        return None
    before = find_items(text[: m.start()]) or find_items(text)
    if not before:
        return None
    item = before[-1][1]
    lowered = text.lower()
    named = sorted(
        (lowered.find(u["pitch"].lower()), u["name"])
        for u in UPGRADES.get(item, [])
        if u["pitch"].lower() in lowered
    )
    return (item, [n for _, n in named]) if named else None


def _without_items(clause: str) -> str:
    text = clause
    for item in MENU:
        for term in [item, *MENU[item]["aliases"]]:
            text = re.sub(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", " ", text, flags=re.I)
    return text


def _own_words(clause: str, pos: int, starts: list[int]) -> str:
    """The words that can describe the item at pos: those since the previous item,
    plus the rest of the clause when it is the last item ("a cola, large")."""
    before = [s for s in starts if s < pos]
    last = not any(s > pos for s in starts)
    segment = clause[before[-1] if before else 0 : len(clause) if last else pos]
    return _without_items(segment)


def _upgrade_action(clause: str, items: list, offer, mentioned: list) -> Action | None:
    """'make it a meal', 'large please' (after an offer), 'make the flat white large'."""
    rest = _without_items(clause)
    named = [i for _, i in items]
    adding = bool(RE["add"].search(rest)) and not RE["upgrade_verb"].search(rest)
    if offer and (not named or offer[0] in named) and not adding:
        candidates = [offer[0]]
    elif RE["upgrade_verb"].search(rest):
        candidates = named or [_last_item(mentioned)]
    else:
        return None
    for item in candidates:
        upgrade = find_upgrade(item, rest) if item else None
        if upgrade:
            return Action("upgrade_item", {"item": item, "upgrade": upgrade["name"]})
    return None


def parse_actions(turn: Turn) -> list[Action]:
    message = turn.message
    actions: list[Action] = []
    mentioned = list(turn.history_text)

    name_match = RE["name"].search(message)
    name = name_match.group(1) if name_match else ""
    if name.lower() in NOT_NAMES or normalize_mood(name):
        name = ""
    # Only read a taste from a preference ("I like spicy food", "I'm vegetarian"),
    # never from an item name ("add a veggie wrap") or a question about one.
    taste_text = message
    for _, item in find_items(message):
        for term in [item, *MENU[item]["aliases"]]:
            taste_text = re.sub(re.escape(term), " ", taste_text, flags=re.I)
    taste = normalize_taste(taste_text) if (name or RE["preference"].search(taste_text)) else ""
    if name or taste:
        actions.append(Action("save_profile", {"name": name.title(), "taste": taste}))

    last_text = turn.last_agent_text.lower()
    confirm_pending = "confirm" in last_text
    usual_offered = "would you like your usual" in last_text
    mood_asked = "how are you feeling" in last_text
    ready_asked = "ready to order" in last_text
    offer = offered_upgrade(turn.last_agent_text)
    mood_recommend = []  # recommend actions that only follow a mood

    # The host looks up the time, weather and the guest's habits first thing.
    if turn.first_message:
        actions.insert(0, Action("get_guest_context"))

    # An answer to "Did you mean the X or the Y?", such as "the classic one".
    options = [i for _, i in find_items(turn.last_agent_text)]
    named = [i for _, i in find_items(message)]
    if "did you mean" in turn.last_agent_text.lower() and set(named) <= set(options):
        choice = named[0] if len(named) == 1 else _pick_option(message, options)
        if choice:
            before = turn.prev_guest_message
            if RE["remove"].search(before):
                return actions + [Action("remove_item", {"item": choice, "quantity": 0})]
            if RE["add"].search(before):
                return actions + [Action("add_item", {"item": choice, "quantity": 1})]
            return actions + [Action("describe_item", {"item": choice})]

    for clause in _clauses(message):
        items = find_items(clause)
        if RE["status"].search(clause):
            actions.append(Action("order_status"))
            continue
        upgrade = _upgrade_action(clause, items, offer, mentioned)
        if upgrade:
            actions.append(upgrade)
            continue
        if offer and RE["confirm"].search(clause) and not items:
            actions.append(Action("upgrade_item", {"item": offer[0], "upgrade": offer[1][0]}))
            continue
        if offer and RE["decline"].search(clause) and not items:
            if RE["checkout"].search(clause):  # "no thanks, that's all"
                actions.append(Action("review_order"))
            continue
        mood = "" if items or RE["menu"].search(clause) else normalize_mood(clause)
        if mood and not (RE["preference"].search(clause) and not RE["feeling"].search(clause)) and (
            mood_asked or RE["feeling"].search(clause) or len(clause.split()) <= 4
        ):
            actions.append(Action("set_mood", {"mood": mood}))
            mood_recommend.append(len(actions))
            actions.append(Action("recommend", {"item": ""}))
            continue
        if RE["confirm"].search(clause) and ready_asked and not items:
            actions.append(Action("review_order"))
            continue
        if RE["confirm"].search(clause) and confirm_pending and not items:
            actions.append(Action("place_order"))
            continue
        if RE["confirm"].search(clause) and usual_offered and not items:
            actions.append(Action("order_usual"))
            continue
        if RE["history"].search(clause):
            actions.append(Action("get_past_orders", {"limit": 5}))
            continue
        if RE["about_me"].search(clause):
            if not any(a.tool == "get_guest_context" for a in actions):
                actions.append(Action("get_guest_context"))
            continue
        if RE["usual"].search(clause):
            actions.append(Action("order_usual"))
            continue
        if RE["reorder"].search(clause):
            actions.append(Action("reorder_last"))
            continue
        offered = "shall i add it" in turn.last_agent_text.lower()
        if RE["confirm"].search(clause) and offered and not items:
            # "Shall I add it to your order?" -> "yes please"
            item = _last_item([turn.last_agent_text])
            if item:
                actions.append(Action("add_item", {"item": item, "quantity": 1}))
            continue
        if RE["checkout"].search(clause):
            actions.append(Action("review_order"))
            continue
        if RE["recommend"].search(clause):
            focus = items[0][1] if items else ""
            actions.append(Action("recommend", {"item": focus}))
            mentioned.extend(i for _, i in items)
            continue
        if RE["menu"].search(clause) and not RE["view"].search(clause):
            cat = RE["category"].search(clause)
            category = CATEGORY_WORDS.get(cat.group(1).lower(), "") if cat else ""
            actions.append(Action("show_menu", {"category": category}))
            continue

        removing = bool(RE["remove"].search(clause))
        viewing = bool(RE["view"].search(clause)) and not removing
        adding = bool(RE["add"].search(clause))
        if not (removing or viewing or adding):
            # "fries and a cola please" -> add; anything else with no item is chat
            adding = bool(items)

        lines = {line.split(" (")[0]: line for line in find_lines(clause)}
        targets = [(pos, item) for pos, item in items]
        if not targets and (removing or viewing or adding):
            if RE["them"].search(clause):
                targets = [(-1, i) for i in _listed_items(turn.last_agent_text)]
            elif RE["it"].search(clause):
                item = _last_item(mentioned)
                targets = [(-1, item)] if item else []

        starts = sorted(pos for pos, _ in targets if pos >= 0)
        for pos, item in targets:
            if removing:
                qty = _quantity(clause, pos, 0) if pos >= 0 else 0
                actions.append(Action("remove_item", {"item": lines.get(item, item), "quantity": qty}))
            elif viewing:
                actions.append(Action("describe_item", {"item": item}))
            else:
                qty = _quantity(clause, pos, 1) if pos >= 0 else 1
                # "a large cola" is added as the upgraded line straight away. Only the
                # words since the previous item count, so in "fries and a large cola"
                # the fries stay regular ("a cola, large" works for the last item).
                upgrade = find_upgrade(item, _own_words(clause, pos, starts)) if pos >= 0 else None
                line = lines.get(item) or (line_name(item, upgrade["name"]) if upgrade else item)
                actions.append(Action("add_item", {"item": line, "quantity": qty}))
            mentioned.append(item)

        if (adding or removing or viewing) and not targets:
            # Something we could not match ("the burger", "a pizza with pineapple"):
            # pass the words to the tool, which answers not_found or did_you_mean.
            # A lone "it" we could not resolve is left alone.
            words = _leftover(clause)
            if words and not RE["it"].fullmatch(words) and not RE["them"].fullmatch(words):
                tool = "remove_item" if removing else "describe_item" if viewing else "add_item"
                args = {"item": words} if viewing else {"item": words, "quantity": 0 if removing else 1}
                actions.append(Action(tool, args))

    # "I'm hungry, I'll have the burger": they already chose, so no suggestions.
    if any(a.tool in ("add_item", "order_usual", "reorder_last") for a in actions):
        actions = [a for i, a in enumerate(actions) if i not in mood_recommend]
    return actions


# ---------------------------------------------------------------------------
# Writing replies from tool results
# ---------------------------------------------------------------------------


def _tags(tags: list[str]) -> str:
    shown = [t for t in tags if t in ("spicy", "vegetarian")]
    return f" ({', '.join(shown)})" if shown else ""


def _not_found(r: dict) -> str:
    options = r.get("did_you_mean") or []
    if len(options) == 1:
        return f"Did you mean the {options[0]}?"
    if options:
        return f"Did you mean the {', the '.join(options[:-1])} or the {options[-1]}?"
    return f"Sorry, we don't have \"{r.get('item')}\". Ask for the menu to see what we do have."


def _items_phrase(items: dict) -> str:
    parts = [f"{q} × {i}" for i, q in items.items()]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _guest_context_reply(r: dict, results: list, final: bool) -> list[str]:
    lines = []
    name = r.get("name") or ""
    gave_name = any(n == "save_profile" and x.get("new_name") for n, x in results)
    if gave_name and not name:
        name = next(x["name"] for n, x in results if n == "save_profile" and x.get("new_name"))
        lines.append(f"{r['greeting']}, {name}! Welcome to Corner Café.")
    elif name and r.get("returning"):
        lines.append(f"{r['greeting']}, {name}! Welcome back to Corner Café.")
    elif name:
        lines.append(f"{r['greeting']}, {name}!")
    else:
        lines.append(f"{r['greeting']}, and welcome to Corner Café!")
    if r.get("table"):
        lines.append(f"You're at table {r['table']}.")
    weather, feel = r.get("weather"), r.get("weather_feel")
    if weather:
        mood = {
            "cold": ", a good day for something warm.",
            "hot": ", perfect for something cold.",
        }.get(feel, ".")
        if r.get("weather_wet") and feel != "hot":
            mood = ", a good day for something warm."
        lines.append(f"It's {weather} out{mood}")
    usual = r.get("usual_now")
    if usual:
        lines.append(
            f"Your usual {usual['period']} order is {_items_phrase(usual['items'])} "
            f"({money(usual['total'])}): just say \"my usual\" if you fancy it."
        )
    elif r.get("last_order"):
        last = r["last_order"]
        lines.append(f"Last time ({last['weekday']} {last['period']}) you had {_items_phrase(last['items'])}.")
    has_mood = any(n == "set_mood" for n, _ in results)
    ordering = any(n in ("add_item", "order_usual", "reorder_last", "recommend") for n, _ in results)
    if not name and not gave_name:
        lines.append("May I have your name?" + ("" if has_mood or ordering else " And " + MOOD_QUESTION[0].lower() + MOOD_QUESTION[1:]))
    elif not has_mood and not ordering:
        lines.append(MOOD_QUESTION)
    return lines


def _reply_for(results: list[tuple[str, dict]], final: bool, system: str) -> str:
    lines: list[str] = []
    cart_changed = False
    total = None
    for name, r in results:
        status = r.get("status")
        if name == "get_guest_context":
            lines.extend(_guest_context_reply(r, results, final))
        elif name == "get_past_orders":
            if status == "ok":
                lines.append("Your recent orders:")
                lines.extend(
                    f"- {o['day']}, {o['period']}: {_items_phrase(o['items'])} · {money(o['total'])}"
                    for o in r["orders"]
                )
            else:
                lines.append("I don't have any past orders for you yet.")
        elif name == "order_usual":
            if status == "added":
                cart_changed, total = True, r["cart_total"]
                lines.append(f"Added your usual {r['period']} order: {_items_phrase(r['items'])}.")
            elif status == "no_usual":
                lines.append(f"You don't have a usual {r['period']} order yet.")
                other = r.get("usual_at_other_times") or {}
                if other:
                    lines.append(
                        "You usually have "
                        + "; ".join(f"{_items_phrase(i)} {PERIOD_WORDS[p]}" for p, i in other.items())
                        + "."
                    )
            else:
                lines.append("Your order has already been placed, so I can't change it.")
        elif name == "reorder_last":
            if status == "added":
                cart_changed, total = True, r["cart_total"]
                lines.append(f"Added the same as last time ({r['from']}): {_items_phrase(r['items'])}.")
            elif status == "none":
                lines.append("I don't have a past order for you yet.")
            else:
                lines.append("Your order has already been placed, so I can't change it.")
        elif name == "set_mood":
            lines.append(MOOD_LINE.get(r.get("mood"), "Got it."))
        elif name == "upgrade_item":
            if status == "upgraded":
                cart_changed, total = True, r["cart_total"]
                lines.append(f"Done! That's {r['quantity']} × {r['item']} (+{money(r['extra'])}).")
            elif status == "already_upgraded":
                lines.append(f"Your {r['item']} already has that.")
            elif status == "no_such_upgrade":
                options = ", ".join(f"{u['name'].lower()} (+{money(u['price'])})" for u in r.get("upgrades", []))
                lines.append(f"For the {r['item']} I can do: {options}." if options else f"There are no upgrades for the {r['item']}.")
            elif status == "order_closed":
                lines.append("Your order has already been placed, so I can't change it.")
            else:
                lines.append(f"There's no {r.get('item')} in your order yet.")
        elif name == "order_status":
            if status == "ok":
                lines.append(
                    KITCHEN_LINE[r["kitchen_status"]].format(
                        id=r["order_id"], mins=max(1, r["ready_in_minutes"] - r["minutes_waited"])
                    )
                )
                if r["kitchen_status"] == "ready" and r.get("table"):
                    lines.append(f"It's on its way to table {r['table']}.")
            else:
                lines.append("You haven't placed an order yet. Tell me what you'd like!")
        elif name == "save_profile":
            who = r.get("name")
            greeted = any(n == "get_guest_context" for n, _ in results)
            if r.get("new_name") and not greeted:
                lines.append(f"Nice to meet you, {who}!")
            elif not greeted:
                lines.append("Got it.")
            if r.get("taste") == "spicy":
                lines.append("I've noted that you like spicy food.")
            elif r.get("taste") == "vegetarian":
                lines.append("I'll keep everything vegetarian for you.")
            elif r.get("taste"):
                lines.append(f"I've noted your preference: {r['taste']}.")
        elif name == "show_menu":
            for cat, items in r.get("menu", {}).items():
                lines.append(f"**{cat.title()}**")
                lines.extend(f"- {i['item']} · {money(i['price'])}{_tags(i['tags'])}" for i in items)
        elif name == "describe_item":
            if status == "success":
                lines.append(
                    f"**{r['item']}** ({money(r['price'])}){_tags(r['tags'])}: {r['description']}"
                )
            else:
                lines.append(_not_found(r))
        elif name == "add_item":
            if status == "added":
                cart_changed, total = True, r["cart_total"]
                lines.append(f"{'Great choice! ' if r.get('upgrades') else ''}Added {r['added']} × {r['item']}.")
            elif status == "order_closed":
                lines.append("Your order has already been placed, so I can't change it.")
            else:
                lines.append(_not_found(r))
        elif name == "remove_item":
            if status == "removed":
                cart_changed, total = True, r["cart_total"]
                left = r["quantity"]
                lines.append(
                    f"Removed the {r['item']}." if not left else f"You now have {left} × {r['item']}."
                )
            elif status == "order_closed":
                lines.append("Your order has already been placed, so I can't change it.")
            else:
                lines.append(f"There's no {r.get('item')} in your order.")
        elif name == "recommend":
            picks = r.get("suggestions", [])
            if picks:
                mood_known = re.search(r"Mood today: \w", system)
                lines.append("Here's what I'd pick for you:" if mood_known else "Here's what I'd suggest:")
                lines.extend(f"- **{p['item']}** · {money(p['price'])}: {p['reason']}" for p in picks)
                if final:
                    lines.append("Just tell me what you'd like, or ask to see the full menu.")
            else:
                lines.append("Your order already looks complete to me!")
        elif name == "review_order":
            if status == "ready":
                who = f", {r['name']}" if r.get("name") else ""
                lines.append(f"Here's your order{who}:")
                lines.extend(
                    f"- {l['quantity']} × {l['item']} · {money(l['line_total'])}" for l in r["lines"]
                )
                lines.append(f"**Total: {money(r['total'])}**")
                lines.append("Shall I send it to the kitchen? Say **confirm** to go ahead, or tell me what to change.")
            elif status == "empty":
                lines.append("Your order is empty so far. Ask for the menu, or tell me what you'd like.")
            else:
                lines.append(f"Your order {r.get('order_id', '')} has already been placed.")
        elif name == "place_order":
            if status == "placed":
                lines.append(
                    f"Thank you! Order **{r['order_id']}** ({money(r['total'])}) has gone to the kitchen "
                    f"and will be ready in about {r['ready_in_minutes']} minutes."
                )
                lines.append(
                    f"We'll bring it to table {r['table']}." if r.get("table") else "You can follow it right here."
                )
            elif status == "needs_review":
                lines.append("Let me read your order back first. Say \"checkout\".")
            elif status == "empty":
                lines.append("There's nothing in your order yet.")
            else:
                lines.append(f"Your order {r.get('order_id', '')} has already been placed.")

    upsell = None
    for name, r in results:
        if name == "add_item" and r.get("status") == "added" and r.get("upgrades"):
            upsell = r
    if cart_changed and total is not None:
        lines.append(f"Your total is {money(total)}.")
        if final and upsell:
            first, *others = upsell["upgrades"]
            lines.append(f"Would you like to {first['pitch']} for {money(first['price'])} more?")
            if others:
                lines.append(f"Or I can {others[0]['pitch']} for {money(others[0]['price'])}.")
        elif final:
            lines.append("Anything else, or are you ready to order?")
    if final and results and results[-1][0] == "describe_item" and results[-1][1].get("status") == "success":
        lines.append("Shall I add it to your order?")
    if final and results and results[-1][0] == "save_profile":
        lines.append(
            "Would you like to see the menu, or shall I suggest something?"
            if re.search(r"Mood today: \w", system)
            else MOOD_QUESTION
        )
    if final and cart_changed is False and results and results[-1][0] == "get_past_orders":
        lines.append("Say \"same as last time\" to order your last one again.")
    return "\n".join(lines)


def _fallback(agent_name: str, system: str) -> str:
    if agent_name == HOST:
        m = re.search(r"Guest name so far: (\S.*)", system)
        if m and m.group(1).strip():
            return (
                f"Hi again, {m.group(1).strip()}! I can show you the menu, add items, "
                "suggest something to go with your order, or check you out."
            )
        return (
            "Welcome to Corner Café! I'm the host. What's your name, and do you have "
            "a taste preference, like spicy or vegetarian?"
        )
    return (
        "Sorry, I didn't catch that. I'm the offline demo model, so I understand simple "
        "requests like \"show me the menu\", \"add two fries\", \"what goes with it?\" "
        "or \"checkout\"."
    )


# ---------------------------------------------------------------------------
# The model
# ---------------------------------------------------------------------------


def decide(agent_name: str, request: LlmRequest) -> list[types.Part]:
    turn = read_turn(request.contents or [])
    system = str(request.config.system_instruction or "") if request.config else ""
    actions = parse_actions(turn)
    idx = turn.calls_this_turn

    if idx < len(actions):
        nxt = actions[idx]
        if nxt.owner == agent_name:
            return [types.Part.from_function_call(name=nxt.tool, args=nxt.args)]
        parts = []
        text = _reply_for(turn.own_results, final=False, system=system)
        if text:
            parts.append(types.Part(text=text))
        parts.append(
            types.Part.from_function_call(name="transfer_to_agent", args={"agent_name": nxt.owner})
        )
        return parts

    if turn.own_results:
        return [types.Part(text=_reply_for(turn.own_results, final=True, system=system))]
    if RE["decline"].search(turn.message) and offered_upgrade(turn.last_agent_text):
        return [types.Part(text="No problem! Anything else, or are you ready to order?")]
    return [types.Part(text=_fallback(agent_name, system))]


class OfflineCafeModel(BaseLlm):
    """Rule-based model for one agent. See the module docstring."""

    model: str = "offline-demo"
    agent_name: str

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        parts = decide(self.agent_name, llm_request)
        yield LlmResponse(content=types.Content(role="model", parts=parts))
