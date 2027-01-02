// Food illustrations shared by the guest app and the kitchen screen.
// Each item names a drawing in /static/food.svg and the colours it takes:
// [symbol, --a, --b]. Add an "image" field to an item in cafe_agent/menu.py
// and the guest app shows the photo instead.
const FOOD_ART = {
  "Butter Croissant": ["croissant"],
  "Avocado Toast": ["toast"],
  "Bacon & Egg Roll": ["roll"],
  "Spicy Chicken Burger": ["burger", "#c9772e"],
  "Classic Beef Burger": ["burger", "#6e3b22"],
  "Jalapeño Halloumi Wrap": ["wrap", "#e0613a"],
  "Veggie Wrap": ["wrap", "#7fb244"],
  "Margherita Flatbread": ["flatbread"],
  "Tomato Basil Soup": ["bowl", "#d8492c"],
  "Fries": ["fries", "#d9412b"],
  "Peri-Peri Fries": ["fries", "#2b2420", "#d9412b"],
  "Side Salad": ["salad"],
  "Cola": ["glass", "#5a2a17", "#d9412b"],
  "Iced Tea": ["glass", "#d88a2e", "#fff"],
  "Mango Lassi": ["glass", "#f4a62a", "#fff"],
  "Flat White": ["cup", "#b88459", "#f5e6d3"],
  "Cappuccino": ["cup", "#a06c45", "#f7ecdf"],
  "Hot Chocolate": ["cup", "#5b3222", "#e9cdb4"],
  "Iced Latte": ["glass", "#c49a74", "#fff"],
  "Fresh Lemonade": ["glass", "#f5d94a", "#fff"],
  "Chocolate Brownie": ["brownie"],
  "Lemon Cheesecake": ["cheesecake"],
};
const CATEGORY_ART = { breakfast: ["croissant"], mains: ["burger"], sides: ["fries"], drinks: ["cup"], desserts: ["cheesecake"] };

// The <svg> for an item (falls back to its category's drawing).
function foodSvg(item, category = "") {
  const [id, a, b] = FOOD_ART[item] || CATEGORY_ART[category] || ["bowl"];
  const style = [a && `--a:${a}`, b && `--b:${b}`].filter(Boolean).join(";");
  return `<svg class="food" viewBox="0 0 64 64" aria-hidden="true"${style ? ` style="${style}"` : ""}><use href="/static/food.svg#${id}"/></svg>`;
}
