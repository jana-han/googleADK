from cafe_agent.recommender import recommend_items


def names(picks):
    return [p["item"] for p in picks]


def test_empty_order_suggests_mains_led_by_taste():
    picks = recommend_items(cart={}, taste="spicy")
    assert set(names(picks)[:2]) == {"Spicy Chicken Burger", "Jalapeño Halloumi Wrap"}


def test_spicy_main_gets_its_pairings_with_reasons():
    picks = recommend_items(cart={"Spicy Chicken Burger": 1})
    assert set(names(picks)[:2]) == {"Peri-Peri Fries", "Mango Lassi"}
    assert all(p["reason"] for p in picks)


def test_never_suggests_what_is_already_ordered():
    cart = {"Spicy Chicken Burger": 1, "Peri-Peri Fries": 1}
    assert not set(names(recommend_items(cart=cart))) & set(cart)


def test_vegetarian_guest_never_gets_meat():
    for cart in ({}, {"Fries": 1}, {"Veggie Wrap": 1}):
        for p in recommend_items(cart=cart, taste="vegetarian"):
            assert p["item"] not in ("Spicy Chicken Burger", "Classic Beef Burger")


def test_full_meal_suggests_dessert():
    cart = {"Classic Beef Burger": 1, "Fries": 1, "Cola": 1}
    assert names(recommend_items(cart=cart))[0] in ("Chocolate Brownie", "Lemon Cheesecake")


def test_viewed_items_get_a_boost():
    picks = recommend_items(cart={"Veggie Wrap": 1}, viewed=["Mango Lassi"])
    lassi = next(p for p in picks if p["item"] == "Mango Lassi")
    assert lassi["reason"]


def test_focus_item_is_treated_as_ordered():
    picks = recommend_items(cart={}, focus="Fries")
    assert "Fries" not in names(picks)
    assert picks  # a side alone still gets a main suggested


from datetime import datetime  # noqa: E402

from cafe_agent.context import build_context, preset_weather  # noqa: E402


def ctx(hour, weather):
    return build_context(datetime(2026, 12, 19, hour, 30), preset_weather(weather))


def test_breakfast_suggests_breakfast_not_burgers():
    picks = names(recommend_items(cart={}, context=ctx(8, "mild")))
    assert all(p not in ("Spicy Chicken Burger", "Classic Beef Burger", "Fries") for p in picks)
    assert {"Avocado Toast", "Bacon & Egg Roll"} & set(picks)


def test_cold_rainy_weather_brings_warming_food_and_drinks():
    picks = recommend_items(cart={"Veggie Wrap": 1}, context=ctx(16, "rainy"))
    assert picks[0]["item"] in ("Hot Chocolate", "Cappuccino", "Flat White")
    assert "rainy" in picks[0]["reason"]
    assert "Iced Latte" not in names(picks)


def test_hot_weather_brings_cold_drinks_and_no_hot_ones():
    picks = recommend_items(cart={"Butter Croissant": 1}, context=ctx(16, "hot"))
    assert picks[0]["item"] in ("Iced Latte", "Fresh Lemonade", "Iced Tea")
    assert "31°C" in picks[0]["reason"]
    assert not {"Hot Chocolate", "Cappuccino", "Flat White"} & set(names(picks))


def test_usual_order_comes_first_with_a_reason():
    habits = {
        "usual": {"period": "lunch", "items": {"Veggie Wrap": 1}, "times": 3, "out_of": 4, "counts": {"Veggie Wrap": 3}},
        "favourites": [{"item": "Veggie Wrap", "times": 3}],
    }
    picks = recommend_items(cart={}, context=ctx(12, "mild"), habits=habits)
    assert picks[0]["item"] == "Veggie Wrap"
    assert picks[0]["reason"] == "your usual lunch order (3 of your last 4)"


def test_only_one_drink_unless_it_is_the_usual():
    picks = names(recommend_items(cart={"Avocado Toast": 1, "Flat White": 1}, context=ctx(8, "cold")))
    assert "Cappuccino" not in picks[:2]
