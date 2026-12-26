import json

import pytest

from src.unit_economics import REPORT_PATH, RAW_DIR, build_economics, write_report


@pytest.fixture(scope="module")
def result():
    return build_economics()


def test_full_store_night_cost_reconciles(result):
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    expected_total = (
        result.audit["night_enabled_stores"]
        * result.audit["calendar_nights"]
        * cost_sheet["night_store_cost_per_store_per_night_inr"]
    )
    assert result.audit["total_night_store_cost"] == expected_total
    assert (
        result.audit["allocated_store_cost"] + result.audit["empty_store_night_cost"]
        == expected_total
    )
    if result.audit["empty_store_nights"] == 0:
        assert result.audit["allocated_store_cost"] == expected_total


def test_prelaunch_night_orders_have_no_store_cost(result):
    prelaunch_night = result.orders.loc[
        ~result.orders["since_launch"] & result.orders["is_night"]
    ]
    assert prelaunch_night["night_store_cost_share"].eq(0).all()


def test_three_order_examples_recalculate_from_cost_sheet(result):
    margin_rate = result.cost_sheet["gross_margin_on_goods"]
    packaging = result.cost_sheet["packaging_cost_per_order"]
    for row in result.samples.itertuples(index=False):
        expected_before_refunds = (
            margin_rate * (row.gmv - row.discount)
            + row.delivery_fee
            - row.rider_cost
            - packaging
            - row.night_store_cost_share
        )
        assert row.margin_before_refunds == pytest.approx(expected_before_refunds)
        assert row.margin_after_refunds == pytest.approx(
            expected_before_refunds - row.refund_amount
        )


def test_report_includes_pre_store_margin_and_break_even(result):
    write_report(result)
    report = REPORT_PATH.read_text(encoding="utf-8")
    assert "Night margin before store cost and break-even" in report
    assert "Average night contribution before the fixed store cost" in report
    assert "whole orders to break even" in report
