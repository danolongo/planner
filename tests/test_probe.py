from collections import namedtuple

import psutil
import pytest

from planner.probe import price, repeated, summarise


def test_samples_are_summarised_in_nanoseconds():
    assert summarise("\n".join(map(str, range(1, 101))), "us") == {
        "mean": 50_500, "p50": 50_500, "p99": 99_010}


def test_few_samples_stay_within_the_range_observed():
    assert summarise("7", "ns") == {"mean": 7, "p50": 7, "p99": 7}
    assert summarise("1 2", "s")["p99"] <= 2e9


def test_a_summary_is_only_converted():
    assert summarise('{"mean": 0.5, "p50": 0.4, "p99": 2, "p99.9": 3}', "ms") == {
        "mean": 500_000, "p50": 400_000, "p99": 2_000_000, "p99.9": 3_000_000}


def test_a_recipe_that_prints_nothing_is_named(tmp_path):
    recipes = tmp_path / "units.toml"
    recipes.write_text('[read]\nunit = "ns"\nrun = "true"\n')
    with pytest.raises(ValueError, match="read"):
        price(recipes)


def test_recipes_run_after_setup_in_their_own_directory(tmp_path):
    recipes = tmp_path / "units.toml"
    recipes.write_text('setup = "echo 7 > seven"\n[read]\nunit = "ns"\nrun = "cat seven seven seven"\n')
    assert price(recipes)["prices"] == {"read": {"mean": 7, "p50": 7, "p99": 7, "spread": 1.0}}


def test_the_price_is_the_median_run_and_says_how_far_runs_were_apart():
    runs = [{"mean": m, "p50": m, "p99": 10 * m} for m in (10, 50, 12)]
    assert repeated(runs) == {"mean": 12, "p50": 12, "p99": 120, "spread": 5.0}


def test_a_failing_recipe_stops_the_probe(tmp_path):
    recipes = tmp_path / "units.toml"
    recipes.write_text('[read]\nunit = "ns"\nrun = "false | cat"\n')
    with pytest.raises(Exception):
        price(recipes)


def test_a_summary_missing_a_figure_names_the_recipe_and_the_figure(tmp_path):
    recipes = tmp_path / "units.toml"
    recipes.write_text("""[read]\nunit = "ns"\nrun = "echo '{\\"p50\\": 1}'"\n""")
    with pytest.raises(ValueError, match="'read' gave no mean, p99"):
        price(recipes)


def test_steal_is_absent_where_the_platform_has_no_figure_for_it(tmp_path, monkeypatch):
    monkeypatch.setattr(psutil, "cpu_times_percent", lambda: namedtuple("times", "user idle")(1.0, 99.0))
    recipes = tmp_path / "units.toml"
    recipes.write_text('[read]\nunit = "ns"\nrun = "echo 7"\n')
    assert price(recipes)["steal_percent"] is None
