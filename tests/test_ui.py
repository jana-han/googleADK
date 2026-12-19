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


def test_page_takes_a_whole_order(base_url, browser):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url)
    page.wait_for_selector(".agent-node")
    assert page.text_content("#mode-badge") == "Offline demo model"

    send_and_wait(page, "[data-prompt^=\"Hi, I'm Priya\"]")
    assert page.text_content("#guest-name") == "Priya"
    send_and_wait(page, "[data-prompt^='Tell me about the Spicy']")
    assert page.text_content("#cart-total") == "$9.50"
    send_and_wait(page, "[data-prompt='What goes with it?']")
    assert page.locator("#suggested .add-btn").count() >= 2
    send_and_wait(page, "#suggested .add-btn >> nth=0")
    send_and_wait(page, "[data-prompt='Checkout']")
    send_and_wait(page, "[data-prompt='Confirm']")

    assert page.text_content("#order-status") == "placed"
    assert page.is_visible("#placed-banner")
    # every agent showed up in the trace
    for agent in ("cafe_host", "menu_agent", "recommender_agent", "checkout_agent"):
        assert page.locator(f".tr[data-agent='{agent}']").count() > 0
    assert errors == []
