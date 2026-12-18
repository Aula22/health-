#!/usr/bin/env python3
"""Builds frontend/data/countries-110m.geo.json and copies the globe library into frontend/vendor/.

Boundaries: Natural Earth (public domain) via the world-atlas npm package, 1:110m scale.
Each boundary is joined to our ISO 3166-1 country list by numeric code. Boundaries with no ISO code
(Kosovo, Northern Cyprus, Somaliland) are kept for completeness but are not clickable.
Each feature also gets a label point that is guaranteed to lie inside its largest polygon.

    cd tools && npm install && cd .. && python tools/build_globe_data.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pycountry

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
NODE_MODULES = TOOLS / "node_modules"
OUT = ROOT / "frontend" / "data" / "countries-110m.geo.json"
sys.path.insert(0, str(ROOT / "backend"))
from app.text import fold  # noqa: E402


def ring_area_centroid(ring):
    area = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area /= 2
    return (abs(area), (cx / (6 * area), cy / (6 * area))) if area else (0.0, ring[0])


def inside(point, ring):
    x, y = point
    hit = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            hit = not hit
    return hit


def unwrap(ring):
    """Make longitudes continuous across the antimeridian (a ring may run 170 -> 180 -> -179)."""
    out, offset = [list(ring[0])], 0.0
    for previous, current in zip(ring, ring[1:]):
        jump = current[0] - previous[0]
        if jump > 180:
            offset -= 360
        elif jump < -180:
            offset += 360
        out.append([current[0] + offset, current[1]])
    return out


def in_polygon(point, polygon):
    """polygon rings must already be unwrapped; the point may sit on either side of the wrap."""
    for shift in (0, 360, -360):
        p = (point[0] + shift, point[1])
        if inside(p, polygon[0]) and not any(inside(p, hole) for hole in polygon[1:]):
            return True
    return False


def normalise_lng(lng):
    return (lng + 180) % 360 - 180


def label_point(geometry):
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    polygons = [[unwrap(ring) for ring in polygon] for polygon in polygons]
    best = max(polygons, key=lambda p: ring_area_centroid(p[0])[0])
    centroid = ring_area_centroid(best[0])[1]
    if in_polygon(centroid, best):
        return normalise_lng(centroid[0]), centroid[1]
    xs, ys = [p[0] for p in best[0]], [p[1] for p in best[0]]
    candidates = [(min(xs) + (max(xs) - min(xs)) * i / 30, min(ys) + (max(ys) - min(ys)) * j / 30)
                  for i in range(1, 30) for j in range(1, 30)]
    candidates = [c for c in candidates if in_polygon(c, best)]
    x, y = min(candidates, key=lambda c: (c[0] - centroid[0]) ** 2 + (c[1] - centroid[1]) ** 2)
    return normalise_lng(x), y


def round_coords(value, digits=2):
    return round(float(value), digits) if isinstance(value, (int, float)) else [round_coords(v, digits) for v in value]


def main():
    atlas = NODE_MODULES / "world-atlas" / "countries-110m.json"
    if not atlas.exists():
        sys.exit("Run 'npm install' in tools/ first.")
    with tempfile.TemporaryDirectory() as tmp:
        geo_path = Path(tmp) / "geo.json"
        subprocess.run(["node", str(TOOLS / "topo_to_geojson.mjs"), str(atlas), str(geo_path)], check=True, cwd=TOOLS)
        collection = json.loads(geo_path.read_text())

    by_numeric = {c.numeric: c for c in pycountry.countries}
    features, unmapped = [], []
    for feature in collection["features"]:
        numeric = str(feature.get("id", "")).zfill(3) if feature.get("id") is not None else None
        country = by_numeric.get(numeric)
        geometry = feature["geometry"]
        lng, lat = label_point(geometry)
        if country:
            name = getattr(country, "common_name", None) or country.name
            props = {"iso2": country.alpha_2, "iso3": country.alpha_3, "name": name}
        else:
            props = {"iso2": None, "iso3": None, "name": feature["properties"]["name"]}
            unmapped.append(props["name"])
        props["lat"], props["lng"] = round(lat, 2), round(lng, 2)
        features.append({"type": "Feature", "properties": props,
                         "geometry": {"type": geometry["type"], "coordinates": round_coords(geometry["coordinates"])}})

    features.sort(key=lambda f: fold(f["properties"]["name"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")), encoding="utf-8")
    shutil.copy(NODE_MODULES / "globe.gl" / "dist" / "globe.gl.min.js", ROOT / "frontend" / "vendor" / "globe.gl.min.js")
    shutil.copy(NODE_MODULES / "globe.gl" / "LICENSE", ROOT / "frontend" / "vendor" / "LICENSE-globe.gl.txt")
    mapped = len(features) - len(unmapped)
    print(f"{mapped} clickable countries, {len(unmapped)} without ISO code: {', '.join(unmapped)}")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
