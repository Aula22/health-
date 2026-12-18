"""The country boundaries behind the globe: what is drawn, what is not, and that labels land on land."""
import json
from pathlib import Path

import pycountry
import pytest

FRONT = Path(__file__).resolve().parents[2] / "frontend"
DATA = json.loads((FRONT / "data/countries-110m.geo.json").read_text(encoding="utf-8"))
FEATURES = DATA["features"]
MAPPED = [f for f in FEATURES if f["properties"].get("iso2")]
ISO_SEED = {c.alpha_2 for c in pycountry.countries}  # the Phase 1 seed is built from the same list


def rings(feature):
    geometry = feature["geometry"]
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return [polygon[0] for polygon in polygons]  # outer rings


def unwrap(ring):
    """Makes longitudes continuous across the antimeridian (Russia, Fiji)."""
    out, previous = [], None
    for lng, lat in ring:
        if previous is not None:
            while lng - previous > 180:
                lng -= 360
            while lng - previous < -180:
                lng += 360
        out.append((lng, lat))
        previous = lng
    return out


def inside(point, ring):
    x, y = point
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def test_data_is_a_feature_collection_of_polygons():
    assert DATA["type"] == "FeatureCollection"
    assert len(FEATURES) == 177
    assert {f["geometry"]["type"] for f in FEATURES} <= {"Polygon", "MultiPolygon"}


def test_every_drawn_country_is_a_real_iso_country_in_the_seed():
    codes = [f["properties"]["iso2"] for f in MAPPED]
    assert len(codes) == len(set(codes)) == 174
    assert set(codes) <= ISO_SEED


def test_the_three_unmapped_shapes_are_named_and_not_clickable():
    unmapped = {f["properties"]["name"] for f in FEATURES if not f["properties"].get("iso2")}
    assert unmapped == {"Kosovo", "N. Cyprus", "Somaliland"}  # no ISO 3166-1 code; never linked to a profile


def test_small_countries_missing_from_the_110m_map_are_known_and_counted():
    missing = ISO_SEED - {f["properties"]["iso2"] for f in MAPPED}
    assert len(missing) == 75
    assert {"MT", "SG", "MV", "TV"} <= missing  # small states: reachable through search and the finder instead


def test_every_feature_has_complete_properties():
    for feature in MAPPED:
        props = feature["properties"]
        assert set(props) >= {"iso2", "iso3", "name", "lat", "lng"}, props
        assert len(props["iso2"]) == 2 and len(props["iso3"]) == 3
        assert -90 <= props["lat"] <= 90 and -180 <= props["lng"] <= 180


@pytest.mark.parametrize("feature", MAPPED, ids=lambda f: f["properties"]["iso2"])
def test_label_point_lies_inside_the_country(feature):
    props = feature["properties"]
    for ring in rings(feature):
        ring = unwrap(ring)
        for shift in (-360, 0, 360):
            if inside((props["lng"] + shift, props["lat"]), ring):
                return
    pytest.fail(f"{props['name']}: label point ({props['lat']}, {props['lng']}) is outside every polygon")


def test_vendored_libraries_carry_their_licenses():
    licence = (FRONT / "vendor/LICENSE-globe.gl.txt").read_text(encoding="utf-8")
    assert "MIT License" in licence
    assert (FRONT / "vendor/globe.gl.min.js").stat().st_size > 100_000
