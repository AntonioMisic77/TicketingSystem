"""
Advanced Playwright tests targeting features that required non-trivial
migration from Selenium.

  test_confirm_delete_dialog    — page.on("dialog") registered BEFORE the click
  test_ticket_detail_in_iframe  — frame_locator() instead of switch_to.frame
  test_open_ticket_in_new_tab   — context.expect_page() instead of window_handles
  test_toast_auto_dismiss       — expect().to_be_visible() then .to_be_hidden()
  test_shadow_dom_copy_widget   — CSS auto-pierces shadow DOM
  test_drag_drop_kanban_close   — locator.drag_to() instead of ActionChains

Migrated from Selenium (tests/e2e_advanced.py).

Run headless (default):
    pytest tests/e2e_advanced_playwright.py

Run with a visible browser:
    pytest tests/e2e_advanced_playwright.py --headed
"""
import pytest
from playwright.sync_api import Page, expect
from django.contrib.auth.models import User

from tickets.models import Ticket

pytestmark = pytest.mark.django_db(transaction=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _login(page: Page, base_url: str, username: str, password: str):
    page.goto(f"{base_url}/")
    page.locator("#username-input").fill(username)
    page.locator("#password-input").fill(password)
    page.locator("#login-button").click()


def _logout(page: Page):
    page.locator("#logout-button").click()
    expect(page.locator("#login-button")).to_be_visible()


# ---------------------------------------------------------------------------
# Test 1 — Confirm-on-delete JS dialog
#
# Playwright: register page.on("dialog") BEFORE the click that triggers it.
# The handler fires synchronously, unlike Selenium's switch_to.alert.
# ---------------------------------------------------------------------------

def test_confirm_delete_dialog(live_server, page: Page):
    """Red button triggers confirm(); accepting it deletes the ticket."""
    user = User.objects.create_user(username="pw_confirm", password="pass")
    ticket = Ticket.objects.create(user=user, title="Confirm me", description="pls")

    _login(page, live_server.url, "pw_confirm", "pass")
    expect(page.locator(f"#confirm-delete-{ticket.id}")).to_be_visible()

    # Register dialog handler BEFORE the click
    page.on("dialog", lambda dialog: dialog.accept())

    page.locator(f"#confirm-delete-{ticket.id}").click()

    expect(page.locator("#empty-state")).to_contain_text("No tickets")

    _logout(page)


# ---------------------------------------------------------------------------
# Test 2 — Ticket detail in an iframe
#
# Playwright: frame_locator() chains keep context automatically —
# no explicit switch_to.frame / switch_to.default_content needed.
# ---------------------------------------------------------------------------

def test_ticket_detail_in_iframe(live_server, page: Page):
    """Click View → detail page loads in an iframe; assert content inside the frame."""
    user = User.objects.create_user(username="pw_iframe", password="pass")
    ticket = Ticket.objects.create(
        user=user, title="IFrame Ticket", description="See me inside", severity="high"
    )

    _login(page, live_server.url, "pw_iframe", "pass")
    expect(page.locator(f"#view-ticket-{ticket.id}")).to_be_visible()

    page.locator(f"#view-ticket-{ticket.id}").click()

    # frame_locator auto-scopes into the iframe — no switch needed
    frame = page.frame_locator("#ticket-detail-frame")
    expect(frame.locator("#detail-title")).to_contain_text("IFrame Ticket")
    expect(frame.locator("#detail-severity")).to_have_text("high", ignore_case=True)

    # No switch_to.default_content needed — we're still on the main page
    _logout(page)


# ---------------------------------------------------------------------------
# Test 3 — Open ticket detail in a new tab
#
# Playwright: context.expect_page() context manager — no handle bookkeeping.
# ---------------------------------------------------------------------------

def test_open_ticket_in_new_tab(live_server, page: Page):
    """↗ link opens the detail page in a new browser tab."""
    user = User.objects.create_user(username="pw_newtab", password="pass")
    ticket = Ticket.objects.create(user=user, title="New Tab Ticket", description="open me")

    _login(page, live_server.url, "pw_newtab", "pass")
    expect(page.locator(f"#open-tab-{ticket.id}")).to_be_visible()

    # expect_page() waits for the new tab/page to open
    with page.context.expect_page() as new_page_info:
        page.locator(f"#open-tab-{ticket.id}").click()

    new_page = new_page_info.value
    new_page.wait_for_load_state()

    expect(new_page.locator("#detail-title")).to_contain_text("New Tab Ticket")

    new_page.close()
    _logout(page)


# ---------------------------------------------------------------------------
# Test 4 — Auto-dismissing toast after ticket submit
#
# Playwright: expect().to_be_visible() then .to_be_hidden() — both auto-retry.
# ---------------------------------------------------------------------------

def test_toast_auto_dismiss(live_server, page: Page):
    """Toast appears immediately after submit and disappears within ~4 s."""
    User.objects.create_user(username="pw_toast", password="pass")

    _login(page, live_server.url, "pw_toast", "pass")
    expect(page.locator("#ticket-title-input")).to_be_visible()

    page.locator("#ticket-title-input").fill("Toast Test")
    page.locator("#ticket-description-input").fill("checking toast")
    page.locator("#submit-ticket-button").click()

    # Toast should appear then auto-dismiss
    expect(page.locator("#toast")).to_be_visible()
    expect(page.locator("#toast")).to_be_hidden(timeout=10000)

    _logout(page)


# ---------------------------------------------------------------------------
# Test 5 — Shadow-DOM "copy ID" widget
#
# Playwright: CSS selectors auto-pierce shadow DOM by default.
# No shadow_root access needed.
# ---------------------------------------------------------------------------

def test_shadow_dom_copy_widget(live_server, page: Page):
    """Clicking the Copy ID button inside the shadow root shows the 'Copied!' message."""
    user = User.objects.create_user(username="pw_shadow", password="pass")
    ticket = Ticket.objects.create(user=user, title="Shadow Ticket", description="copy my id")

    _login(page, live_server.url, "pw_shadow", "pass")
    expect(page.locator(f"#copy-widget-{ticket.id}")).to_be_visible()

    # Playwright auto-pierces shadow DOM — just use CSS selectors
    page.locator(f"#copy-widget-{ticket.id} .copy-btn").click()

    expect(page.locator(f"#copy-widget-{ticket.id} .copied-msg")).to_be_visible()

    _logout(page)


# ---------------------------------------------------------------------------
# Test 6 — Drag-and-drop kanban close (admin)
#
# Playwright: locator.drag_to(target) — uses browser-native drag,
# far more reliable than Selenium ActionChains.
# ---------------------------------------------------------------------------

def test_drag_drop_kanban_close(live_server, page: Page):
    """Dragging a card from the Open column to the Closed column closes the ticket."""
    reg_user = User.objects.create_user(username="pw_drag_user", password="pass")
    User.objects.create_user(username="pw_drag_admin", password="pass", is_staff=True)
    ticket = Ticket.objects.create(user=reg_user, title="Drag To Close", description="drag me")

    _login(page, live_server.url, "pw_drag_admin", "pass")
    expect(page.locator("#col-open")).to_be_visible()
    expect(page.locator(f"#card-{ticket.id}")).to_be_visible()

    # drag_to() — browser-native drag, much more reliable than ActionChains
    page.locator(f"#card-{ticket.id}").drag_to(page.locator("#col-closed"))

    expect(page.locator(f"#ticket-status-{ticket.id}")).to_have_text("closed", ignore_case=True)

    _logout(page)
