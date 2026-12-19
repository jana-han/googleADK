# Corner Café: multi-agent ordering with Google ADK

Four [Google ADK](https://google.github.io/adk-docs/) agents share one session to take a café order.
They know **the time of day, the weather and each guest's order history**: a regular is greeted
with *"Good morning, Priya! It's 9°C and rainy out. Your usual morning order is a Flat White and a
Butter Croissant. Would you like your usual?"*, and suggestions change with the time and weather.
The web page shows the conversation, the order as it builds up, and a live trace of every agent
handoff, tool call and state change.

![Corner Café demo: chat, live order and agent trace](docs/screenshot.png)

```
cafe_host (root)          get_guest_context · save_profile · get_past_orders
├── menu_agent            show_menu · describe_item · add_item · remove_item
│                         order_usual · reorder_last
├── recommender_agent     recommend    (explainable: time, weather, habits, pairings)
└── checkout_agent        review_order · place_order   (confirm, then save to history)
```

## Time, weather and order history

| Signal | Where it comes from | What it changes |
|---|---|---|
| **Time of day**: breakfast, lunch, afternoon, evening | the guest's clock (or a demo time) | greeting; breakfast items in the morning, mains at lunch; which usual order applies |
| **Weather**: hot, mild, cold, wet | live from [Open-Meteo](https://open-meteo.com) for the café's location (or a demo preset) | warming food and hot drinks when it's cold or raining, cold drinks and light food when it's hot |
| **Usual order** for this time of day | past orders: items in at least half of the guest's orders at that time | greeting offers it; "my usual" orders it; it tops the suggestions |
| **Last order** | past orders | "same as last time" re-orders it |

Every placed order is saved with its time of day, weekday and weather, keyed by the ADK user id, so it
carries over to the guest's next visit. Each suggestion says why: *"your usual lunch order (4 of your
last 5)"*, *"it's 31°C and sunny, so something cold"*, *"warm and filling on a 9°C and rainy day"*.

Two demo regulars come with a few weeks of history: **Priya** (flat white and croissant in the
morning, a spicy burger at lunch) and **Sam** (vegetarian: cappuccino and avocado toast, soup on cold
days). Pick a guest, a time and the weather in the bar at the top of the page and say "Hi!".

## What it shows

| ADK feature | Where |
|---|---|
| Agent tree with `transfer_to_agent` handoffs, including between sibling agents | `cafe_agent/agent.py` |
| Tools that read and write shared session state through `ToolContext` | `cafe_agent/tools.py` |
| `{placeholder?}` state injection into instructions | `checkout_agent`, `recommender_agent` |
| `before_agent_callback` that sets state defaults, so no agent sees a missing key | `init_state` |
| A custom `BaseLlm`: a rule-based offline model that runs the demo with no API key | `cafe_agent/offline_model.py` |
| `run_async(state_delta=…)` to refresh the time and weather in state before each turn | `web/app.py` |
| Tools that use `tool_context.user_id` to read and write history outside the session | `cafe_agent/history.py` |
| Streaming `Runner` events to a browser over Server-Sent Events | `web/app.py` |

On the café side: quantities, removing items, case-insensitive and alias matching ("coke" → Cola),
"did you mean" for ambiguous names ("the burger"), suggestions that follow the guest's taste
(vegetarians never get meat), and a checkout that reads the order back and waits for "confirm".

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

uvicorn web.app:app --reload      # open http://localhost:8000
```

With no API key the agents run on the **offline demo model**: a rule-based stand-in for Gemini that
understands simple requests. Everything else is real ADK. To use Gemini:

```bash
cp cafe_agent/.env.example cafe_agent/.env
# set GOOGLE_API_KEY (from https://aistudio.google.com/apikey), or set up Vertex AI
```

The badge at the top right of the page shows which model is running.

Other ways to run it:

```bash
adk web                     # ADK's own dev UI: pick "cafe_agent"
python run_agent.py         # scripted conversation in the terminal
python run_agent.py -i      # chat in the terminal
```

Things to try: *"Hi!"*, *"Yes please"*, *"What should I have?"*, *"My usual"*,
*"Same as last time"*, *"What did I order before?"*, *"Something warm?"*, *"Show me the drinks"*,
*"Tell me about the halloumi wrap, then add it"*, *"Add two peri-peri fries and a cola"*,
*"What goes with it?"*, *"add them"*, *"Remove one cola"*, *"Checkout"*, *"Confirm"*.

Settings (in `cafe_agent/.env` or the environment):

| Variable | Default | |
|---|---|---|
| `CAFE_LATITUDE`, `CAFE_LONGITUDE` | London | where the café is, for live weather |
| `CAFE_WEATHER` | on | `off` to skip the weather call |
| `CAFE_DB_PATH` | a file in the temp folder | the SQLite order history |

![History tab: usual orders by time of day and past orders with their weather](docs/screenshot-history.png)

## Test it

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium     # only for the browser test
python -m pytest tests -q
```

No API key needed. The suite covers:

- `test_tools.py`, `test_recommender.py`: the tools and the recommendation engine on their own
- `test_context.py`, `test_history.py`: time of day, weather (with the API mocked), usual orders and history tools
- `test_agent_flow.py`: a scripted model drives all four agents through the real ADK runner, and checks state and `{placeholder}` injection
- `test_offline_model.py`: how the offline model reads guest messages
- `test_api.py`: the HTTP API and its event stream
- `test_ui.py`: a browser takes a whole order on the live page (skipped if Playwright is not installed)

CI runs all of these on every push (`.github/workflows/ci.yml`).

## Deploy to Cloud Run

```bash
gcloud run deploy corner-cafe --source . --region us-central1 --allow-unauthenticated \
  --set-secrets GOOGLE_API_KEY=gemini-api-key:latest
```

This builds the `Dockerfile`. Store the key in Secret Manager first
(`gcloud secrets create gemini-api-key --data-file=-`). Leave out `--set-secrets` to deploy the
offline demo.

Before you share a public link:

- Order history is a SQLite file, and Cloud Run's disk is wiped on restart. Point `history.py` at
  Firestore or Cloud SQL to keep it.
- Sessions are kept in memory, so they are lost when an instance restarts, and each instance has its own.
  For more than one instance, swap `InMemorySessionService` in `web/app.py` for ADK's
  `DatabaseSessionService` or `VertexAiSessionService`.
- A public page spends your Gemini quota. Messages are capped at 500 characters. Add rate limiting,
  or put the service behind Identity-Aware Proxy, if you expect traffic.

## Project layout

```
cafe_agent/
  agent.py           the four agents and how the model is chosen
  tools.py           tools and state defaults
  menu.py            menu data, pairings, times of day and item matching
  context.py         time of day and live weather
  history.py         past orders, profiles, usual orders, demo guests
  recommender.py     scoring engine behind recommend()
  offline_model.py   rule-based BaseLlm for running without a key
web/
  app.py             FastAPI server: session, chat (SSE), menu, context, history
  static/            the page: index.html, app.js, styles.css
tests/               see "Test it"
run_agent.py         terminal client
Dockerfile           Cloud Run image
```

Keep `cafe_agent/.env` out of Git (it is in `.gitignore`).
