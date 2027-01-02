# Order assistant (Google ADK)

[![CI](https://github.com/jana-han/googleADK/actions/workflows/ci.yml/badge.svg)](https://github.com/jana-han/googleADK/actions/workflows/ci.yml)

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

## What's included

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

## Who this is for

| If you are | You get |
|---|---|
| Learning ADK | A small project that shows a root agent, sub-agents, tools, shared session state and `{placeholders}` working together, with the common traps explained. |
| Starting a real agent project | A structure to copy: tools, callbacks and config in separate modules, an agent factory, and tests that need no API key. |
| Leading an AI or product team | A concrete example of what moves an agent toward production: rules enforced in code, a guardrail, evals, cost visibility per agent, and CI. |
| Reviewing agent code | A checklist in code form. Each practice is small enough to read in a few minutes and has a test. |

## Run it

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

### Choose models per agent

```bash
ORDER_ASSISTANT_MODEL=gemini-2.5-flash            # all agents
ORDER_ASSISTANT_SUMMARY_MODEL=gemini-2.5-flash-lite   # one role: ROOT, CATALOG, RECOMMENDER, SUMMARY
```

## Web interface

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

## Test it

```bash
pytest           # 33 tests, no API key needed
ruff check . && ruff format --check . && mypy
```

The tests replace Gemini with a scripted model. Everything else is real ADK:
agent transfer, tool calls, session state and placeholder injection. CI runs
the same checks on Python 3.11, 3.12 and 3.13.

A scripted model ignores prompts, so tests cannot tell you whether Gemini
follows the instructions. That is what the evals are for.

## Evaluate it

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

## Deploy

```bash
adk deploy cloud_run --project=YOUR_PROJECT --region=YOUR_REGION order_assistant_agent
```

## What this does not do

- The catalog and the "bought together" table are mock data. Replace
  `catalog.py` and the scoring in `tools.recommend` with your own services.
- Sessions are in memory, so state is lost on restart. Use a persistent ADK
  session service for anything real.
- There is no authentication, payment or order submission. The summary is the
  end of the flow.

## License

MIT. See [LICENSE](LICENSE).
