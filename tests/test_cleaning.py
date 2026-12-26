import pytest

from src.cleaning import LAUNCH_TIME, clean_orders


@pytest.fixture(scope="module")
def result():
    return clean_orders()


def test_order_ids_are_unique(result):
    assert result.orders["order_id"].is_unique


def test_only_four_canonical_cities(result):
    assert set(result.orders["city"]) == {
        "Bengaluru",
        "Mumbai",
        "Gurugram",
        "Hyderabad",
    }


def test_no_test_orders_remain(result):
    assert not result.orders["is_test"].any()


def test_only_delivered_orders_remain(result):
    assert set(result.orders["status"]) == {"DELIVERED"}


def test_ist_timestamps_are_present(result):
    assert result.orders["created_at_ist"].notna().all()
    assert str(result.orders["created_at_ist"].dtype).endswith("Asia/Kolkata]")


def test_no_night_orders_before_launch(result):
    orders = result.orders
    night = orders["created_at_ist"].dt.hour.lt(4)
    assert not (night & orders["created_at_ist"].lt(LAUNCH_TIME)).any()


def test_night_orders_are_at_night_enabled_stores(result):
    orders = result.orders
    night = orders["created_at_ist"].dt.hour.lt(4)
    assert not (night & ~orders["store_night_enabled"]).any()


def test_row_counts_reconcile(result):
    audit = result.audit
    removed = (
        audit["duplicate_rows_removed"]
        + audit["test_rows_removed"]
        + audit["refund_rows_linked"]
        + audit["non_delivered_rows_removed"]
    )
    assert audit["raw_rows"] == len(result.orders) + removed
    assert audit["final_delivered_rows"] == len(result.orders)


def test_refunds_are_linked_as_positive_amounts(result):
    assert result.audit["refund_orphan_rows"] == 0
    assert result.audit["refund_rows_linked"] > 0
    assert result.orders["refund_amount"].ge(0).all()


def test_night_delivery_count_is_recorded(result):
    night = result.orders["created_at_ist"].dt.hour.lt(4)
    since_launch = result.orders["created_at_ist"].ge(LAUNCH_TIME)
    assert int((night & since_launch).sum()) == result.audit["night_delivered_since_launch"]
