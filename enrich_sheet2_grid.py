# -*- coding: utf-8 -*-
"""Attach 100m grid E2SFCA / priorityIndex to each 시트2 location (inside cell or nearest)."""
import json
import math
from pathlib import Path

from shapely.geometry import Point, shape

BASE_DIR = Path(__file__).resolve().parent
HTML_PATH = BASE_DIR / "cheonan_map.html"


def load_const_line(prefix: str, lines: list[str]) -> dict | list:
    prefix_full = f"    const {prefix} = "
    for line in lines:
        if line.startswith(prefix_full):
            js = line[len(prefix_full) :].strip()
            if js.endswith(";"):
                js = js[:-1]
            return json.loads(js)
    raise SystemExit(f"missing {prefix}")


def meters_approx(lng: float, lat: float, dist_deg: float) -> float:
    """Rough meters for small distances."""
    return dist_deg * 111_000 * max(0.2, math.cos(math.radians(lat)))


def grid_values_for_point(grid: dict, lng: float, lat: float) -> tuple[dict | None, str | None, float | None]:
    pt = Point(lng, lat)
    best_props: dict | None = None
    best_d = float("inf")
    for feat in grid["features"]:
        geom = feat.get("geometry")
        if not geom:
            continue
        poly = shape(geom)
        if poly.contains(pt) or poly.covers(pt):
            return feat.get("properties") or {}, "inside", 0.0
        d = poly.distance(pt)
        if d < best_d:
            best_d = d
            best_props = feat.get("properties") or {}

    if best_props is None:
        return None, None, None
    return best_props, "nearest", meters_approx(lng, lat, best_d)


def main():
    text = HTML_PATH.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)

    grid = load_const_line("gridData", lines)
    sheet2 = load_const_line("sheet2LocationData", lines)

    for loc in sheet2:
        lng, lat = loc["lng"], loc["lat"]
        props, match, snap_m = grid_values_for_point(grid, lng, lat)
        loc["gridMatch"] = match
        loc["gridSnapMeters"] = None if snap_m is None else round(snap_m, 1)
        if props is None:
            loc["gridE2sfca"] = None
            loc["gridAccessScore"] = None
            loc["gridPriorityIndex"] = None
            loc["gridVal"] = None
            loc["gridElderlySharePercent"] = None
            loc["gridGid"] = None
        else:
            loc["gridE2sfca"] = props.get("e2sfca")
            loc["gridAccessScore"] = props.get("accessScore")
            loc["gridPriorityIndex"] = props.get("priorityIndex")
            loc["gridVal"] = props.get("val")
            loc["gridElderlySharePercent"] = props.get("elderlySharePercent")
            loc["gridGid"] = props.get("gid")

    new_line = "    const sheet2LocationData = " + json.dumps(sheet2, ensure_ascii=False) + ";\n"

    out: list[str] = []
    replaced = False
    for line in lines:
        if line.startswith("    const sheet2LocationData = "):
            out.append(new_line)
            replaced = True
        else:
            out.append(line)

    if not replaced:
        raise SystemExit("sheet2 line not found")

    HTML_PATH.write_text("".join(out), encoding="utf-8", newline="\n")
    print("enriched", len(sheet2), "locations")
    for loc in sheet2:
        print(loc.get("name", "?")[:24], loc.get("gridMatch"), "snap_m", loc.get("gridSnapMeters"), "pi", loc.get("gridPriorityIndex"))


if __name__ == "__main__":
    main()
