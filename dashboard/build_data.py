"""Turn the tracker’s three verified replay CSVs into a portable dashboard dataset."""

import argparse
import csv
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "outputs"
# Captured from the tracker’s log for these three sample runs.
WINDOWS = (
    ("2026-11-16", "2026-11-22", "16–22 Nov", 111, 27),
    ("2026-11-23", "2026-11-29", "23–29 Nov", 68, 24),
    ("2026-11-30", "2026-12-03", "30 Nov–3 Dec", 61, 6),
)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def build(source):
    windows = []
    notices = []
    for start, end, label, screened, open_count in WINDOWS:
        suffix = f"{start}_to_{end}.csv"
        tenders = read_csv(source / f"tenders_{suffix}")
        totals = read_csv(source / f"countries_{suffix}")
        matches = sum(int(item["new_notices"]) + int(item["updated_notices"]) for item in totals)
        if matches != len(tenders) or not 0 <= matches <= open_count <= screened:
            raise ValueError(f"Inconsistent results for {label}")
        windows.append(dict(id=start, end=end, label=label, screened=screened, open=open_count, matches=matches))
        notices.extend(dict(item, window=start) for item in tenders)
    return dict(
        captured="2026-12-03", windows=windows, notices=notices,
        countries=[item["country"] for item in totals],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path(__file__).with_name("data.js"))
    args = parser.parse_args()
    data = json.dumps(build(SOURCE), ensure_ascii=False, indent=2)
    args.output.write_text(f"window.tenderSnapshot = {data};\n", encoding="utf-8")
