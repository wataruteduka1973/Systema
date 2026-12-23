"""The helpers every page script shares (static/JS/Common.js), run in a real browser."""

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

pytestmark = pytest.mark.e2e

COMMON_JS = Path(__file__).resolve().parents[2] / "Main" / "static" / "JS" / "Common.js"
ORIGIN = "https://systema.test"
RESPONSES = {
    "/ok": {"status": 200, "content_type": "application/json", "body": '{"value": 1}'},
    "/empty": {"status": 204},
    "/error": {"status": 400, "content_type": "application/json", "body": '{"error": "bad"}'},
    "/nested": {
        "status": 409,
        "content_type": "application/json",
        "body": '{"error": {"message": "conflict"}}',
    },
    "/login": {"status": 200, "content_type": "text/html", "body": "<html>login</html>"},
}


def test_common_helpers():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()

        def serve(route):
            path = route.request.url.removeprefix(ORIGIN)
            route.fulfill(**RESPONSES.get(path, {"body": "<html></html>"}))

        page.route(f"{ORIGIN}/**", serve)
        page.goto(f"{ORIGIN}/")
        page.add_script_tag(content=COMMON_JS.read_text(encoding="utf-8"))

        formatted = page.evaluate(
            """() => [
                Systema.yen(1234567), Systema.yen('0'), Systema.yen(null), Systema.yen('', '不明'),
                Systema.yen('abc'), Systema.dateTime('', '未取得'), Systema.shortDateTime('bad'),
            ]"""
        )
        text = page.evaluate("Systema.element('p', 'a', '<b>x</b>').outerHTML")
        results = page.evaluate(
            """async () => Promise.all(['/ok', '/empty', '/error', '/nested', '/login'].map(
                url => Systema.requestJson(url).then(body => body, error => error.message)))"""
        )
        browser.close()

    assert formatted == ["1,234,567円", "0円", "—", "不明", "—", "未取得", "-"]
    assert text == '<p class="a">&lt;b&gt;x&lt;/b&gt;</p>'
    assert results[:4] == [{"value": 1}, {}, "bad", "conflict"]
    assert "ログイン状態を確認してください" in results[4]
