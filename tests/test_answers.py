import pytest

import pandas as pd

from src.answers import (
    QUESTIONS,
    RAW_DIR,
    frames_match,
    pandas_answers,
    run_sql_answers,
)


@pytest.fixture(scope="module")
def answer_sets():
    return run_sql_answers(), pandas_answers()


def test_one_query_exists_for_each_business_question(answer_sets):
    sql_results, _ = answer_sets
    assert set(sql_results) == set(QUESTIONS)


def test_duckdb_answers_match_independent_pandas_results(answer_sets):
    sql_results, pandas_results = answer_sets
    assert set(sql_results) == set(pandas_results) == set(QUESTIONS)
    mismatches = [
        number
        for number in QUESTIONS
        if not frames_match(sql_results[number], pandas_results[number])
    ]
    assert mismatches == []


def test_experiment_denominators_include_all_assigned_users(answer_sets):
    sql_results, _ = answer_sets
    q12 = sql_results[12].iloc[0]
    assignments = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    expected_users = assignments.groupby("experiment_group").size()
    assert q12["free_delivery_assigned_users"] == expected_users["free_delivery"]
    assert q12["control_assigned_users"] == expected_users["control"]
