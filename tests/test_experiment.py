import numpy as np
import pytest

from src.experiment import analyze_experiment, build_report


@pytest.fixture(scope="module")
def result():
    return analyze_experiment()


def test_experiment_keeps_all_assigned_users_including_zero_order_users(result):
    assert len(result.users) == result.audit["assigned_users"]
    assert result.users["customer_id"].is_unique
    assert result.users["post_orders"].eq(0).any()
    assert result.users["night_orders"].eq(0).any()


def test_both_store_cost_allocations_reconcile(result):
    assert np.isclose(
        result.store_costs["proportional_store_cost"].sum(),
        result.audit["night_store_cost"],
    )
    assert np.isclose(
        result.store_costs["equal_50_50_store_cost"].sum(),
        result.audit["night_store_cost"],
    )


def test_night_delivery_fees_match_assignment(result):
    assert result.fees["mismatches"].sum() == 0
    observed = result.fees.set_index("experiment_group")["observed_fees"]
    assert observed["free_delivery"] == "₹0.00"
    assert observed["control"] == "₹25.00"


def test_total_margin_metrics_have_customer_level_intervals(result):
    primary = result.metrics.loc[
        result.metrics["metric"].str.contains(
            "Total contribution margin per assigned user, proportional cost"
        )
    ]
    assert len(primary) == 2
    assert primary["ci_low"].notna().all()
    assert primary["ci_high"].notna().all()
    assert (primary["ci_low"] < primary["ci_high"]).all()


def test_weekly_novelty_intervals_are_present(result):
    assert not result.weekly.empty
    assert result.weekly["lift_ci_low_pct"].notna().all()
    assert result.weekly["lift_ci_high_pct"].notna().all()
    assert result.weekly["lift_ci_low_pct"].le(
        result.weekly["lift_ci_high_pct"]
    ).all()
    report = build_report(result)
    assert "fell from about 36.6% to 0%, verified from the data" in report
