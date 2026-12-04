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
