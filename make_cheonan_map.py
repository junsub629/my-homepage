from __future__ import annotations

import csv
import json
import math
import re
from bisect import bisect_right
from pathlib import Path
from typing import Any

import shapefile
from pyproj import Transformer


BASE_DIR = Path(__file__).resolve().parent
BOUNDARY_SHP = BASE_DIR / "천안시 읍면동 경계" / "천안시 읍면동 경계.shp"
GRID_SHP = BASE_DIR / "100M_충청남도 천안시고령인구" / "vl_blk.shp"
LOCATION_CSV = BASE_DIR.parent / "여기다 정리 해주세요 - 시트1.csv"
OUTPUT_HTML = BASE_DIR / "cheonan_map.html"

SOURCE_CRS = "EPSG:5179"
TARGET_CRS = "EPSG:4326"

DISTANCE_WEIGHTS = (
    (500, 1.0),
    (1000, 0.6),
    (2000, 0.3),
)


def to_wgs84_geojson_geometry(geometry: dict[str, Any], transformer: Transformer) -> dict[str, Any]:
    def convert_coords(coords: Any) -> Any:
        if isinstance(coords, (list, tuple)) and coords and isinstance(coords[0], (int, float)):
            lon, lat = transformer.transform(coords[0], coords[1])
            return [round(lon, 7), round(lat, 7)]
        return [convert_coords(item) for item in coords]

    return {
        "type": geometry["type"],
        "coordinates": convert_coords(geometry["coordinates"]),
    }


