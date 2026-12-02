import os
import secrets
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright

from scripts.stack import settings

BROWSER_BASE = os.getenv("ORDERFLOW_BROWSER_BASE", "http://127.0.0.1:18080")

pytestmark = [pytest.mark.live, pytest.mark.browser]


@pytest.fixture(
    scope="module", params=os.getenv("BROWSER_ENGINES", "chromium,firefox,webkit").split(",")
)
def browser(request):
    with sync_playwright() as pw:
        local = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        executable = os.getenv("CHROMIUM_PATH") or (local if Path(local).exists() else None)
        b = getattr(pw, request.param).launch(
            executable_path=executable if request.param == "chromium" else None
        )
        yield b
        b.close()


@pytest.mark.parametrize("width", [390, 1440])
def test_catalogue_states_and_cart(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.goto(BROWSER_BASE)
    expect(page.get_by_role("heading", name="Product catalogue")).to_be_visible()
    page.get_by_label("Search products").fill("Field Notes")
    expect(page.get_by_text("Field Notes Journal", exact=True)).to_be_visible()
    page.get_by_label("List view").click()
    page.get_by_text("Field Notes Journal", exact=True).click()
    expect(page.get_by_role("heading", name="Field Notes Journal")).to_be_visible()
    page.get_by_role("button", name="Add to cart").click()
    page.get_by_role("button", name="View cart").click()
    page.get_by_label("Increase quantity").click()
    expect(page.get_by_text("$36.00")).to_be_visible()
    page.get_by_label("Remove product").click()
    expect(page.get_by_text("Your cart is empty")).to_be_visible()
    page.get_by_role("link", name="Browse catalogue").click()
    page.get_by_label("Search products").fill("no-such-product-001")
    expect(page.get_by_text("No matching products")).to_be_visible()
    page.route(
        "**/api/v1/catalog/products?*",
        lambda route: route.fulfill(
            status=503, json={"error": {"message": "Database temporarily unavailable"}}
        ),
    )
    page.get_by_label("Search products").fill("office")
    expect(page.get_by_role("alert")).to_have_text("Database temporarily unavailable")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


def test_customer_browser_checkout(browser):
    page = browser.new_page()
    page.goto(BROWSER_BASE + "/#catalogue")
    page.get_by_label("Add Field Notes Journal to cart").click()
    page.get_by_role("button", name="View cart").click()
    page.get_by_role("button", name="Sign in to check out").click()
    page.get_by_role("button", name="Create an account").click()
    page.get_by_label("Email").fill(uuid4().hex + "@browser.test")
    page.get_by_label("Password").fill(secrets.token_urlsafe(20))
    page.get_by_role("button", name="Create account", exact=True).click()
    page.get_by_role("button", name="Place order").click()
    expect(page.get_by_text("confirmed", exact=True).first).to_be_visible(timeout=45000)
    page.get_by_role("link", name="My orders").click()
    expect(page.get_by_role("cell", name="confirmed")).to_be_visible()
    page.close()


def test_admin_browser(browser):
    env = os.environ if os.getenv("ADMIN_PASSWORD") else settings()
    page = browser.new_page()
    page.goto(BROWSER_BASE + "/#login")
    page.get_by_label("Email").fill(env["ADMIN_EMAIL"])
    page.get_by_label("Password").fill(env["ADMIN_PASSWORD"])
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.get_by_role("link", name="Overview", exact=True).click()
    expect(page.get_by_text("Confirmed revenue")).to_be_visible()
    page.get_by_role("link", name="Inventory", exact=True).click()
    page.get_by_role("button", name="New product").click()
    page.get_by_label("name", exact=True).fill("Browser fixture")
    page.get_by_label("SKU", exact=True).fill("UI-" + uuid4().hex[:8].upper())
    page.get_by_label("category", exact=True).fill("Test fixtures")
    page.get_by_label("description", exact=True).fill("Browser administrative test")
    page.get_by_label("Price (USD)").fill("3.25")
    page.get_by_role("button", name="Save product").click()
    expect(page.get_by_role("button", name="Save product")).to_have_count(0)
    page.get_by_role("link", name="Operations ledger").click()
    expect(page.get_by_role("columnheader", name="amount")).to_be_visible()
    page.get_by_role("button", name="movements", exact=True).click()
    expect(page.get_by_role("columnheader", name="available delta")).to_be_visible()
    page.close()
