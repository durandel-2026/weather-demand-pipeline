import pytest

from wdp.ingest_eccc import check_complete, fetch_year


def test_an_empty_answer_is_refused_even_if_the_api_does_not_say_how_many():
    with pytest.raises(RuntimeError, match="got 0 rows"):
        check_complete("6158355", 2024, 0, None)
    with pytest.raises(RuntimeError):
        check_complete("6158355", 2024, 0, 0)


def test_a_short_answer_is_refused_and_a_complete_one_passes():
    with pytest.raises(RuntimeError, match="reports 8777"):
        check_complete("6158355", 2024, 5000, 8777)
    check_complete("6158355", 2024, 8777, 8777)
    check_complete("6158355", 2024, 8777, None)      # API sent no count: only emptiness can be checked


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, bodies):
        self.bodies = list(bodies)

    def get(self, *a, **k):
        return FakeResponse(self.bodies.pop(0))


def test_fetch_year_reads_every_page_and_checks_the_total():
    pages = [{"numberMatched": 3, "features": [1, 2]}, {"numberMatched": 3, "features": [3]}]
    assert fetch_year(FakeSession(pages), "X", 2024, limit=2) == [1, 2, 3]


def test_fetch_year_raises_when_the_api_returns_nothing_or_stops_early():
    with pytest.raises(RuntimeError):
        fetch_year(FakeSession([{"numberMatched": 8000, "features": []}]), "X", 2024, limit=2)
    with pytest.raises(RuntimeError):
        fetch_year(FakeSession([{"numberMatched": 5, "features": [1, 2]}, {"numberMatched": 5, "features": [3]}]), "X", 2024, limit=2)
