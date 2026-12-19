#!/usr/bin/env python3
"""Pack recorded World Bank API answers into data/worldbank/, the folder the public website is built from.

1. Load the statistics with the answers saved (needs network access to api.worldbank.org):

       cd backend
       python -m app.cli load-worldbank --countries all --from-year 2000 --contact you@example.org --snapshot-dir /tmp/wb-snapshots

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


def check(code: str, payloads: list) -> int:
    """Raise if a recording is not what the loader expects. Returns the earliest year it holds."""
    if not isinstance(payloads, list) or not payloads:
        raise ValueError("empty recording")
    earliest = 9999
    for index, payload in enumerate(payloads):
        _, rows = worldbank.split_payload(payload)
        if code != "countries" and index == 0:
            worldbank.parse_indicator_meta(payload, code)
        elif code != "countries":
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
        files[name] = {"sha256": hashlib.sha256(packed).hexdigest(), "bytes": len(packed), "code": code, "retrieved": date}
    if len(from_years) != 1:
        raise SystemExit(f"The recordings cover different first years: {sorted(from_years)}; load them with the same --from-year.")
    manifest = {
        "about": "Raw answers of the World Bank Indicators API, compressed, exactly as returned (see tools/worldbank_pack.py). "
                 "backend/app/worldbank_replay.py loads them through the normal loader code; nothing here is edited by hand.",
        "source": worldbank.DEFAULT_BASE_URL,
        "packed_on": dt.date.today().isoformat(),
        "from_year": from_years.pop(),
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
