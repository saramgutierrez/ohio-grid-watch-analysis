"""Archive the derived Ohio Grid Watch grids for the public release."""

import argparse
import csv
import json
from io import StringIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

GRID = "hca_h3_r8"
UTILITIES = ("aep", "aes", "duke", "firstenergy")
GRID_FILES = (f"{GRID}.json", *(f"{GRID}_{utility}.json" for utility in UTILITIES))
SUMMARY = f"{GRID}_summary.json"
TABLE = f"{GRID}.csv"
FILES = (*GRID_FILES, SUMMARY, TABLE)
SCENARIOS = {"load": "load", "gen": "generation"}
FIELD_NAMES = (
    "h3",
    "lat",
    "lon",
    "utility",
    "load_mw",
    "load_status",
    "gen_mw",
    "gen_status",
    "load_value_utility",
    "gen_value_utility",
    "load_shapes",
    "gen_shapes",
)


def verify_capacity(contents):
    """Reconcile all grid files and the download against their scenario summaries."""
    summary = json.loads(contents[SUMMARY])
    if summary["h3_resolution"] != 8 or set(summary["sources"]) != set(UTILITIES):
        raise ValueError("Expected an H3 resolution 8 grid for all four utilities")
    combined = json.loads(contents[GRID_FILES[0]])
    statewide = set(combined["h3"])
    if not statewide or len(statewide) != len(combined["h3"]):
        raise ValueError("The statewide grid must have one record per hexagon")
    union = set()
    for utility in UTILITIES:
        grid = json.loads(contents[f"{GRID}_{utility}.json"])
        cells = set(grid["h3"])
        if len(cells) != len(grid["h3"]) or grid["meta"]["utilities"] != [utility]:
            raise ValueError(f"{utility}: incorrect grid coverage or attribution")
        union.update(cells)
        for prefix, kind in SCENARIOS.items():
            codes = grid[f"{prefix}_status"]
            counts = {}
            for code in codes:
                if code is not None:
                    status = grid["meta"]["status_codes"][str(code)]
                    counts[status] = counts.get(status, 0) + 1
            if counts != summary["sources"][utility][kind]["cells"]:
                raise ValueError(f"{utility} {kind}: grid does not match the snapshot summary")
    if statewide != union:
        raise ValueError("The statewide grid differs from the union of the utility grids")

    reader = csv.DictReader(StringIO(contents[TABLE].decode("utf-8")))
    if tuple(reader.fieldnames or ()) != FIELD_NAMES:
        raise ValueError("Unexpected capacity CSV columns")
    rows = {row["h3"]: row for row in reader}
    if reader.line_num != len(rows) + 1 or set(rows) != statewide:
        raise ValueError("The CSV must contain one row per statewide hexagon")
    codes = combined["meta"]["status_codes"]
    for index, cell in enumerate(combined["h3"]):
        row = rows[cell]
        utility = combined["meta"]["utilities"][combined["utility"][index]]
        if row["utility"] != utility:
            raise ValueError(f"{cell}: CSV and map utility differ")
        for prefix in SCENARIOS:
            value = combined[f"{prefix}_mw"][index]
            code = combined[f"{prefix}_status"][index]
            winner = combined[f"{prefix}_value_utility"][index]
            csv_value = row[f"{prefix}_mw"]
            if (
                (float(csv_value) if csv_value else None) != value
                or row[f"{prefix}_status"] != codes.get(str(code), "")
                or row[f"{prefix}_value_utility"] != (winner or "")
            ):
                raise ValueError(f"{cell} {prefix}: CSV and map results differ")


def main():
    """Read the local derived files and write a reproducible ZIP."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    contents = {name: (args.source / name).read_bytes() for name in FILES}
    verify_capacity(contents)
    with ZipFile(args.archive, "x") as archive:
        for name, data in contents.items():
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=9)
    print(f"Exported the verified four-utility grid to {args.archive}")


if __name__ == "__main__":
    main()
