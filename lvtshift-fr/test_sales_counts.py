import json
from pathlib import Path

import pytest

import sales_counts as sc

LOG = "=== X ===\n  [X] 986 parcels, 8 usable DVF sales, 74 grid cells\n"


def test_reads_the_last_run_of_a_log():
    assert sc.count_in_log(LOG) == 8
    assert sc.count_in_log(LOG + LOG.replace(" 8 ", " 9 ")) == 9
    assert sc.count_in_log("nothing here") is None


def test_later_folder_wins_and_a_missing_commune_fails(tmp_path):
    for d, n in (("a", 8), ("b", 12)):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x.log").write_text(LOG.replace(" 8 ", f" {n} "), encoding="utf-8")
    dirs = [str(tmp_path / "a"), str(tmp_path / "b")]
    assert sc.collect(dirs, ["x"]) == {"x": 12}
    with pytest.raises(SystemExit, match="y"):
        sc.collect(dirs, ["x", "y"])


def test_committed_file_covers_every_published_commune():
    here = Path(__file__).parent
    counts = json.loads((here / sc.OUT).read_text(encoding="utf-8"))
    assert sorted(counts) == sc.published_communes(here / sc.DATA)
    assert all(isinstance(n, int) and n > 0 for n in counts.values())
