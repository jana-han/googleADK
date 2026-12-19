"""Browser smoke test: the page takes a whole order against a live server.

Skipped unless Playwright for Python and a Chromium build are installed:
    pip install playwright && playwright install chromium
Set PLAYWRIGHT_CHROMIUM to use a Chromium you already have.
"""

import os
import socket
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url():
    import uvicorn

    from web.app import app

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        kwargs = {}
        if os.getenv("PLAYWRIGHT_CHROMIUM"):
            kwargs["executable_path"] = os.environ["PLAYWRIGHT_CHROMIUM"]
        try:
            b = p.chromium.launch(**kwargs)
        except Exception as exc:  # no browser installed
            pytest.skip(f"Chromium not available: {exc}")
        yield b
        b.close()


def send_and_wait(page, selector):
    page.click(selector)
    page.wait_for_function("() => !document.querySelector('#send').disabled")


def test_regular_guest_gets_their_usual_and_history_updates(base_url, browser):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url)
    page.wait_for_selector(".agent-node")
    assert page.text_content("#mode-badge") == "Offline demo model"

    page.select_option("#guest-select", "demo-priya")
    page.select_option("#time-select", "08:30")
    page.select_option("#weather-select", "rainy")
    page.wait_for_function("() => document.querySelector('#context-now').textContent.includes('rainy')")

    send_and_wait(page, "[data-prompt='Hi!']")
    greeting = page.locator(".msg.agent .bubble").last.text_content()
    assert "Good morning, Priya" in greeting and "rainy" in greeting and "Flat White" in greeting

    send_and_wait(page, "[data-prompt='Yes please']")
    assert page.text_content("#cart-total") == "$6.40"
    send_and_wait(page, "[data-prompt='What should I have?']")
    assert "warm" in page.text_content("#suggested")
    send_and_wait(page, "[data-prompt='Checkout']")
    send_and_wait(page, "[data-prompt='Confirm']")

    assert page.text_content("#order-status") == "placed"
    assert page.is_visible("#placed-banner")
    # the new order is now the newest in the history tab (seeded ones are never at 08:30)
    page.wait_for_function(
        "() => (document.querySelector('#past-orders li')?.textContent || '').includes('08:30')"
    )
    for agent in ("cafe_host", "menu_agent", "recommender_agent", "checkout_agent"):
        assert page.locator(f".tr[data-agent='{agent}']").count() > 0
    assert errors == []


def test_new_guest_on_a_hot_lunchtime(base_url, browser):
    page = browser.new_page()
    page.goto(base_url)
    page.wait_for_selector(".agent-node")
    page.select_option("#guest-select", "self")
    page.select_option("#time-select", "12:30")
    page.select_option("#weather-select", "hot")
    page.wait_for_function("() => document.querySelector('#context-now').textContent.includes('31')")
    send_and_wait(page, "[data-prompt='Hi!']")
    assert "What's your name" in page.locator(".msg.agent .bubble").last.text_content()
    assert "New guest" in page.text_content("#habits")
    send_and_wait(page, "[data-prompt='What should I have?']")
    assert "31°C" in page.text_content("#suggested")
