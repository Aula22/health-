#!/usr/bin/env python3
"""Writes frontend/third-party-notices.txt: the license text of every package behind the vendored globe.

The browser downloads globe.gl as one bundled file, so the licenses of what is inside it travel with it.
This lists every package in globe.gl's dependency tree (the bundle contains the subset it needs).
Run after `npm install` in tools/ whenever the globe library or boundary data change.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = ROOT / "tools" / "node_modules"
OUT = ROOT / "frontend" / "third-party-notices.txt"
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING", "license", "license.md")

HEADER = """Third-party notices for Global Awareness
=======================================

The interactive globe is drawn by globe.gl (https://globe.gl, MIT) from the vendored bundle
vendor/globe.gl.min.js. That bundle is built from the packages listed below; each is reproduced with
the license text its authors published.

Country boundaries: Natural Earth (https://www.naturalearthdata.com), public domain, via the
world-atlas package (ISC) and topojson-client (ISC) used at build time by tools/build_globe_data.py.

Photographs shown in the intro are not covered here: each one carries its own credit and license,
displayed next to it and recorded in the database (see docs/MEDIA_POLICY.md).
"""


def packages(directory: Path):
    for entry in sorted(directory.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.name.startswith("@"):
            yield from packages(entry)
            continue
        manifest = entry / "package.json"
        if manifest.is_file():
            yield entry, json.loads(manifest.read_text(encoding="utf-8"))
            if (entry / "node_modules").is_dir():
                yield from packages(entry / "node_modules")


def declared_license(meta):
    value = meta.get("license") or meta.get("licenses")
    if isinstance(value, dict):
        return value.get("type", "unknown")
    if isinstance(value, list):
        return " / ".join(item.get("type", "?") for item in value)
    return value or "unknown"


def main():
    if not MODULES.is_dir():
        raise SystemExit("run `npm install` in tools/ first")
    sections = [HEADER]
    seen = set()
    for folder, meta in packages(MODULES):
        key = (meta["name"], meta["version"])
        if key in seen:
            continue
        seen.add(key)
        text = next((f.read_text(encoding="utf-8", errors="replace").strip() for n in LICENSE_NAMES if (f := folder / n).is_file()), None)
        title = f"{meta['name']} {meta['version']}  (license: {declared_license(meta)})"
        body = text if text else "No separate license file ships with this package; the license above is the one it declares."
        sections.append("-" * 78 + f"\n{title}\n" + "-" * 78 + f"\n{body}\n")
    OUT.write_text("\n".join(sections), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(seen)} packages, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
