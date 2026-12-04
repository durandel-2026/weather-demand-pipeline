import pytest

pl = pytest.importorskip("polars")

from wdp.ci_fixture import build  # noqa: E402


def test_fixture_is_synthetic_complete_hourly_and_repeatable():
    w, d = build()
    assert w.height == d.height == 96_432                      # every hour of 2015-2025 in fixed EST
    assert set(w["station_name"]) == {"SYNTHETIC"} and set(w["source_file"]) == {"synthetic"}
    assert w["utc_ts"].n_unique() == w.height and w["utc_ts"].diff().drop_nulls().n_unique() == 1
    assert 5000 < d["ontario_demand_mw"].min() and d["ontario_demand_mw"].max() < 30000   # inside the rules
    assert -40 < w["temp_c"].min() and w["temp_c"].max() < 50
    w2, d2 = build()
    assert w.equals(w2) and d.equals(d2)
