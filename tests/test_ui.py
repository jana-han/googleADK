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


def idle(page):
    page.wait_for_function("() => !document.body.classList.contains('busy')")


def tap(page, selector):
    page.click(selector)
    idle(page)


def say(page, text):
    page.fill("#chat-input", text)
    page.press("#chat-input", "Enter")
    idle(page)


def last_reply(page):
    return page.locator(".msg.agent .bubble").last.text_content()


def watch(page):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    return errors


def test_table_service_from_qr_code_to_kitchen(base_url, browser):
    """Priya scans table 3's QR code at breakfast on a rainy day."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = watch(page)
    page.goto(base_url + "/?table=3#you")
    page.wait_for_selector(".guest-opt")
    assert page.text_content("#table-badge") == "Table 3"
    assert page.locator("[data-mode-badge]").first.text_content() == "Offline demo model"
    page.click("[data-time='08:30']")
    page.click("[data-weather='rainy']")
    page.wait_for_function("() => document.querySelector('#context-now').textContent.includes('rainy')")

    # 1. welcome: time of day, name, table, weather, and "how are you feeling?"
    page.click(".nav-btn[data-view='chat']")
    tap(page, "#replies [data-say='Hi!']")
    greeting = last_reply(page)
    for words in ("Good morning, Priya", "table 3", "rainy", "How are you feeling today"):
        assert words in greeting
    # 2. the mood, then personalised suggestions as cards
    tap(page, "#replies [data-say='I need a pick-me-up']")
    assert "pick-me-up" in page.locator(".food-row").last.text_content()
    # 3. her usual, then a cappuccino with the upgrade the waiter offers
    say(page, "My usual, please")
    assert page.text_content(".order-card .cart-total") == "$6.40"
    say(page, "Add a cappuccino")
    assert "Would you like to make it a large for $0.60 more?" in last_reply(page)
    tap(page, ".upgrade-card .up-opt >> nth=0")
    assert "Cappuccino" in page.text_content(".order-card") and "Large" in page.text_content(".order-card")
    assert page.text_content(".order-card .cart-total") == "$10.40"
    # 4. confirm, 5. sent to the kitchen and tracked until it is being prepared
    tap(page, "#replies .chip-main")  # "That's all, thanks"
    tap(page, "#replies .chip-main")  # "Confirm"
    assert "gone to the kitchen" in last_reply(page)
    page.wait_for_selector(".msg .tracker[data-status='preparing']", timeout=15000)

    # the kitchen screen shows the ticket for table 3
    kitchen = browser.new_page()
    kitchen.goto(base_url + "/kitchen")
    kitchen.wait_for_selector(".ticket")
    assert "Table 3" in kitchen.text_content("#board") and "Large" in kitchen.text_content("#board")
    kitchen.close()

    # the order is now her newest past order, and every agent took part
    page.wait_for_function(
        "() => (document.querySelector('#past-orders li')?.textContent || '').includes('08:30')"
    )
    for agent in ("cafe_host", "menu_agent", "recommender_agent", "checkout_agent"):
        assert page.locator(f".tr[data-agent='{agent}']").count() > 0
    assert errors == []


def test_new_guest_on_a_hot_lunchtime(base_url, browser):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(base_url + "/#you")
    page.wait_for_selector(".guest-opt")
    page.click("[data-guest='self']")
    page.click("[data-time='12:30']")
    page.click("[data-weather='hot']")
    page.wait_for_function("() => document.querySelector('#context-now').textContent.includes('31')")
    assert "First visit" in page.text_content("#usual-card")
    page.click(".nav-btn[data-view='chat']")
    tap(page, "#replies [data-say='Hi!']")
    assert "May I have your name?" in last_reply(page)
    tap(page, "#replies [data-say='Something light, please']")
    assert "light, as you wanted" in page.locator(".food-row").last.text_content()


def test_phone_layout_cart_sheet_and_voice(base_url, browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    errors = watch(page)
    page.goto(base_url + "/")
    page.wait_for_selector("#mood-chips .chip")
    assert page.is_visible(".nav") and not page.is_visible(".aside")
    page.click("#view-home .cart-btn")
    assert page.is_visible("#cart-sheet")
    page.click("#cart-sheet [data-close='cart'].round-btn")
    assert not page.is_visible("#cart-sheet")
    page.click("#home-orb")
    assert page.is_visible("#voice")
    page.click("#voice [data-close='voice'].round-btn")
    assert not page.is_visible("#voice")
    tap(page, "#mood-chips [data-say='I fancy a treat']")
    assert page.is_visible("#view-chat") and "treat" in page.text_content("#messages")
    assert errors == []
