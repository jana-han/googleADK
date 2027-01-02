"""Session state keys, in one place.

Tools write these keys and agent instructions read them through
{placeholders}. Keep the two in step: the placeholder names in agent.py must
match the values here.
"""

NAME = "name"  # str
TASTE = "taste"  # str, lower case, optional
VIEWED = "viewed"  # list[str], canonical item names in the order first viewed
CART = "cart"  # dict[str, int], canonical item name -> quantity
TOTAL = "total"  # str, for example "19.00". Always computed by code, never by the model.
SUGGESTED = "suggested"  # list[str], suggestions not yet in the cart
