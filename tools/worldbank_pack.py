#!/usr/bin/env python3
"""Pack recorded World Bank API answers into data/worldbank/, the folder the public website is built from.

1. Load the statistics with the answers saved (needs network access to api.worldbank.org):

       cd backend
       python -m app.cli load-worldbank --countries all --from-year 2000 --contact you@example.org --snapshot-dir /tmp/wb-snapshots
       # if api.worldbank.org is failing, the figures can come from the World Bank's Data360 service instead (series descriptions still
       # need the v2 API's indicator records); add --api data360, and --only CODE,CODE to load just some series

2. Pack them (checks every file; keeps the newest recording of each series; writes compressed copies and MANIFEST.json):

       python tools/worldbank_pack.py /tmp/wb-snapshots

3. Commit data/worldbank/. `tools/export_static.py` loads it through the normal loader code (backend/app/worldbank_replay.py), so
   every number on the website is one the World Bank returned on the recorded date, with its series code, unit, definition and link.

Nothing is typed in by hand and nothing is estimated. The files are not edited after packing: the manifest holds a SHA-256 for each.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app import worldbank  # noqa: E402
from app.worldbank_replay import MANIFEST_NAME  # noqa: E402

NAME = re.compile(r"^(countries|[A-Z][A-Z0-9]*(?:\.[A-Z0-9]+)+)-(\d{4}-\d{2}-\d{2})\.json$")
OUT = ROOT / "data" / "worldbank"


def newest_recordings(folder: Path) -> dict[str, tuple[str, Path]]:
    found: dict[str, tuple[str, Path]] = {}
    for path in sorted(folder.iterdir()):
        match = NAME.match(path.name)
        if match and (match.group(1) not in found or match.group(2) > found[match.group(1)][0]):
            found[match.group(1)] = (match.group(2), path)
    return found


def check(code: str, payloads) -> int:
    """Raise if a recording is not what the loader expects. Returns the earliest year it holds."""
    if code == "countries":
        if not isinstance(payloads, list) or not payloads:
            raise ValueError("empty recording")
        for payload in payloads:
            worldbank.split_payload(payload)
        return 9999
    if isinstance(payloads, dict):                                   # a series read from Data360
        if payloads.get("format") != "data360" or not {"indicator_meta", "data360_metadata", "data360_pages"} <= set(payloads):
            raise ValueError("not a Data360 recording")
        described = worldbank.parse_data360_meta(payloads["data360_metadata"], code)
        if payloads["indicator_meta"] is None:                       # the v2 API did not answer: Data360 must describe the series
            described.as_indicator_meta(code)
        else:
            worldbank.parse_indicator_meta(payloads["indicator_meta"], code)
        years = [o.year for o in worldbank.parse_data360_rows(payloads["data360_pages"])]
        if not years:
            raise ValueError("the recording holds no figures")
        return min(years)
    if not isinstance(payloads, list) or not payloads:
        raise ValueError("empty recording")
    earliest = 9999
    for index, payload in enumerate(payloads):
        _, rows = worldbank.split_payload(payload)
        if index == 0:
            worldbank.parse_indicator_meta(payload, code)
        else:
            for row in rows:
                if isinstance(row, dict) and str(row.get("date", "")).isdigit():
                    earliest = min(earliest, int(row["date"]))
    return earliest


def pack(source: Path, out: Path = OUT) -> dict:
    recordings = newest_recordings(source)
    if "countries" not in recordings:
        raise SystemExit("There is no countries-DATE.json recording (region and income group); run the load again.")
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("*.json.gz")) + list(out.glob(MANIFEST_NAME)):
        old.unlink()
    files, from_years = {}, set()
    for code, (date, path) in sorted(recordings.items()):
        payloads = json.loads(path.read_text(encoding="utf-8"))
        earliest = check(code, payloads)
        if code != "countries":
            from_years.add(earliest)
        packed = gzip.compress(json.dumps(payloads, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0)
        name = f"{code}-{date}.json.gz"
        (out / name).write_bytes(packed)
        files[name] = {"sha256": hashlib.sha256(packed).hexdigest(), "bytes": len(packed), "code": code, "retrieved": date,
                       "api": "data360" if isinstance(payloads, dict) else "v2"} if code != "countries" else {
            "sha256": hashlib.sha256(packed).hexdigest(), "bytes": len(packed), "code": code, "retrieved": date}
    if not from_years or min(from_years) < 1900:
        raise SystemExit("The recordings hold no figures.")
    manifest = {
        "about": "Raw answers of the World Bank Indicators API, compressed, exactly as returned (see tools/worldbank_pack.py). "
                 "backend/app/worldbank_replay.py loads them through the normal loader code; nothing here is edited by hand.",
        "source": worldbank.DEFAULT_BASE_URL,
        "packed_on": dt.date.today().isoformat(),
        "from_year": min(from_years),                       # the earliest year any series holds; the replay keeps everything from there
        "countries_retrieved": recordings["countries"][0],
        "files": files,
    }
    (out / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("snapshots", type=Path, help="the folder given to load-worldbank --snapshot-dir")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    manifest = pack(args.snapshots, args.out)
    total = sum(f["bytes"] for f in manifest["files"].values())
    print(f"Packed {len(manifest['files']) - 1} series and the country list into {args.out} ({total // 1024} KB), first year {manifest['from_year']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
