# -*- coding: utf-8 -*-
"""Generate standalone HTML report: Sheet2 E2SFCA & priority index analysis."""
import html as html_module
import json
import math
import statistics
from datetime import date
from pathlib import Path

MAP_HTML = Path(r"c:\Users\82105\OneDrive\바탕 화면\천안시 게이트볼장\cheonan_map.html")
OUT_HTML = Path(r"c:\Users\82105\OneDrive\바탕 화면\천안시 게이트볼장\시트2_E2SFCA_우선개선_분석.html")


def pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def esc(s) -> str:
    return html_module.escape(str(s if s is not None else ""), quote=True)


def main():
    text = MAP_HTML.read_text(encoding="utf-8")
    s2 = None
    st = None
    for line in text.splitlines():
        if line.startswith("    const sheet2LocationData = "):
            s2 = json.loads(line.split("=", 1)[1].strip().rstrip(";"))
        if line.startswith("    const stats = "):
            st = json.loads(line.split("=", 1)[1].strip().rstrip(";"))
    if not s2 or not st:
        raise SystemExit("Could not parse map HTML")

    e2 = [float(x["gridE2sfca"] or 0) for x in s2]
    pi = [float(x["gridPriorityIndex"] or 0) for x in s2]
    n = len(s2)
    inside = sum(1 for x in s2 if x.get("gridMatch") == "inside")
    nearest = n - inside

    mean_e2 = statistics.mean(e2)
    mean_pi = statistics.mean(pi)
    med_e2 = statistics.median(e2)
    med_pi = statistics.median(pi)
    corr = pearson(e2, pi)

    hi_pri = [x for x in s2 if float(x.get("gridPriorityIndex") or 0) >= med_pi]

    e2_max_city = float(st.get("e2sfcaMax") or 0)
    pi_max_city = float(st.get("priorityMax") or 0)

    rows_html = []
    for x in sorted(s2, key=lambda r: (-float(r.get("gridPriorityIndex") or 0), r.get("name") or "")):
        rows_html.append(
            "<tr>"
            f"<td>{esc(x.get('name'))}</td>"
            f"<td>{esc(x.get('dong'))}</td>"
            f"<td class='num'>{float(x.get('gridE2sfca') or 0):.6f}</td>"
            f"<td class='num'>{float(x.get('gridAccessScore') or 0):.2f}</td>"
            f"<td class='num'><strong>{float(x.get('gridPriorityIndex') or 0):.2f}</strong></td>"
            f"<td>{esc(x.get('gridMatch'))}</td>"
            f"<td class='num'>{'—' if x.get('gridSnapMeters') in (None, 0, 0.0) else esc(x.get('gridSnapMeters'))}</td>"
            "</tr>"
        )

    # SVG scatter: x = E2SFCA, y = priority (higher = more "priority" in map sense)
    w, h = 640, 420
    ml, mr, mt, mb = 48, 24, 20, 44
    iw, ih = w - ml - mr, h - mt - mb
    e2_hi = max(e2 + [0.01])
    pi_hi = max(pi + [1.0])

    def sx(v: float) -> float:
        return ml + (v / e2_hi) * iw

    def sy(v: float) -> float:
        return mt + ih - (v / pi_hi) * ih

    circles = []
    for i, x in enumerate(s2):
        cx, cy = sx(float(x.get("gridE2sfca") or 0)), sy(float(x.get("gridPriorityIndex") or 0))
        fill = "#0f766e" if x.get("gridMatch") == "inside" else "#0369a1"
        circles.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7" fill="{fill}" stroke="#0c111d" stroke-width="1">'
            f"<title>{esc(x.get('name'))}</title></circle>"
        )

    axis_x = f'<line x1="{ml}" y1="{mt+ih}" x2="{ml+iw}" y2="{mt+ih}" stroke="#334155" stroke-width="1"/>'
    axis_y = f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ih}" stroke="#334155" stroke-width="1"/>'
    lbl_y = f'<text x="{ml-6}" y="{mt+ih//2}" text-anchor="middle" transform="rotate(-90 {ml-6} {mt+ih//2})" fill="#475569" font-size="12">우선개선 종합지수</text>'
    lbl_x = f'<text x="{ml+iw//2}" y="{h-8}" text-anchor="middle" fill="#475569" font-size="12">E2SFCA (해당 격자)</text>'

    doc = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>시트2 시설 — E2SFCA·우선개선 종합지수 분석</title>
  <style>
    body {{ font-family: "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; margin: 0; background: #f8fafc; color: #0f172a; line-height: 1.55; }}
    main {{ max-width: 920px; margin: 0 auto; padding: 28px 20px 48px; }}
    h1 {{ font-size: 1.35rem; font-weight: 700; margin: 0 0 8px; }}
    .meta {{ color: #64748b; font-size: 0.9rem; margin-bottom: 24px; }}
    section {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 18px 20px; margin-bottom: 18px; }}
    h2 {{ font-size: 1.05rem; margin: 0 0 12px; color: #1e293b; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; }}
    .kpi {{ background: #f1f5f9; border-radius: 4px; padding: 12px; }}
    .kpi .v {{ font-size: 1.15rem; font-weight: 700; color: #0f172a; }}
    .kpi .l {{ font-size: 0.75rem; color: #64748b; margin-top: 4px; }}
    p {{ margin: 0 0 10px; font-size: 0.95rem; }}
    ul {{ margin: 0; padding-left: 1.2rem; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
    th, td {{ border-bottom: 1px solid #e2e8f0; padding: 8px 6px; text-align: left; }}
    th {{ background: #f8fafc; color: #475569; font-weight: 600; }}
    td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .note {{ font-size: 0.85rem; color: #64748b; }}
    svg {{ display: block; max-width: 100%; height: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 4px; }}
    .leg {{ display: flex; gap: 16px; flex-wrap: wrap; margin-top: 10px; font-size: 0.85rem; color: #475569; }}
    .leg span {{ display: inline-flex; align-items: center; gap: 6px; }}
    .dot {{ width: 10px; height: 10px; border-radius: 50%; border: 1px solid #0c111d; }}
  </style>
</head>
<body>
  <main>
    <h1>시트2 시설 — E2SFCA·우선개선 종합지수 분석</h1>
    <p class="meta">자료: <code>cheonan_map.html</code> 내 시트2 17개소 · 격자 지표 부착 방식 반영 · 생성일 {esc(date.today().isoformat())}</p>

    <section>
      <h2>1. 분석 요지</h2>
      <p>시트2에 포함된 시설 좌표마다 <strong>100m 격자</strong>의 E2SFCA, 접근성 점수, 우선개선 종합지수를 연결했습니다. 좌표가 격자 내부에 없을 때는 <strong>가장 가까운 격자</strong> 값을 사용합니다(지도 팝업과 동일).</p>
      <p>17개소 기준, E2SFCA와 우선개선 종합지수의 피어슨 상관계수는 약 <strong>{corr:.2f}</strong>로, 이번 표본에서는 <strong>E2SFCA가 높을수록 종합지수는 낮게</strong> 나타나는 경향이 큽니다. 즉, 격자상 “접근/여건” 지표가 나은 쪽과 “우선 개선 필요도”가 높게 잡히는 쪽이 겹치지 않는 패턴이 샘플에서 두드러집니다(인과 단정은 불가, 소규모 표본).</p>
      <p>천안 격자 전체에서 관측된 E2SFCA·종합지수의 최댓값은 각각 약 <strong>{e2_max_city:.2f}</strong>, <strong>{pi_max_city:.1f}</strong>입니다. 시트2 시설이 붙은 격자들의 E2SFCA는 대부분 <strong>1.02 이하</strong>로, 도시 전체 스케일의 상단(고접근 격자)에는 해당하지 않는 구간에 몰려 있습니다.</p>
    </section>

    <section>
      <h2>2. 요약 통계</h2>
      <div class="kpis">
        <div class="kpi"><div class="v">{n}</div><div class="l">시설 수</div></div>
        <div class="kpi"><div class="v">{inside} / {nearest}</div><div class="l">격자 내부 / 최근접</div></div>
        <div class="kpi"><div class="v">{mean_e2:.3f}</div><div class="l">E2SFCA 평균</div></div>
        <div class="kpi"><div class="v">{med_e2:.3f}</div><div class="l">E2SFCA 중앙값</div></div>
        <div class="kpi"><div class="v">{mean_pi:.1f}</div><div class="l">종합지수 평균 (0–100)</div></div>
        <div class="kpi"><div class="v">{med_pi:.1f}</div><div class="l">종합지수 중앙값</div></div>
        <div class="kpi"><div class="v">{corr:.2f}</div><div class="l">상관 (E2SFCA ↔ 종합지수)</div></div>
      </div>
      <p class="note" style="margin-top:14px">중앙값 이상 종합지수를 가진 시설은 {len(hi_pri)}곳입니다. 정책적으로는 이들 격자의 고령 수요·접근 구조를 지도의 격자·경계 레이어와 함께 보는 것이 좋습니다.</p>
    </section>

    <section>
      <h2>3. 산점도 (격자 E2SFCA × 우선개선 종합지수)</h2>
      <svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="E2SFCA와 종합지수 산점도">
        {axis_x}
        {axis_y}
        {lbl_x}
        {lbl_y}
        {"".join(circles)}
      </svg>
      <div class="leg">
        <span><i class="dot" style="background:#0f766e"></i> 좌표가 격자 내부</span>
        <span><i class="dot" style="background:#0369a1"></i> 가장 가까운 격자 사용</span>
      </div>
    </section>

    <section>
      <h2>4. 시설별 표 (종합지수 높은 순)</h2>
      <table>
        <thead>
          <tr>
            <th>시설명</th>
            <th>동</th>
            <th class="num">E2SFCA</th>
            <th class="num">접근성</th>
            <th class="num">종합지수</th>
            <th>매칭</th>
            <th class="num">스냅(m)</th>
          </tr>
        </thead>
        <tbody>
          {"".join(rows_html)}
        </tbody>
      </table>
      <p class="note">스냅(m): 좌표가 격자 밖일 때 최근접 겉까지의 대략 거리입니다.</p>
    </section>

    <section>
      <h2>5. 해석 시 유의점</h2>
      <ul>
        <li>지표는 <strong>시설이 아니라 해당 100m 격자</strong>의 값입니다.</li>
        <li>시트2는 수영·복지 등으로 게이트볼 공급과 직접 대응하지 않을 수 있으나, <strong>동일 격자 고령·접근 맥락</strong>을 참고하는 용도로 쓸 수 있습니다.</li>
        <li>좌표 오차로 최근접 격자를 쓴 경우(스냅 m), 인접 격자와 값이 달라질 수 있습니다.</li>
      </ul>
    </section>
  </main>
</body>
</html>
"""

    OUT_HTML.write_text(doc, encoding="utf-8", newline="\n")
    print("Wrote", OUT_HTML)


if __name__ == "__main__":
    main()
