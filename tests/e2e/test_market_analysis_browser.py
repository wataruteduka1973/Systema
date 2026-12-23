"""The merged market analysis page: predict from a new keyword or a saved one, and save new ones.

Yahoo retrieval is replaced with deterministic closed auctions; nothing external is contacted.
"""

from datetime import datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from playwright.sync_api import expect, sync_playwright

from Main.views import utils

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

KEYWORD = "テスト機"


def _closed_items(keyword):
    today = datetime.now().replace(hour=21, minute=0, second=0, microsecond=0)
    return [
        {
            "name": f"{keyword} 本体 中古 {index}",
            "price": 10000 + index * 40,
            "startPrice": 1000,
            "bidding": 5,
            "url": f"https://auctions.yahoo.co.jp/jp/auction/x{index:09d}",
            "time": (today - timedelta(days=80 - index)).isoformat(),
        }
        for index in range(80)
    ]


def test_market_analysis_predicts_from_new_and_saved_keywords(db_for_e2e, live_server, monkeypatch):
    monkeypatch.setattr(utils, "scrape_data", _closed_items)
    monkeypatch.setattr(utils, "scrape_closed_history", _closed_items)
    get_user_model().objects.create_user("market-analysis", password="password")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(15_000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(f"{live_server.url}/accounts/login/")
            page.fill('input[name="username"]', "market-analysis")
            page.fill('input[name="password"]', "password")
            page.click('button[type="submit"]')

            # The old prediction page opens the new-keyword tab of the merged page.
            page.goto(f"{live_server.url}/taskle/Yahuoku_prediction")
            expect(page).to_have_url(f"{live_server.url}/taskle/Deep_Analysis?source=new")
            expect(page.locator("#sourceNewTab")).to_have_attribute("aria-selected", "true")
            expect(page.locator("#sourceNew")).to_be_visible()
            expect(page.locator("#sourceHistory")).to_be_hidden()
            expect(page.locator("#predictionSection")).to_be_hidden()

            page.fill("#search", KEYWORD)
            page.click("#button-search")
            expect(page.locator("#predictionSection")).to_be_visible()
            expect(page.locator("#predictionKeyword")).to_have_text(f"：{KEYWORD}")
            expect(page.locator("#predictionProgress")).to_be_hidden()
            expect(page.locator("#predictionSummary .analysis-card")).to_have_count(4)
            expect(page.locator("#backtestSummary")).to_contain_text("回の検証")
            # One category only, so there is nothing to choose or compare.
            expect(page.locator("#segmentScopeField")).to_be_hidden()
            expect(page.locator("#scopeComparisonPanel")).to_be_hidden()
            expect(page.locator("#storedAnalysis")).to_be_hidden()

            # Saving moves the keyword into the history tab and shows its stored summary.
            page.click("#saveKeyword")
            expect(page.locator("#sourceHistoryTab")).to_have_attribute("aria-selected", "true")
            expect(page.locator("#searchWordDropdown")).to_have_value(KEYWORD)
            expect(page.locator("#storedAnalysis")).to_be_visible()
            expect(page.locator("#marketSummaryCards")).to_contain_text("80件")
            expect(page.locator("#saveKeyword")).to_be_hidden()
            expect(page).to_have_url(f"{live_server.url}/taskle/Deep_Analysis")

            # Switching tabs clears the results; a saved keyword predicts from the history tab.
            page.click("#sourceNewTab")
            expect(page.locator("#predictionSection")).to_be_hidden()
            page.click("#sourceHistoryTab")
            expect(page.locator("#storedAnalysis")).to_be_hidden()
            page.select_option("#searchWordDropdown", KEYWORD)
            page.click("#predictSavedKeyword")
            expect(page.locator("#predictionSection")).to_be_visible()
            expect(page.locator("#saveKeyword")).to_be_hidden()

            # A keyword typed again that is already saved offers no second save.
            page.click("#sourceNewTab")
            page.fill("#search", KEYWORD)
            page.press("#search", "Enter")
            expect(page.locator("#predictionSection")).to_be_visible()
            expect(page.locator("#saveKeyword")).to_be_hidden()
            assert errors == []
        finally:
            browser.close()


def _mixed_items(keyword):
    today = datetime.now().replace(microsecond=0)
    kinds = (
        ("1", "本体", "中古 本体", 20000),
        ("1", "本体", "新品 本体", 30000),
        ("2", "<b>ケース</b>", "新品 ケース", 900),
    )
    return [
        {
            "name": f"{keyword} {name}",
            "price": price + day % 7 * 50,
            "time": (today - timedelta(days=day, minutes=1)).isoformat(),
            "categoryId": category,
            "categoryName": category_name,
        }
        for day in range(150)
        for category, category_name, name, price in kinds
    ]


@pytest.mark.parametrize("viewport", [(1280, 900), (390, 844)], ids=["desktop", "phone"])
def test_category_and_condition_can_be_switched_without_another_search(
    db_for_e2e, live_server, monkeypatch, viewport
):
    calls = []

    def fetch(keyword):
        calls.append(keyword)
        return _mixed_items(keyword)

    monkeypatch.setattr(utils, "scrape_closed_history", fetch)
    get_user_model().objects.create_user("market-segments", password="password")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
        page.set_default_timeout(15_000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(f"{live_server.url}/accounts/login/")
            page.fill('input[name="username"]', "market-segments")
            page.fill('input[name="password"]', "password")
            page.click('button[type="submit"]')
            page.goto(f"{live_server.url}/taskle/Deep_Analysis?source=new&keyword={KEYWORD}")

            summary = page.locator("#predictionSummary")
            expect(page.locator("#segmentScope")).to_have_value("main")
            page.select_option("#segmentCondition", "used")
            expect(summary).to_contain_text("20,150円")
            page.select_option("#segmentScope", "category:2")
            expect(summary).to_contain_text("1,050円")
            # Cases are never sold as used, so the choice falls back to one that exists.
            expect(page.locator("#segmentCondition")).to_have_value("regular")
            expect(page.locator("#scopeComparison")).to_contain_text("<b>ケース</b>")

            page.locator("#scopeComparison button", has_text="主なカテゴリ").click()
            page.locator("#conditionComparison button", has_text="新品").click()
            expect(summary).to_contain_text("30,150円")
            expect(page.locator("#segmentCondition")).to_have_value("new")

            page.locator("#backtestTableArea summary").click()
            expect(page.locator("#backtestRows tr").first).to_contain_text("範囲内")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert calls == [KEYWORD]
            assert errors == []
        finally:
            browser.close()
