"""How the offline model reads guest messages."""

from cafe_agent.offline_model import Turn, parse_actions


def actions(message, last_agent_text="", history=None):
    turn = Turn(message=message, last_agent_text=last_agent_text, history_text=history or [])
    return [(a.tool, a.args) for a in parse_actions(turn)]


def test_profile_with_name_and_taste():
    assert actions("Hi, I'm Priya and I like spicy food") == [
        ("save_profile", {"name": "Priya", "taste": "spicy"})
    ]


def test_item_names_are_not_taste_preferences():
    assert actions("add a veggie wrap") == [("add_item", {"item": "Veggie Wrap", "quantity": 1})]
    assert actions("is the halloumi wrap spicy?") == [
        ("describe_item", {"item": "Jalapeño Halloumi Wrap"})
    ]


def test_quantities_and_several_items():
    assert actions("Add two peri peri fries and a cola") == [
        ("add_item", {"item": "Peri-Peri Fries", "quantity": 2}),
        ("add_item", {"item": "Cola", "quantity": 1}),
    ]


def test_steps_run_in_the_order_given():
    # "burger" matches two items: the tool answers did_you_mean, and the
    # unresolved "it" is not guessed
    assert actions("Tell me about the burger, then add it") == [("describe_item", {"item": "burger"})]
    assert actions("Tell me about the spicy chicken burger, then add it") == [
        ("describe_item", {"item": "Spicy Chicken Burger"}),
        ("add_item", {"item": "Spicy Chicken Burger", "quantity": 1}),
    ]


def test_it_and_them_refer_back():
    assert actions("add it", history=["Tell me about the Mango Lassi"]) == [
        ("add_item", {"item": "Mango Lassi", "quantity": 1})
    ]
    listed = "Here's what I'd suggest:\n- **Fries** · $3.00: pairs with the Veggie Wrap\n- **Cola** · $2.50: fizzy"
    assert [a["item"] for _, a in actions("add them", last_agent_text=listed)] == ["Fries", "Cola"]


def test_menu_recommend_checkout_confirm():
    assert actions("do you have desserts?") == [("show_menu", {"category": "desserts"})]
    assert actions("what goes with the fries?") == [("recommend", {"item": "Fries"})]
    assert actions("that's all") == [("review_order", {})]
    assert actions("yes", last_agent_text="Say confirm to go ahead") == [("place_order", {})]
    assert actions("yes") == []  # nothing to confirm yet
    offer = "**Mango Lassi** ($3.50): Mango and yoghurt.\nShall I add it to your order?"
    assert actions("yes please", last_agent_text=offer) == [
        ("add_item", {"item": "Mango Lassi", "quantity": 1})
    ]


def test_remove_one_or_all():
    assert actions("remove one cola") == [("remove_item", {"item": "Cola", "quantity": 1})]
    assert actions("remove the fries") == [("remove_item", {"item": "Fries", "quantity": 0})]


def test_answering_did_you_mean():
    asked = "Did you mean the Spicy Chicken Burger or the Classic Beef Burger?"
    turn = Turn(message="the classic one", last_agent_text=asked, prev_guest_message="add a burger")
    assert [(a.tool, a.args) for a in parse_actions(turn)] == [
        ("add_item", {"item": "Classic Beef Burger", "quantity": 1})
    ]
    turn = Turn(message="spicy", last_agent_text=asked, prev_guest_message="tell me about the burger")
    assert [(a.tool, a.args) for a in parse_actions(turn)] == [
        ("describe_item", {"item": "Spicy Chicken Burger"})
    ]