def normalize_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def read_features(path: Path, *, keep_zero_values: bool) -> tuple[dict[str, Any], int, int]:
    transformer = Transformer.from_crs(SOURCE_CRS, TARGET_CRS, always_xy=True)
    reader = shapefile.Reader(str(path), encoding="utf-8", encodingErrors="replace")
    features: list[dict[str, Any]] = []
    skipped_zero_or_empty = 0

    for shape_record in reader.iterShapeRecords():
        properties = {
            key: normalize_value(value)
            for key, value in shape_record.record.as_dict().items()
        }

        if not keep_zero_values:
            value = properties.get("val")
            if value is None or float(value) <= 0:
                skipped_zero_or_empty += 1
                continue
            properties["val"] = int(value) if float(value).is_integer() else float(value)

        geometry = to_wgs84_geojson_geometry(shape_record.shape.__geo_interface__, transformer)
        features.append({
            "type": "Feature",
            "properties": properties,
            "geometry": geometry,
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }, len(reader), skipped_zero_or_empty


def shape_center(shape: shapefile.Shape) -> tuple[float, float]:
    min_x, min_y, max_x, max_y = shape.bbox
    return (min_x + max_x) / 2, (min_y + max_y) / 2


def read_demand_grid(path: Path) -> tuple[dict[str, Any], int, int, list[dict[str, Any]]]:
    transformer = Transformer.from_crs(SOURCE_CRS, TARGET_CRS, always_xy=True)
    reader = shapefile.Reader(str(path), encoding="utf-8", encodingErrors="replace")
    features: list[dict[str, Any]] = []
    demand_points: list[dict[str, Any]] = []
    skipped_zero_or_empty = 0

    for shape_record in reader.iterShapeRecords():
        properties = {
            key: normalize_value(value)
            for key, value in shape_record.record.as_dict().items()
        }

        value = properties.get("val")
        if value is None or float(value) <= 0:
            skipped_zero_or_empty += 1
            continue

        demand = int(value) if float(value).is_integer() else float(value)
        properties["val"] = demand

        geometry = to_wgs84_geojson_geometry(shape_record.shape.__geo_interface__, transformer)
        feature = {
            "type": "Feature",
            "properties": properties,
            "geometry": geometry,
        }
        center_x, center_y = shape_center(shape_record.shape)
        features.append(feature)
        demand_points.append({
            "feature": feature,
            "x": center_x,
            "y": center_y,
            "demand": float(demand),
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }, len(reader), skipped_zero_or_empty, demand_points


def parse_area_m2(value: str) -> float:
    match = re.search(r"\d+(?:\.\d+)?", value.replace(",", ""))
    return float(match.group(0)) if match else 0.0


def read_locations(path: Path) -> tuple[list[dict[str, Any]], int]:
    locations: list[dict[str, Any]] = []
    skipped = 0
    to_source_crs = Transformer.from_crs(TARGET_CRS, SOURCE_CRS, always_xy=True)

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            try:
                latitude = float(row.get("Latitude", ""))
                longitude = float(row.get("Longitude", ""))
            except ValueError:
                skipped += 1
                continue

            supply_area = parse_area_m2(row.get("건축면적", ""))
            if supply_area <= 0:
                skipped += 1
                continue

            x, y = to_source_crs.transform(longitude, latitude)
            locations.append({
                "lat": latitude,
                "lng": longitude,
                "x": x,
                "y": y,
                "address": row.get("주소", ""),
                "dong": row.get("동", ""),
                "name": row.get("장소명", ""),
                "area": row.get("건축면적", ""),
                "supply": supply_area,
                "phone": row.get("전화번호", ""),
            })

    return locations, skipped


def distance_weight(distance_m: float) -> float:
    for threshold_m, weight in DISTANCE_WEIGHTS:
        if distance_m <= threshold_m:
            return weight
    return 0.0


def normalize_to_score(value: float, min_value: float, max_value: float) -> float:
    if max_value <= min_value:
        return 100.0 if value > 0 else 0.0
    return (value - min_value) / (max_value - min_value) * 100


def _metric_keys(property_prefix: str) -> dict[str, str]:
    if property_prefix:
        return {
            "e2sfca": f"{property_prefix}E2sfca",
            "accessScore": f"{property_prefix}AccessScore",
            "elderlyDemandScore": f"{property_prefix}ElderlyDemandScore",
            "priorityIndex": f"{property_prefix}PriorityIndex",
        }
    return {
        "e2sfca": "e2sfca",
        "accessScore": "accessScore",
        "elderlyDemandScore": "elderlyDemandScore",
        "priorityIndex": "priorityIndex",
    }


def add_e2sfca_metrics(
    demand_points: list[dict[str, Any]],
    facilities: list[dict[str, Any]],
    *,
    property_prefix: str = "",
    write_elderly_share: bool = True,
) -> dict[str, Any]:
    keys = _metric_keys(property_prefix)
    stat_prefix = property_prefix or ""
    total_elderly = sum(point["demand"] for point in demand_points)

    for facility in facilities:
        weighted_demand = 0.0
        for point in demand_points:
            distance = math.hypot(point["x"] - facility["x"], point["y"] - facility["y"])
            weighted_demand += point["demand"] * distance_weight(distance)

        facility["weightedDemand"] = weighted_demand
        facility["supplyDemandRatio"] = (
            facility["supply"] / weighted_demand if weighted_demand > 0 else 0.0
        )

    access_values: list[float] = []
    elderly_share_values: list[float] = []

    for point in demand_points:
        accessibility = 0.0
        for facility in facilities:
            distance = math.hypot(point["x"] - facility["x"], point["y"] - facility["y"])
            accessibility += facility["supplyDemandRatio"] * distance_weight(distance)

        elderly_share = point["demand"] / total_elderly if total_elderly > 0 else 0.0
        properties = point["feature"]["properties"]
        if write_elderly_share:
            properties["elderlyShare"] = round(elderly_share, 8)
            properties["elderlySharePercent"] = round(elderly_share * 100, 4)
        properties[keys["e2sfca"]] = round(accessibility, 6)
        access_values.append(accessibility)
        elderly_share_values.append(elderly_share)

    max_access = max(access_values) if access_values else 0.0
    min_share = min(elderly_share_values) if elderly_share_values else 0.0
    max_share = max(elderly_share_values) if elderly_share_values else 0.0
    positive_access_values = sorted(value for value in access_values if value > 0)

    priority_values: list[float] = []
    for point, accessibility, elderly_share in zip(demand_points, access_values, elderly_share_values):
        if accessibility <= 0 or not positive_access_values:
            accessibility_score = 0.0
        else:
            accessibility_score = bisect_right(positive_access_values, accessibility) / len(positive_access_values) * 100
        elderly_score = normalize_to_score(elderly_share, min_share, max_share)
        priority_index = elderly_score * 0.4 + (100 - accessibility_score) * 0.6
        properties = point["feature"]["properties"]
        properties[keys["accessScore"]] = round(accessibility_score, 2)
        properties[keys["elderlyDemandScore"]] = round(elderly_score, 2)
        properties[keys["priorityIndex"]] = round(priority_index, 2)
        priority_values.append(priority_index)

    def stat(name: str) -> str:
        if not property_prefix:
            return name
        return property_prefix + name[0].upper() + name[1:]

    return {
        stat("totalElderly"): round(total_elderly, 2),
        stat("totalSupplyArea"): round(sum(facility["supply"] for facility in facilities), 2),
        stat("e2sfcaMin"): round(min(access_values) if access_values else 0.0, 6),
        stat("e2sfcaMax"): round(max_access, 6),
        stat("priorityMin"): round(min(priority_values), 2) if priority_values else 0,
        stat("priorityMax"): round(max(priority_values), 2) if priority_values else 0,
    }


def build_html(
    boundary: dict[str, Any],
    grid: dict[str, Any],
    locations: list[dict[str, Any]],
    stats: dict[str, Any],
) -> str:
    boundary_json = json.dumps(boundary, ensure_ascii=False, separators=(",", ":"))
    grid_json = json.dumps(grid, ensure_ascii=False, separators=(",", ":"))
    location_json = json.dumps(locations, ensure_ascii=False, separators=(",", ":"))
    stats_json = json.dumps(stats, ensure_ascii=False, separators=(",", ":"))

    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>천안시 고령인구 100m 격자 지도</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>
    html, body, #map {{
      height: 100%;
      margin: 0;
    }}
    .panel {{
      background: white;
      border-radius: 4px;
      box-shadow: 0 1px 6px rgba(0, 0, 0, 0.25);
      color: #222;
      font: 13px/1.45 Arial, sans-serif;
      padding: 10px 12px;
    }}
    .legend-row {{
      align-items: center;
      display: flex;
      gap: 6px;
      margin-top: 4px;
    }}
    .legend-chip {{
      border: 1px solid rgba(0, 0, 0, 0.2);
      display: inline-block;
      height: 12px;
      width: 18px;
    }}
  </style>
