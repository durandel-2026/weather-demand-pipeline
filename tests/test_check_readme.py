import json

import pytest

from wdp import config
from wdp.check_readme import expected, missing

RESULTS, MANIFEST, README = (config.DATA / "model_results.json", config.DATA / "run_manifest.json", config.ROOT / "README.md")
needs_results = pytest.mark.skipif(not (RESULTS.exists() and MANIFEST.exists()), reason="needs the results files from a pipeline run")


def test_missing_reports_only_what_the_readme_lacks():
    items = [("a", "| 1,836 |"), ("b", "| 9,999 |")]
    assert missing("a table | 1,836 | row", items) == [("b", "| 9,999 |")]


@needs_results
def test_the_readme_has_every_figure_in_the_latest_results_and_a_changed_figure_is_caught():
    r, m = json.loads(RESULTS.read_text(encoding="utf-8")), json.loads(MANIFEST.read_text(encoding="utf-8"))
    readme = README.read_text(encoding="utf-8")
    items = expected(r, m)
    assert len(items) > 50 and missing(readme, items) == []
    r["calendar_baseline"]["rmse_mw"] += 100          # a result that moved
    changed = missing(readme, expected(r, m))
    assert changed and changed[0][0].startswith("results row calendar_baseline")


def test_signed_numbers_are_written_the_way_the_readme_writes_them():
    from wdp.check_readme import sg
    assert sg(0.164, 3) == "+0.164" and sg(-0.012, 3) == "-0.012" and sg(119.66, 1) == "+119.7"


@needs_results
def test_a_negative_gain_gives_a_minus_sign_never_plus_minus():
    r, m = json.loads(RESULTS.read_text(encoding="utf-8")), json.loads(MANIFEST.read_text(encoding="utf-8"))
    r["rolling_origin"]["yearly"][0]["r2_gain"] = -0.012
    texts = [t for _, t in expected(r, m)]
    assert any("| -0.012 |" in t for t in texts) and not any("+-" in t for t in texts)


@needs_results
def test_a_stale_figure_is_caught_even_when_the_number_appears_elsewhere_in_the_readme():
    r, m = json.loads(RESULTS.read_text(encoding="utf-8")), json.loads(MANIFEST.read_text(encoding="utf-8"))
    readme = README.read_text(encoding="utf-8")
    assert "(+0.339) and cuts RMSE" in readme and "+0.339" in readme
    stale = readme.replace("(+0.339) and cuts RMSE", "(+0.340) and cuts RMSE")   # one sentence stale
    labels = [label for label, _ in missing(stale, expected(r, m))]
    assert labels == ["weather gain"]
