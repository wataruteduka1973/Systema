import pytest

from Main.domain.buying_opportunity import evaluate_buying_opportunity


@pytest.mark.unit
@pytest.mark.parametrize(
    ("price", "median", "expected"),
    [
        (6000, 10000, "strong_buy"),
        (8000, 10000, "buy"),
        (9500, 10000, "consider"),
        (12000, 10000, "wait"),
    ],
)
def test_evaluate_buying_opportunity_price_thresholds(price, median, expected):
    result = evaluate_buying_opportunity(price, median)
    assert result["status"] == expected


@pytest.mark.unit
def test_junk_is_always_caution():
    result = evaluate_buying_opportunity(100, 10000, condition="junk")
    assert result["status"] == "caution"
    assert result["score"] == 0


@pytest.mark.unit
def test_ending_soon_adds_score_and_reason():
    result = evaluate_buying_opportunity(8000, 10000, remaining_seconds=1800)
    assert result["score"] == 80
    assert result["endingSoon"] is True
    assert "1時間以内" in result["reason"]


@pytest.mark.unit
def test_missing_market_data_is_insufficient():
    assert evaluate_buying_opportunity(1000, 0)["status"] == "insufficient"


DAY = 86400


@pytest.mark.unit
@pytest.mark.parametrize(
    ("price", "remaining", "fixed", "expected"),
    [
        (1, 3 * DAY, False, "undecided"),
        (1, 3 * DAY, None, "undecided"),  # Unknown sale type is treated as an auction.
        (9000, DAY + 1, False, "undecided"),
        (8000, DAY, False, "buy"),
        (4999, 7200, False, "undecided"),
        (5000, 7200, False, "buy"),  # It may still rise, so never the top label.
        (4999, 3600, False, "strong_buy"),
        (6000, 3 * DAY, True, "strong_buy"),
        (12000, 3 * DAY, False, "wait"),  # Bidding never makes it cheaper.
        (6000, float("inf"), False, "strong_buy"),
        (6000, None, False, "strong_buy"),
    ],
)
def test_auction_price_is_judged_only_once_it_has_formed(price, remaining, fixed, expected):
    result = evaluate_buying_opportunity(
        price, 10000, remaining_seconds=remaining, is_fixed_price=fixed
    )
    assert result["status"] == expected


@pytest.mark.unit
def test_undecided_ranks_between_consider_and_wait():
    undecided = evaluate_buying_opportunity(1, 10000, remaining_seconds=3 * DAY)["score"]
    assert evaluate_buying_opportunity(10000, 10000)["score"] > undecided
    assert undecided > evaluate_buying_opportunity(10001, 10000)["score"]


@pytest.mark.unit
def test_few_sales_never_produce_a_buy_signal():
    few = evaluate_buying_opportunity(5000, 10000, sales_count=4)
    assert (few["status"], few["score"]) == ("consider", 60)
    assert "4件と少ない" in few["reason"]
    assert evaluate_buying_opportunity(5000, 10000, sales_count=5)["status"] == "strong_buy"
    none = evaluate_buying_opportunity(5000, 0, sales_count=0)
    assert none["status"] == "insufficient"
    assert "条件の合う落札がなく" in none["reason"]
