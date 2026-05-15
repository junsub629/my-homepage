# -*- coding: utf-8 -*-
"""수영·복지(시트2) 시설만으로 E2SFCA·접근성·우선개선을 계산해 cheonan_map.html에 반영합니다."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from pyproj import Transformer

from make_cheonan_map import (
    GRID_SHP,
    SOURCE_CRS,
    TARGET_CRS,
    add_e2sfca_metrics,
    read_demand_grid,
)

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "여기다 정리 해주세요 - 시트2.csv"
HTML_PATH = BASE_DIR / "cheonan_map.html"


def parse_area(raw: str | None) -> float:
    if not raw:
        return 0.0
    s = raw.strip().replace(",", "").replace('"', "")
    for ch in ("\ufeff", "\u33a1", "㎡", "m2", "M2"):
        s = s.replace(ch, "")
    s = re.sub(r"[^0-9.]", "", s)
    return float(s) if s else 0.0


def read_sheet2_facilities() -> list[dict[str, Any]]:
    to_source = Transformer.from_crs(TARGET_CRS, SOURCE_CRS, always_xy=True)
    facilities: list[dict[str, Any]] = []
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            lat_s = (row.get("Latitude") or "").strip()
            if not lat_s:
                continue
            lat = float(lat_s)
            lng = float((row.get("Longitude") or "").strip())
            supply = parse_area(row.get("면적"))
            if supply <= 0:
                continue
            x, y = to_source.transform(lng, lat)
            facilities.append(
                {
                    "lat": lat,
                    "lng": lng,
                    "x": x,
                    "y": y,
                    "address": (row.get("주소") or "").strip(),
                    "dong": (row.get("동") or "").strip(),
                    "name": (row.get("장소명") or "").strip(),
                    "area": (row.get("면적") or "").strip().replace('"', ""),
                    "supply": supply,
                    "phone": "",
                }
            )
    return facilities


def load_const_line(prefix: str, text: str) -> Any:
    needle = f"    const {prefix} = "
    for line in text.splitlines():
        if line.startswith(needle):
            js = line[len(needle) :].strip()
            if js.endswith(";"):
                js = js[:-1]
            return json.loads(js)
    raise SystemExit(f"missing const {prefix}")


def replace_const_line(text: str, prefix: str, value: Any) -> str:
    needle = f"    const {prefix} = "
    new_line = f"    const {prefix} = {json.dumps(value, ensure_ascii=False, separators=(',', ':'))};\n"
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    replaced = False
    for line in lines:
        if line.startswith(needle):
            out.append(new_line)
            replaced = True
        else:
            out.append(line)
    if not replaced:
        raise SystemExit(f"could not replace const {prefix}")
    return "".join(out)


def main() -> None:
    facilities = read_sheet2_facilities()
    if not facilities:
        raise SystemExit(f"no facilities in {CSV_PATH}")

    grid, _grid_total, _skipped, demand_points = read_demand_grid(GRID_SHP)
    s2_stats = add_e2sfca_metrics(
        demand_points,
        facilities,
        property_prefix="s2",
        write_elderly_share=False,
    )

    by_gid: dict[str, dict[str, Any]] = {}
    for point in demand_points:
        props = point["feature"]["properties"]
        gid = props.get("gid")
        if gid:
            by_gid[gid] = {
                "s2E2sfca": props.get("s2E2sfca"),
                "s2AccessScore": props.get("s2AccessScore"),
                "s2PriorityIndex": props.get("s2PriorityIndex"),
            }

    text = HTML_PATH.read_text(encoding="utf-8")
    grid_data = load_const_line("gridData", text)
    stats = load_const_line("stats", text)
    sheet2_locs = load_const_line("sheet2LocationData", text)

    merged = 0
    for feat in grid_data.get("features", []):
        gid = (feat.get("properties") or {}).get("gid")
        if gid and gid in by_gid:
            feat["properties"].update(by_gid[gid])
            merged += 1

    stats.update(s2_stats)

    for loc in sheet2_locs:
        gid = loc.get("gridGid")
        if gid and gid in by_gid:
            m = by_gid[gid]
            loc["gridE2sfca"] = m["s2E2sfca"]
            loc["gridAccessScore"] = m["s2AccessScore"]
            loc["gridPriorityIndex"] = m["s2PriorityIndex"]
            loc["gridMetricsBasis"] = "sheet2"

    text = replace_const_line(text, "gridData", grid_data)
    text = replace_const_line(text, "stats", stats)
    text = replace_const_line(text, "sheet2LocationData", sheet2_locs)
    HTML_PATH.write_text(text, encoding="utf-8", newline="\n")

    print(f"OK: 시트2 시설 {len(facilities)}곳, 격자 s2 지표 {merged}셀 병합")
    print(
        f"    s2 E2SFCA {stats.get('s2E2sfcaMin')} ~ {stats.get('s2E2sfcaMax')}, "
        f"우선개선 {stats.get('s2PriorityMin')} ~ {stats.get('s2PriorityMax')}"
    )


if __name__ == "__main__":
    main()
