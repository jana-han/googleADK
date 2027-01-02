# Google ADK showcase

[![CI](https://github.com/jana-han/googleADK/actions/workflows/ci.yml/badge.svg)](https://github.com/jana-han/googleADK/actions/workflows/ci.yml)

Two multi-agent apps built with [Google's Agent Development Kit](https://adk.dev), side by side:

- **[Corner Café](#corner-café-a-multi-agent-waiter)** (`cafe_agent/`, `web/`, `mcp_server.py`):
  a café waiter with a phone-first web app, a kitchen screen, table QR codes and an MCP server.
  It knows the time, the weather and each guest's usual order, and runs without an API key.
- **[Order assistant](#order-assistant)** (`order_assistant_agent/`, `webapp/`): a small reference agent for
  production practice: business rules in code, guardrails, evals, per-agent cost logging and
  strict lint and type checks.

Each has its own dependencies, tests and CI job. `python -m pytest` runs both test suites
when both sets of dependencies are installed.

## Corner Café: a multi-agent waiter

Four [Google ADK](https://google.github.io/adk-docs/) agents share one session and act as a café
waiter. A guest scans the QR code on their table (or opens a link), and the waiter greets them, asks
how they're feeling today, recommends food from their mood, past orders, the time of day and the
weather, offers an upgrade with its price, confirms the order and sends it to the kitchen, where the
guest can watch it being prepared.

![The guest journey on a phone: welcome, mood-based picks, the upgrade offer and the kitchen tracker](docs/journey-phone.jpg)

### The guest journey

1. **Scan and start.** Each table has a QR code (`/tables` prints them) that opens `/?table=4`.
   The table number stays with the session and goes on the kitchen ticket.
2. **Welcome.** The host greets the guest by name, mentions the weather, and reminds a regular of
   their usual: *"Good afternoon, Priya! Welcome back to Corner Café. You're at table 4. It's 18°C and
   cloudy out. Your usual lunch order is 1 × Spicy Chicken Burger, 1 × Peri-Peri Fries and 1 × Mango
   Lassi ($16.50): just say "my usual" if you fancy it. How are you feeling today?"* A new guest is also asked their name.
3. **Mood.** The guest taps or says a mood: something light, really hungry, comfort food, treat
   myself, something spicy, healthy, or need energy. `set_mood` stores it in session state.
4. **Personalised picks.** The recommender suggests dishes that fit the mood, the guest's usual
   order for this time of day, their taste (vegetarians never get meat), the time and the weather.
   It only recommends: the guest decides.
5. **Upgrade, like a waiter would.** When an item goes in, the menu agent offers its upgrade with
   the price: *"Would you like to make it a meal with fries and a cola for $4.00 more? Or I can add
   extra cheese for $1.00."* The guest says yes, picks the other option, or says no thanks.
   Upgrades are part of the order line (`Spicy Chicken Burger (Meal)`) and of its price.
6. **Confirm and place.** Checkout reads the order back and waits for "confirm". The order goes to
   the kitchen as a ticket for the table, is saved to the guest's history, and the chat shows a
   tracker that moves from Received to Preparing to Ready. "Where's my order?" asks the kitchen.

The kitchen screen (`/kitchen`) shows tickets in three lanes, with their table, upgrades and age.
Staff move a ticket on with one tap; in the demo tickets also move on by themselves.

![Kitchen screen with tickets for three tables](docs/kitchen.jpg)

```
cafe_host (root)          get_guest_context · save_profile · set_mood · get_past_orders
├── menu_agent            show_menu · describe_item · add_item · upgrade_item · remove_item
│                         order_usual · reorder_last
├── recommender_agent     recommend    (explainable: mood, habits, time, weather, pairings)
└── checkout_agent        review_order · place_order · order_status   (confirm, then kitchen)
```

### Time, weather, mood and order history

| Signal | Where it comes from | What it changes |
|---|---|---|
| **Mood** | the guest, when the waiter asks | the dishes that fit it go to the top of the suggestions |
| **Time of day**: breakfast, lunch, afternoon, evening | the guest's clock (or a demo time) | greeting; breakfast items in the morning, mains at lunch; which usual order applies |
| **Weather**: hot, mild, cold, wet | live from [Open-Meteo](https://open-meteo.com) for the café's location (or a demo preset) | warming food and hot drinks when it's cold or raining, cold drinks and light food when it's hot |
| **Usual order** for this time of day | past orders: items in at least half of the guest's orders at that time | greeting offers it; "my usual" orders it; it tops the suggestions |
| **Last order** | past orders | "same as last time" re-orders it |

Every placed order is saved with its time of day, weekday and weather, keyed by the ADK user id, so it
carries over to the guest's next visit. Each suggestion says why: *"your usual lunch order (4 of your
last 5)"*, *"it has a kick"*, *"warm and filling on a 9°C and rainy day"*. Once a meal has a main,
a side and a drink, the recommender stops suggesting more of them.

Two demo regulars come with a few weeks of history: **Priya** (flat white and croissant in the
morning, a spicy burger at lunch) and **Sam** (vegetarian: cappuccino and avocado toast, soup on cold
days). Pick a guest, a time and the weather on the **You** tab and say "Hi!".

### The web app

The page is built for phones first, after a "personal food concierge" design: a cream and amber
gradient, serif headings, a voice orb, mood and quick-reply chips, and food cards with prices.

- **Phone:** Home, Menu, Chat, You and Agents tabs in a floating bar; the order opens as a sheet.
- **Tablet:** the tabs move to a rail on the left.
- **Desktop (1200px and wider):** the order and the live agent panel sit beside the chat.
- **Voice chat:** tap the orb to talk to the waiter and hear the replies (Web Speech API, in
  browsers that have it).
- **Agents panel:** which agent is speaking, every handoff, tool call and state change, and the
  session state as JSON.

![Desktop: chat with the upgrade offer, the order, and the agent trace](docs/desktop.jpg)

#### Look and feel

- **Colour:** warm neutrals with one saffron accent for actions, plus a colour for each agent. A
  dark theme follows the device setting.
- **Type:** Fraunces for headings and Inter for the interface, with tabular figures for prices.
- **Food art:** every menu item has its own drawing (`web/static/food.svg`, mapped in
  `web/static/art.js`) on a tile tinted by category. Add an `image` to an item in
  `cafe_agent/menu.py` to show a photo instead.
- **Icons:** one line-icon set for moods, weather and the kitchen steps; no emoji.
- **Layout:** phone first (a floating tab bar), a rail on tablets, and a side column with the order
  and the agent trace on desktops. Targets are at least 44px, focus is visible, and motion stops
  when the device asks for reduced motion.

![Dark theme on a phone: home, chat and menu](docs/dark.jpg)

### What it shows

| ADK feature | Where |
|---|---|
| Agent tree with `transfer_to_agent` handoffs, including between sibling agents | `cafe_agent/agent.py` |
| Tools that read and write shared session state through `ToolContext` | `cafe_agent/tools.py` |
| `{placeholder?}` state injection into instructions (name, mood, order) | `cafe_host`, `recommender_agent`, `checkout_agent` |
| `before_agent_callback` that sets state defaults, so no agent sees a missing key | `init_state` |
| A custom `BaseLlm`: a rule-based offline model that runs the demo with no API key | `cafe_agent/offline_model.py` |
| `run_async(state_delta=…)` to refresh the time and weather in state before each turn | `web/app.py` |
| Tools that use `tool_context.user_id` to read and write history outside the session | `cafe_agent/history.py` |
| Streaming `Runner` events to a browser over Server-Sent Events | `web/app.py` |
| A tool with a side effect outside the session: `place_order` sends a kitchen ticket | `cafe_agent/kitchen.py` |

On the café side: quantities, upgrades with prices, removing items, case-insensitive and alias
matching ("coke" → Cola, "a large cola" → Cola (Large)), "did you mean" for ambiguous names ("the
burger"), suggestions that follow the guest's taste, and a checkout that reads the order back and
waits for "confirm". The menu is dummy data in `cafe_agent/menu.py`.

### Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

uvicorn web.app:app --reload      # open http://localhost:8000
```

| Page | For |
|---|---|
| `http://localhost:8000/?table=4` | a guest at table 4 (what the QR code opens) |
| `http://localhost:8000/tables` | printable QR codes for tables 1 to 8 |
| `http://localhost:8000/kitchen` | the kitchen screen |

The QR codes point at the address you opened `/tables` from, so open it from your computer's
network address (not `localhost`) if you want to scan them with a phone.

With no API key the agents run on the **offline demo model**: a rule-based stand-in for Gemini that
understands simple requests. Everything else is real ADK. To use Gemini:

```bash
cp cafe_agent/.env.example cafe_agent/.env
# set GOOGLE_API_KEY (from https://aistudio.google.com/apikey), or set up Vertex AI
```

The Agents panel shows which model is running.

Other ways to run it:

```bash
adk web                     # ADK's own dev UI: pick "cafe_agent"
python run_cafe.py          # scripted conversation in the terminal
python run_cafe.py -i       # chat in the terminal
```

Things to try: *"Hi!"*, *"I'm in the mood for something spicy"*, *"I'm starving, I'll have the
classic beef burger"*, *"Yes please"* (to the upgrade), *"No thanks, that's all"*, *"Confirm"*,
*"Where's my order?"*, *"My usual"*, *"Same as last time"*, *"What did I order before?"*,
*"Make the cappuccino large"*, *"Add two peri-peri fries and a large cola"*, *"Show me the
drinks"*, *"Tell me about the halloumi wrap"*, *"Remove one cola"*.

Settings (in `cafe_agent/.env` or the environment):

| Variable | Default | |
|---|---|---|
| `CAFE_LATITUDE`, `CAFE_LONGITUDE` | London | where the café is, for live weather |
| `CAFE_WEATHER` | on | `off` to skip the weather call |
| `CAFE_DB_PATH` | a file in the temp folder | the SQLite order history and kitchen tickets |
| `CAFE_KITCHEN_AUTO` | on | `off` so tickets move only when the kitchen screen moves them |

### Order through MCP

`mcp_server.py` serves the same four agents as an [MCP](https://modelcontextprotocol.io) server,
so an MCP client such as Claude Code, Gemini CLI or an IDE can order from the waiter. It has two
tools:

| Tool | Does |
|---|---|
| `start_visit(guest="", table="")` | starts a visit and returns the waiter's welcome and a `visit_id`. `guest` is a short id that brings back the guest's name, usual and past orders next time; try `demo-priya` or `demo-sam`. |
| `say(visit_id, message)` | passes on what the guest says and returns the waiter's reply and the order so far (items, total, status, order id) |

Run it on your machine and connect Claude Code, from this folder with the virtual environment set up:

```bash
# stdio: Claude Code starts the server itself
claude mcp add corner-cafe -e CAFE_MODEL_MODE=offline -- "$PWD/.venv/bin/python" "$PWD/mcp_server.py"

# or HTTP: start the server, then connect to it
python mcp_server.py --http               # http://127.0.0.1:8001/mcp
claude mcp add --transport http corner-cafe http://127.0.0.1:8001/mcp
```

Then ask Claude something like *"Use corner-cafe to order lunch for Priya at table 5. She feels
like something spicy."* Leave out `-e CAFE_MODEL_MODE=offline` to use Gemini with the key in
`cafe_agent/.env`. To watch the order reach the kitchen, run the web app too
(`uvicorn web.app:app`) and open `/kitchen`. Both read the same `CAFE_DB_PATH`, by default a file
in the temp folder.

The visit is passed explicitly as `visit_id` rather than through ADK's `to_mcp_server`, which
keeps one conversation per MCP connection. Clients of the current MCP protocol send each call on a
fresh connection, so with `to_mcp_server` the order would be forgotten after every message.
Visits are kept in the server's memory and end when it stops.

### Test it

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium     # only for the browser test
python -m pytest tests -q               # both projects' tests
```

No API key needed. The café's tests are:

- `test_cafe_tools.py`, `test_recommender.py`: the tools and the recommendation engine on their own
- `test_context.py`, `test_history.py`: time of day, weather (with the API mocked), usual orders and history tools
- `test_agent_flow.py`: a scripted model drives all four agents through the real ADK runner, and checks state and `{placeholder}` injection
- `test_offline_model.py`: how the offline model reads guest messages
- `test_journey.py`: moods, upgrades, the kitchen, and a whole visit from welcome to kitchen ticket through the ADK runner
- `test_api.py`: the HTTP API and its event stream
- `test_mcp.py`: a whole visit through an MCP client, in process and with the server started over stdio
- `test_ui.py`: a browser walks the journey on the live page, from a table link to the kitchen screen, on desktop and phone (skipped if Playwright is not installed)

CI runs these in the `cafe` job on every push (`.github/workflows/ci.yml`). The order assistant's checks run in the `check` job.

### Deploy to Cloud Run

```bash
gcloud run deploy corner-cafe --source . --region us-central1 --allow-unauthenticated \
  --set-secrets GOOGLE_API_KEY=gemini-api-key:latest
```

This builds the `Dockerfile`. Store the key in Secret Manager first
(`gcloud secrets create gemini-api-key --data-file=-`). Leave out `--set-secrets` to deploy the
offline demo.

Before you share a public link:

- Order history and kitchen tickets are in a SQLite file, and Cloud Run's disk is wiped on restart.
  Point `history.py` and `kitchen.py` at Firestore or Cloud SQL to keep them.
- `/kitchen` and `/tables` are open to anyone with the link. Put them behind a login before real
  staff use them.
- Sessions are kept in memory, so they are lost when an instance restarts, and each instance has its own.
  For more than one instance, swap `InMemorySessionService` in `web/app.py` for ADK's
  `DatabaseSessionService` or `VertexAiSessionService`.
- A public page spends your Gemini quota. Messages are capped at 500 characters. Add rate limiting,
  or put the service behind Identity-Aware Proxy, if you expect traffic.

### Project layout

```
cafe_agent/
  agent.py           the four agents and how the model is chosen
  tools.py           tools and state defaults
  menu.py            dummy menu, upgrades, moods, pairings and item matching
  context.py         time of day and live weather
  history.py         past orders, profiles, usual orders, demo guests
  kitchen.py         kitchen tickets and their status
  recommender.py     scoring engine behind recommend()
  offline_model.py   rule-based BaseLlm for running without a key
web/
  app.py             FastAPI server: session, chat (SSE), menu, history, kitchen, QR codes
  static/            guest app (index.html, app.js, styles.css), kitchen.html/.js, tables.html
tests/               see "Test it"
run_cafe.py          terminal client
mcp_server.py        MCP server: start_visit and say
Dockerfile           Cloud Run image
```

Keep `cafe_agent/.env` out of Git (it is in `.gitignore`).

## Order assistant


A small multi-agent app built with [Google's Agent Development Kit](https://adk.dev).
Four agents share one session state to take an order, recommend add-ons and
write a summary. It is a reference for the parts of an agent that matter once
it leaves the demo stage: business rules in code, guardrails, evals, cost
visibility and tests that run without an API key.

```
order_assistant (root)            save_profile
├── catalog_agent                 show_menu, record_view, add_item, remove_item
├── recommender_agent             recommend
└── order_summary_agent           no tools; reads state through {placeholders}
```

What each piece does:

- **Session state is the only thing the agents share.** Tools write it
  (`order_assistant_agent/state.py` lists every key) and instructions read it
  through `{placeholders}`. Placeholders are optional (`{name?}`), because a
  required key that is missing from state raises a `KeyError`.
- **The recommender uses three signals:** what is in the order (items bought
  together), what the user looked at, and their taste preference.
- **Money is computed in code.** Prices are whole cents and the total is
  recalculated by the tools on every change. The summary agent only reads it.
- **Users can change the order after the summary.** Every agent can hand off
  to `catalog_agent`, so the conversation is never stuck on a tool-less agent.
- **Guardrails run in code** (`guardrails.py`): a `before_tool_callback`
  rejects oversized and control-character arguments, and logs each call by
  argument name only, so personal data stays out of logs.
- **Cost is visible per agent.** `observability.py` logs prompt, output and
  total tokens after each model call, and each role can use its own model.

### What's included

```
order_assistant_agent/
├── agent.py            agent tree and instructions; build_root_agent() factory
├── tools.py            tools the agents call (order rules and totals live here)
├── catalog.py          mock menu, prices in cents, "bought together" table
├── state.py            every session state key, in one place
├── guardrails.py       before_tool_callback: argument checks and call logging
├── observability.py    per-agent token usage logging
└── config.py           model per agent role, from environment variables
evals/
├── generate_evalset.py builds the eval set with ADK's own classes
├── order_assistant.evalset.json   four conversations for `adk eval`
└── test_config.json    tool-matching criterion for the evals
webapp/                 web interface: FastAPI server, offline demo, static UI
tests/                  62 tests, no API key needed (scripted model)
run_agent.py            run a conversation from Python
pyproject.toml          dependencies, ruff and mypy settings
.github/workflows/      CI on Python 3.11, 3.12 and 3.13
```

### Who this is for

| If you are | You get |
|---|---|
| Learning ADK | A small project that shows a root agent, sub-agents, tools, shared session state and `{placeholders}` working together, with the common traps explained. |
| Starting a real agent project | A structure to copy: tools, callbacks and config in separate modules, an agent factory, and tests that need no API key. |
| Leading an AI or product team | A concrete example of what moves an agent toward production: rules enforced in code, a guardrail, evals, cost visibility per agent, and CI. |
| Reviewing agent code | A checklist in code form. Each practice is small enough to read in a few minutes and has a test. |

### Run it

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,eval,web]"

cp order_assistant_agent/.env.example order_assistant_agent/.env
# add your Gemini API key from Google AI Studio

adk web               # web UI: pick "order_assistant_agent"
python run_agent.py   # or a scripted conversation from Python; add -v for logs
```

Run both from this folder (the one that contains `order_assistant_agent/`).
Try: "Hi, I'm Priya. I like spicy food. Add two Spicy Chicken Burgers. What goes with them?"

#### Choose models per agent

```bash
ORDER_ASSISTANT_MODEL=gemini-2.5-flash            # all agents
ORDER_ASSISTANT_SUMMARY_MODEL=gemini-2.5-flash-lite   # one role: ROOT, CATALOG, RECOMMENDER, SUMMARY
```

### Web interface

<p align="center">
  <img src="docs/web-light.png" alt="Chat on the left, live order card on the right" width="620">
  <img src="docs/web-mobile-dark.png" alt="On a phone the order slides up as a sheet, shown in dark mode" width="170">
</p>

A chat beside a live order card. The total rolls as the order changes, and the
suggestions and menu in the card have Add buttons that send the request through
the chat. It follows the system light or dark setting, works on phones (the order
becomes a sheet) and respects reduced motion.

```bash
python -m webapp          # http://127.0.0.1:8000
python -m webapp --demo   # force the offline demo
```

With a Gemini key it talks to the real agents. Without one it starts in **demo
mode**: a scripted concierge reads simple phrases and calls the same tools, so
the order, totals and suggestions are real but the wording is not from a model.
The page says which mode it is in.

It is built for local use. There is no sign-in or rate limit, so put both in
front of it before you expose it (live mode spends your API quota). Sessions
live in memory and the 200 most recent are kept. Messages are capped at 500
characters, and the page sends a strict content security policy.

### Test it

```bash
pytest tests/test_tools.py tests/test_end_to_end.py tests/test_evals.py tests/test_guardrails.py tests/test_web.py   # 62 tests, no API key needed
ruff check . && ruff format --check . && mypy
```

The tests replace Gemini with a scripted model. Everything else is real ADK:
agent transfer, tool calls, session state and placeholder injection. CI runs
the same checks on Python 3.11, 3.12 and 3.13.

A scripted model ignores prompts, so tests cannot tell you whether Gemini
follows the instructions. That is what the evals are for.

### Evaluate it

`evals/order_assistant.evalset.json` holds four short conversations. Each one
states the tool calls that must happen and the session state the tools must
leave behind, including the case where the user changes the order after the
summary.

```bash
adk eval order_assistant_agent evals/order_assistant.evalset.json \
  --config_file_path evals/test_config.json --print_detailed_results
```

This calls Gemini, so it needs your API key. Edit the cases in
`evals/generate_evalset.py` and run `python evals/generate_evalset.py` to
regenerate the JSON. Offline tests check that the eval set only names real
tools and state keys, and that replaying its expected tool calls produces the
state it expects.

### Deploy

```bash
adk deploy cloud_run --project=YOUR_PROJECT --region=YOUR_REGION order_assistant_agent
```

### What this does not do

- The catalog and the "bought together" table are mock data. Replace
  `catalog.py` and the scoring in `tools.recommend` with your own services.
- Sessions are in memory, so state is lost on restart. Use a persistent ADK
  session service for anything real.
- There is no authentication, payment or order submission. The summary is the
  end of the flow.

## License

MIT. See [LICENSE](LICENSE).
