import pytest

from Main.domain.comparable_market import comparable_market, item_total

pytestmark = pytest.mark.unit


def _sale(price, *, category="console", condition="used", fee=None):
    return {"price": price, "categoryId": category, "condition": condition, "shippingFee": fee}


def test_other_categories_do_not_move_the_median():
    sales = [_sale(50000)] * 5 + [_sale(2000, category="game")] * 20

    console = comparable_market(_sale(40000), sales)
    game = comparable_market(_sale(1500, category="game"), sales)

    assert (console.median, console.count, console.basis) == (50000, 5, "category_condition")
    assert (game.median, game.count) == (2000, 20)


def test_same_condition_is_preferred_then_mixed_and_junk_is_excluded():
    sales = (
        [_sale(60000, condition="new")] * 5
        + [_sale(40000)] * 4
        + [_sale(100, condition="junk")] * 9
    )

    assert comparable_market(_sale(1, condition="new"), sales).median == 60000
    mixed = comparable_market(_sale(1), sales)
    assert (mixed.median, mixed.count, mixed.basis) == (60000, 9, "category")
    assert "状態混在" in mixed.label


def test_missing_category_sales_do_not_fall_back_to_other_products():
    market = comparable_market(_sale(1, category="rare"), [_sale(50000)] * 10)
    assert (market.median, market.count) == (0, 0)


@pytest.mark.parametrize("item_category,sale_category", [("", "console"), ("console", "")])
def test_unknown_category_uses_the_whole_result(item_category, sale_category):
    market = comparable_market(
        _sale(1, category=item_category), [_sale(50000, category=sale_category)] * 5
    )
    assert (market.median, market.basis) == (50000, "all_condition")


def test_totals_include_known_shipping_on_both_sides():
    assert item_total(_sale(1000, fee=700)) == 1700
    assert item_total({"currentPrice": 1000, "shippingFee": None}) == 1000
    assert comparable_market(_sale(1), [_sale(1000, fee=500)] * 5).median == 1500
