from types import SimpleNamespace

import pytest

from wdp.run_all import STEPS, Step, main, run, select


def test_steps_have_unique_names_and_the_dependency_order_the_pipeline_needs():
    names = [s.name for s in STEPS]
    assert len(names) == len(set(names))
    order = {n: i for i, n in enumerate(names)}
    # each step needs the one before it to have run
    for before, after in [("ingest-eccc", "clean-data"), ("station-coverage", "check-stations"), ("station-coverage", "station-quality"), ("clean-data", "dbt"),
                          ("dbt", "zone-stations"), ("station-quality", "zone-stations"), ("zone-stations", "check-seed"),
                          ("check-seed", "dbt-zone-a"), ("dbt-zone-a", "station-compare"), ("dbt-zone-b", "station-compare"),
                          ("dbt", "compare"), ("compare", "clock-compare"), ("clock-compare", "errors"), ("level-shift", "level-shift-oos"), ("dbt", "rolling-origin"), ("rolling-origin", "rolling-no-shift"), ("rolling-no-shift", "rolling-intervals"), ("rolling-intervals", "retrain-window"), ("retrain-window", "manifest"), ("manifest", "check-readme")]:
        assert order[before] < order[after], f"{before} must come before {after}"


def test_skip_network_removes_only_the_download_steps():
    kept = {s.name for s in select(STEPS, skip_network=True)}
    assert {"ingest-eccc", "ingest-ieso", "station-coverage"}.isdisjoint(kept)
    assert "clean-data" in kept and len(kept) == len(STEPS) - 3


def test_only_accepts_step_and_group_names_and_keeps_pipeline_order():
    chosen = [s.name for s in select(STEPS, only=["crosscheck", "analysis"])]
    assert chosen[0] == "crosscheck" and chosen[1:] == ["baseline", "compare", "clock-compare", "errors", "level-shift", "level-shift-oos",
                                                         "raw-vs-clean", "station-compare", "rolling-origin", "rolling-no-shift", "rolling-intervals", "retrain-window"]


def test_start_at_a_step_and_unknown_names_are_errors():
    assert select(STEPS, start="dbt-zone-a")[0].name == "dbt-zone-a"
    with pytest.raises(ValueError):
        select(STEPS, only=["nope"])
    with pytest.raises(ValueError):
        select(STEPS, start="nope")
    with pytest.raises(ValueError):
        select(STEPS, only=["profile"], start="dbt")   # dbt is not in the selection


def test_run_stops_at_the_first_failure_and_returns_its_exit_code():
    seen = []

    def fake(cmd, cwd):
        seen.append(cmd[0])
        return SimpleNamespace(returncode=3 if cmd[0] == "b" else 0)

    steps = [Step("a", ("a",), "x"), Step("b", ("b",), "x"), Step("c", ("c",), "x")]
    lines = []
    assert run(steps, runner=fake, out=lines.append) == 3
    assert seen == ["a", "b"]                         # c never ran
    assert any("STOPPED at 'b'" in line for line in lines)


def test_dry_run_runs_nothing_and_succeeds():
    def boom(cmd, cwd):
        raise AssertionError("must not run")
    assert run(list(STEPS), runner=boom, dry_run=True, out=lambda _: None) == 0


def test_cli_list_dry_run_and_bad_name(capsys):
    assert main(["--list"]) == 0 and "clean-data" in capsys.readouterr().out
    assert main(["--skip-network", "--dry-run"]) == 0
    assert main(["--only", "nope"]) == 2


def test_check_seed_compares_with_the_last_commit_not_the_index():
    cmd = next(s.cmd for s in STEPS if s.name == "check-seed")
    # `git diff <file>` compares with the index, so a staged change would pass; HEAD makes it a real check
    assert cmd[:4] == ("git", "diff", "--exit-code", "HEAD") and cmd[4] == "--" and cmd[5].endswith("zone_station_weights.csv")
