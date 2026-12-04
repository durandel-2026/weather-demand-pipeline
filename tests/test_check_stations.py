from wdp.check_stations import station_list_diff


def row(cid, eligible="True", keeper="True"):
    return {"climate_id": cid, "eligible": eligible, "site_keeper": keeper}


def test_matching_lists_have_no_difference():
    assert station_list_diff(["A", "B"], [row("A"), row("B"), row("C", eligible="False")]) == \
        {"only_in_config": [], "only_in_coverage": []}


def test_reports_both_directions_and_ignores_ineligible_or_duplicate_site_rows():
    rows = [row("A"), row("B", keeper="False"), row("C", eligible="False"), row("D")]
    assert station_list_diff(["A", "X"], rows) == {"only_in_config": ["X"], "only_in_coverage": ["D"]}