</head>
<body>
  <div id="map"></div>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const boundaryData = {boundary_json};
    const gridData = {grid_json};
    const locationData = {location_json};
    const stats = {stats_json};

    // VWorld OpenAPI 키가 있으면 아래 문자열에 넣으면 브이월드 배경지도를 사용할 수 있습니다.
    const VWORLD_API_KEY = "";

    const map = L.map("map", {{
      preferCanvas: true,
      zoomControl: true
    }});

    const openStreetMap = L.tileLayer("https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png", {{
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors"
    }}).addTo(map);

    const baseLayers = {{
      "OpenStreetMap": openStreetMap
    }};

    if (VWORLD_API_KEY) {{
      const vworldBase = L.tileLayer(
        `https://api.vworld.kr/req/wmts/1.0.0/${{VWORLD_API_KEY}}/Base/{{z}}/{{y}}/{{x}}.png`,
        {{
          maxZoom: 19,
          attribution: "VWorld"
        }}
      ).addTo(map);
      baseLayers["VWorld OpenAPI"] = vworldBase;
    }}

    function gridColor(value) {{
      if (value >= 300) return "#800026";
      if (value >= 200) return "#BD0026";
      if (value >= 100) return "#E31A1C";
      if (value >= 50) return "#FC4E2A";
      if (value >= 20) return "#FD8D3C";
      if (value >= 10) return "#FEB24C";
      return "#FED976";
    }}

    function scoreColor(value) {{
      if (value >= 80) return "#084081";
      if (value >= 60) return "#0868ac";
      if (value >= 40) return "#2b8cbe";
      if (value >= 20) return "#4eb3d3";
      return "#a8ddb5";
    }}

    function priorityColor(value) {{
      if (value >= 80) return "#7f0000";
      if (value >= 60) return "#b30000";
      if (value >= 40) return "#e34a33";
      if (value >= 20) return "#fc8d59";
      return "#fdd49e";
    }}

    function formatNumber(value, digits = 2) {{
      return Number(value || 0).toLocaleString(undefined, {{
        maximumFractionDigits: digits
      }});
    }}

    function gridMetricPopup(feature) {{
      const p = feature.properties;
      return `
        고령인구: <strong>${{formatNumber(p.val, 0)}}</strong><br>
        고령층 수요 비중: ${{formatNumber(p.elderlySharePercent, 4)}}%<br>
        E2SFCA: ${{formatNumber(p.e2sfca, 6)}}<br>
        접근성 점수: ${{formatNumber(p.accessScore, 2)}} / 100<br>
        종합지수: <strong>${{formatNumber(p.priorityIndex, 2)}}</strong> / 100
      `;
    }}

    const gridLayer = L.geoJSON(gridData, {{
      style: (feature) => {{
        const value = Number(feature.properties.val);
        return {{
          color: "#5f2400",
          fillColor: gridColor(value),
          fillOpacity: 0.65,
          opacity: 0.35,
          weight: 0.4
        }};
      }},
      onEachFeature: (feature, layer) => {{
        layer.bindPopup(gridMetricPopup(feature));
      }}
    }});

    const accessLayer = L.geoJSON(gridData, {{
      style: (feature) => {{
        const value = Number(feature.properties.accessScore);
        return {{
          color: "#08306b",
          fillColor: scoreColor(value),
          fillOpacity: 0.7,
          opacity: 0.35,
          weight: 0.4
        }};
      }},
      onEachFeature: (feature, layer) => {{
        layer.bindPopup(gridMetricPopup(feature));
      }}
    }}).addTo(map);

    const priorityLayer = L.geoJSON(gridData, {{
      style: (feature) => {{
        const value = Number(feature.properties.priorityIndex);
        return {{
          color: "#67000d",
          fillColor: priorityColor(value),
          fillOpacity: 0.72,
          opacity: 0.35,
          weight: 0.4
        }};
      }},
      onEachFeature: (feature, layer) => {{
        layer.bindPopup(gridMetricPopup(feature));
      }}
    }});

    const boundaryLayer = L.geoJSON(boundaryData, {{
      style: {{
        color: "#0057b8",
        fillColor: "#3388ff",
        fillOpacity: 0.4,
        opacity: 1,
        weight: 2
      }},
      onEachFeature: (feature, layer) => {{
        const name = feature.properties.NAME || "천안시 경계";
        layer.bindPopup(`<strong>${{name}}</strong>`);
      }}
    }}).addTo(map);

    function escapeHtml(value) {{
      return String(value ?? "").replace(/[&<>"']/g, (char) => ({{
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
      }}[char]));
    }}

    const locationLayer = L.featureGroup(
      locationData.map((location) => {{
        const marker = L.circleMarker([location.lat, location.lng], {{
          radius: 7,
          color: "#7f1d1d",
          fillColor: "#ef4444",
          fillOpacity: 0.9,
          opacity: 1,
          weight: 2
        }});

        marker.bindPopup(`
          <strong>${{escapeHtml(location.name || "CSV 위치")}}</strong><br>
          주소: ${{escapeHtml(location.address)}}<br>
          동: ${{escapeHtml(location.dong)}}<br>
          건축면적: ${{escapeHtml(location.area)}} (${{formatNumber(location.supply, 1)}}㎡)<br>
          전화번호: ${{escapeHtml(location.phone || "-")}}
        `);
        return marker;
      }})
    ).addTo(map);
    accessLayer.bringToFront();
    locationLayer.bringToFront();

    L.control.layers(baseLayers, {{
      "천안시 읍면동 경계 - 투명도 40%": boundaryLayer,
      "고령인구 100m 격자 - 0 제외": gridLayer,
      "E2SFCA 접근성 점수": accessLayer,
      "우선개선 종합지수": priorityLayer,
      "CSV 위치": locationLayer
    }}, {{
      collapsed: false
    }}).addTo(map);

    map.fitBounds(boundaryLayer.getBounds(), {{
      padding: [20, 20]
    }});

    const info = L.control({{ position: "topright" }});
    info.onAdd = () => {{
      const div = L.DomUtil.create("div", "panel");
      div.innerHTML = `
        <strong>천안시 고령인구 100m 격자</strong><br>
        경계: ${{stats.boundaryFeatures.toLocaleString()}}개 읍면동<br>
        격자: ${{stats.gridPositiveFeatures.toLocaleString()}}개 표시<br>
        위치: ${{stats.locationFeatures.toLocaleString()}}개 표시<br>
        총 공급면적: ${{formatNumber(stats.totalSupplyArea, 1)}}㎡<br>
        총 고령인구: ${{formatNumber(stats.totalElderly, 0)}}명<br>
        E2SFCA 범위: ${{formatNumber(stats.e2sfcaMin, 6)}} - ${{formatNumber(stats.e2sfcaMax, 6)}}<br>
        제외: 0/빈값 ${{stats.gridSkipped.toLocaleString()}}개
      `;
      return div;
    }};
    info.addTo(map);

    const legend = L.control({{ position: "bottomright" }});
    legend.onAdd = () => {{
      const div = L.DomUtil.create("div", "panel");
      const accessRanges = [
        [80, "80-100"],
        [60, "60-79"],
        [40, "40-59"],
        [20, "20-39"],
        [0, "0-19"]
      ];
      const priorityRanges = accessRanges;
      div.innerHTML = "<strong>E2SFCA 접근성 상대점수</strong>";
      for (const [value, label] of accessRanges) {{
        div.innerHTML += `
          <div class="legend-row">
            <span class="legend-chip" style="background:${{scoreColor(value)}}"></span>
            <span>${{label}}</span>
          </div>
        `;
      }}
      div.innerHTML += "<br><strong>우선개선 종합지수</strong>";
      for (const [value, label] of priorityRanges) {{
        div.innerHTML += `
          <div class="legend-row">
            <span class="legend-chip" style="background:${{priorityColor(value)}}"></span>
            <span>${{label}}</span>
          </div>
        `;
      }}
      return div;
    }};
    legend.addTo(map);
  </script>
</body>
</html>
"""


def main() -> None:
    boundary, boundary_total, _ = read_features(BOUNDARY_SHP, keep_zero_values=True)
    grid, grid_total, grid_skipped, demand_points = read_demand_grid(GRID_SHP)
    locations, location_skipped = read_locations(LOCATION_CSV)
    analysis_stats = add_e2sfca_metrics(demand_points, locations)

    stats = {
        "boundaryFeatures": len(boundary["features"]),
        "boundaryTotal": boundary_total,
        "gridPositiveFeatures": len(grid["features"]),
        "gridTotal": grid_total,
        "gridSkipped": grid_skipped,
        "locationFeatures": len(locations),
        "locationSkipped": location_skipped,
        **analysis_stats,
    }

    OUTPUT_HTML.write_text(build_html(boundary, grid, locations, stats), encoding="utf-8")
    print(f"Created {OUTPUT_HTML}")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
