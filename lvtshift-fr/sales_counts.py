"""Usable DVF sales of houses and flats per commune, read from the run logs, for the site's
"few sales" warning (site/src/lib/fewSales.ts).

run_commune.py prints the count of usable sales but does not export it. This
script collects it: one log per commune, named <commune_key>.log. Only the
number of sales is written, never a sale.

    python sales_counts.py output/logs output/2026-12-23-cost-trial/logs
"""
import argparse
import json
import re
from pathlib import Path

DATA = "site/public/data"
OUT = "site/src/lib/salesCounts.json"
LINE = re.compile(r"\] \d+ parcels, (\d+) usable DVF sales")


def published_communes(data_dir: str = DATA) -> list[str]:
    """Every commune with published results, alone or inside a territory."""
    keys: set[str] = set()
    index = json.loads((Path(data_dir) / "index.json").read_text(encoding="utf-8"))
    for entry in index["communes"]:
        payload = json.loads(
            (Path(data_dir) / f"{entry['commune_key']}.json").read_text(encoding="utf-8"))
        members = payload.get("members")
        keys |= {m["commune_key"] for m in members} if members else {payload["commune_key"]}
    return sorted(keys)


def count_in_log(text: str) -> int | None:
    """The usable-sales count of the last run in a log, or None."""
    found = LINE.findall(text)
    return int(found[-1]) if found else None


def collect(log_dirs: list[str], keys: list[str]) -> dict[str, int]:
    """Counts by commune; a later folder wins. Raises if a commune has none:
    a missing count would silently hide a warning."""
    counts: dict[str, int] = {}
    for d in log_dirs:
        for key in keys:
            log = Path(d) / f"{key}.log"
            if log.exists():
                n = count_in_log(log.read_text(encoding="utf-8", errors="replace"))
                if n is not None:
                    counts[key] = n
                else:
                    print(f"warning: no count in {log}, keeping {counts.get(key)}")
    missing = [k for k in keys if k not in counts]
    if missing:
        raise SystemExit(f"no usable-sales count for: {', '.join(missing)}")
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("log_dirs", nargs="+", help="run log folders, oldest first")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    counts = collect(a.log_dirs, published_communes())
    Path(a.out).write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
    print(f"{len(counts)} communes -> {a.out}; fewest: "
          f"{sorted(counts.items(), key=lambda kv: kv[1])[:3]}")
