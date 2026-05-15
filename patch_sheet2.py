# -*- coding: utf-8 -*-
"""시트2 CSV를 읽어 cheonan_map.html의 sheet2LocationData 한 줄만 갱신합니다."""
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "여기다 정리 해주세요 - 시트2.csv"
HTML_PATH = BASE_DIR / "cheonan_map.html"


def parse_area(raw):
    if not raw:
        return 0.0
    s = raw.strip().replace(",", "").replace('"', "")
    for ch in ("\ufeff", "\u33a1", "㎡", "m2", "M2"):
        s = s.replace(ch, "")
    s = re.sub(r"[^0-9.]", "", s)
    return float(s) if s else 0.0


def load_sheet2():
    rows = []
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            lat_s = (row.get("Latitude") or "").strip()
            if not lat_s:
                continue
            rows.append(
                {
                    "lat": float(lat_s),
                    "lng": float((row.get("Longitude") or "").strip()),
                    "address": (row.get("주소") or "").strip(),
                    "dong": (row.get("동") or "").strip(),
                    "name": (row.get("장소명") or "").strip(),
                    "area": (row.get("면적") or "").strip().replace('"', ""),
                    "supply": parse_area(row.get("면적")),
                    "phone": "",
                    "weightedDemand": 0,
                    "supplyDemandRatio": 0,
                }
            )
    return rows


def replace_sheet2_line(text: str, sheet2: list) -> str:
    new_line = "    const sheet2LocationData = " + json.dumps(sheet2, ensure_ascii=False) + ";\n"
    lines = text.splitlines(keepends=True)
    out = []
    replaced = False
    for line in lines:
        if line.startswith("    const sheet2LocationData = "):
            out.append(new_line)
            replaced = True
        else:
            out.append(line)
    if not replaced:
        raise SystemExit(
            "cheonan_map.html 에서 '    const sheet2LocationData = ' 줄을 찾지 못했습니다."
        )
    return "".join(out)


def main():
    sheet2 = load_sheet2()
    text = HTML_PATH.read_text(encoding="utf-8")
    HTML_PATH.write_text(replace_sheet2_line(text, sheet2), encoding="utf-8", newline="\n")
    print(f"OK: 시트2 {len(sheet2)}건 반영 → {HTML_PATH}")

    enrich = BASE_DIR / "enrich_sheet2_grid.py"
    subprocess.check_call([sys.executable, str(enrich)])

    compute = BASE_DIR / "compute_sheet2_e2sfca.py"
    subprocess.check_call([sys.executable, str(compute)])


if __name__ == "__main__":
    main()
