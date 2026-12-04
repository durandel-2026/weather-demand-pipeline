import hashlib

import pytest

pl = pytest.importorskip("polars")

from wdp.manifest import describe_files, parquet_rows, sha256_of  # noqa: E402


def test_sha256_matches_hashlib_and_changes_with_content(tmp_path):
    f = tmp_path / "a.csv"
    f.write_bytes(b"hello")
    assert sha256_of(f) == hashlib.sha256(b"hello").hexdigest()
    f.write_bytes(b"hello!")
    assert sha256_of(f) != hashlib.sha256(b"hello").hexdigest()


def test_describe_files_gives_relative_path_size_and_hash(tmp_path):
    (tmp_path / "eccc").mkdir()
    f = tmp_path / "eccc" / "x.json"
    f.write_bytes(b"{}")
    assert describe_files([f], tmp_path) == [{"file": "eccc/x.json", "bytes": 2,
                                              "sha256": hashlib.sha256(b"{}").hexdigest()}]


def test_parquet_rows_counts_rows_and_returns_none_when_missing(tmp_path):
    p = tmp_path / "t.parquet"
    pl.DataFrame({"a": [1, 2, 3]}).write_parquet(p)
    assert parquet_rows(p) == 3
    assert parquet_rows(tmp_path / "nope.parquet") is None
