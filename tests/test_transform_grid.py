"""Regression checks for the published H3 preview values."""

import pandas as pd

from ogw.transform.grid import comparison_summary, site_csv, site_json, to_grid


def test_tied_maximum_preserves_study_limit_and_winner():
    """A capped result at the maximum retains the lower bound in either order."""
    shapes = pd.DataFrame(
        {
            "h3": ["example", "example"],
            "utility": ["aep", "firstenergy"],
            "value": [7.5, 7.5],
            "status": ["positive", "positive"],
            "at_study_limit": [True, False],
        }
    )
    for rows in (shapes, shapes.iloc[::-1]):
        cell = to_grid(rows).iloc[0]
        assert cell["status"] == "at_least"
        assert cell["value_utility"] == "aep"
        assert cell["utility"] == "aep+firstenergy"


def test_export_preserves_small_positives_and_scenario_provenance():
    """The public-facing schema keeps tiny positives and the source by scenario."""
    cell = "882a95ba15fffff"
    grid = pd.DataFrame(
        {
            "h3": [cell, cell],
            "kind": ["load", "generation"],
            "utility": ["aes", "firstenergy"],
            "value_utility": ["aes", "firstenergy"],
            "max_mw": [0.0001, 0.0],
            "status": ["value", "value"],
            "n_shapes": [1, 1],
        }
    )
    payload = site_json(grid, {})
    assert payload["load_mw"] == [0.0001]
    assert payload["gen_mw"] == [0.0]
    assert payload["load_value_utility"] == ["aes"]
    assert payload["gen_value_utility"] == ["firstenergy"]
    assert payload["meta"]["utilities"] == ["aes+firstenergy"]
    assert site_csv(grid).iloc[0]["load_mw"] == 0.0001
    assert site_csv(grid).iloc[0]["gen_value_utility"] == "firstenergy"


def test_no_value_reasons_survive_when_consistent():
    """Unstudied and suspected-placeholder cells retain distinct statuses."""
    shapes = pd.DataFrame(
        {
            "h3": ["one", "two", "three", "three"],
            "utility": ["aes", "firstenergy", "aes", "firstenergy"],
            "value": [None] * 4,
            "status": ["not_analyzed", "missing_result", "not_analyzed", "missing_result"],
            "at_study_limit": [False] * 4,
        }
    )
    assert to_grid(shapes).set_index("h3")["status"].to_dict() == {
        "one": "not_analyzed",
        "two": "missing_result",
        "three": "no_data",
    }


def test_limit_comes_from_the_top_value():
    """The cell's limiting factor is the one behind its published value."""
    shapes = pd.DataFrame(
        {
            "h3": ["one", "one"],
            "utility": ["aep", "aep"],
            "value": [1.0, 3.0],
            "status": ["positive", "positive"],
            "at_study_limit": [False, False],
            "limit": ["Abnormal Voltages", "Thermal Loading"],
        }
    )
    load = to_grid(shapes).assign(kind="load")
    assert load.iloc[0]["limit"] == "Thermal Loading"
    gen = to_grid(shapes.assign(limit=None)).assign(kind="generation")
    payload = site_json(pd.concat([load, gen]), {})
    assert payload["meta"]["limits"] == ["Thermal Loading"]
    assert payload["load_limit"] == [0]
    assert payload["gen_limit"] == [None]


def test_comparisons_keep_zeros_ceilings_and_missing_results_out_of_the_histogram():
    """Only positive exact estimates count toward the histogram bins."""
    grid = pd.DataFrame(
        {
            "kind": ["load"] * 8,
            "status": ["value"] * 4 + ["at_least", "not_analyzed", "missing_result", "no_data"],
            "max_mw": [0, 0.001, 1, 25, 7.5, None, None, None],
        }
    )
    sources = {"aep": {"load": {"snapshot_id": "2026-11-30T184532Z"}}}
    summary = comparison_summary({"aep": grid}, sources)
    result = summary["scenarios"]["load"]["aep"]
    assert summary["snapshot_dates"] == ["2026-11-30"]
    assert result["counts"] == {
        "positive": 3,
        "zero": 1,
        "at_least": 1,
        "no_data": 1,
        "not_analyzed": 1,
        "missing_result": 1,
    }
    assert result["ceilings"] == [[7.5, 1]]
    # 0.001 in [0, 0.25), 1 in [1, 2), 25 in the overflow bin
    assert result["histogram"] == [1, 0, 0, 1] + [0] * 8 + [1]
    assert summary["histogram_edges_mw"][-1] == summary["histogram_limit_mw"] == 25
