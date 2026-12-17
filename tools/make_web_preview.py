# -*- coding: utf-8 -*-
"""生成网页风格界面原型 docs/preview_web.html（真实数据渲染，纯内联 SVG 图表）。

用途：设计概念预览，确认视觉方向后再决定落地实现。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.db import Database  # noqa: E402

DOCS = Path(__file__).resolve().parent.parent / "docs"

BLUE = "#3b82f6"
PURPLE = "#8b5cf6"


def fmt(v: float | None, digits: int = 2) -> str:
    if v is None:
        return "--"
    return f"{v:,.{digits}f}"


# --------------------------------------------------------------------------- 数据
def build_data():
    db = Database()
    records = db.list_records()
    units = db.get_units()
    n = len(units)
    last = records[-1]
    last_date = last.date

    unit_data = {}
    for unit in units:
        topup_sum = delta_sum = 0.0
        for r in records:
            for u in r.units:
                if u.unit != unit:
                    continue
                topup_sum += u.topup
                if u.delta_kwh:
                    delta_sum += u.delta_kwh
        common_sum = sum(r.common_kwh / n for r in records if r.common_kwh is not None)
        cur = next(u for u in last.units if u.unit == unit)

        # 最近周期日均用电 → 预计可用天数
        days_left = None
        if len(records) >= 2:
            prev_r = records[-2]
            from datetime import date as _d
            d1 = _d.fromisoformat(prev_r.date)
            d2 = _d.fromisoformat(last.date)
            span = max((d2 - d1).days, 1)
            if cur.delta_kwh and cur.balance_after_kwh is not None:
                daily = cur.delta_kwh / span
                if daily > 1e-9:
                    days_left = int(cur.balance_after_kwh / daily)

        unit_data[unit] = {
            "fee": cur.balance_after_fee,
            "kwh": cur.balance_after_kwh,
            "topup_sum": topup_sum,
            "delta_sum": delta_sum,
            "common_sum": common_sum,
            "days_left": days_left,
        }

    total_fee = sum(d["fee"] for d in unit_data.values())
    total_delta = sum(d["delta_sum"] for d in unit_data.values())
    from datetime import date as _d
    span_days = max((_d.fromisoformat(last.date) - _d.fromisoformat(records[0].date)).days, 1)
    monthly_use = total_delta / (span_days / 30.44)

    trend = [(r.date, [next(u for u in r.units if u.unit == un).balance_after_fee for un in units])
             for r in records]

    return {
        "units": units,
        "unit_data": unit_data,
        "records": records,
        "last_date": last_date,
        "total_fee": total_fee,
        "monthly_use": monthly_use,
        "trend": trend,
    }


# --------------------------------------------------------------------------- SVG 片段
def donut_svg(items: list[tuple[str, str, float]], center_top: str, center_sub: str) -> str:
    total = sum(v for _, _, v in items) or 1.0
    r, cx, cy = 62, 90, 90
    circ = 2 * 3.14159265 * r
    segs, offset = [], 0.0
    for _, color, v in items:
        frac = max(v, 0) / total
        length = circ * frac
        segs.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" '
            f'stroke-width="20" stroke-linecap="round" '
            f'stroke-dasharray="{length - 6:.2f} {circ - length + 6:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += length
    return f"""<svg viewBox="0 0 180 180" width="180" height="180">{''.join(segs)}
<text x="{cx}" y="{cy - 4}" text-anchor="middle" font-size="21" font-weight="700" fill="#0f172a">{center_top}</text>
<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="11" fill="#94a3b8">{center_sub}</text></svg>"""


def line_svg(trend: list, units: list[str], colors: list[str]) -> str:
    W, H = 780, 300
    pl, pr, pt, pb = 62, 24, 20, 46
    dates = [t[0] for t in trend]
    series = [(units[i], colors[i], [t[1][i] for t in trend]) for i in range(len(units))]
    all_vals = [v for _, _, vals in series for v in vals if v is not None]
    lo, hi = min(all_vals), max(all_vals)
    span = max(hi - lo, 1.0)
    lo -= span * 0.15
    hi += span * 0.18
    n = len(dates)

    def x(i):
        return pl + (W - pl - pr) * i / (n - 1)

    def y(v):
        return pt + (H - pt - pb) * (1 - (v - lo) / (hi - lo))

    parts = []
    # 网格 + y 轴标签
    for k in range(5):
        gv = lo + (hi - lo) * k / 4
        gy = y(gv)
        parts.append(f'<line x1="{pl}" y1="{gy:.1f}" x2="{W - pr}" y2="{gy:.1f}" stroke="#eef2f7" stroke-width="1"/>')
        parts.append(f'<text x="{pl - 10}" y="{gy + 4:.1f}" text-anchor="end" font-size="11" fill="#94a3b8">{gv:,.0f}</text>')
    # x 轴日期（每 2 个显示一个）
    for i, d in enumerate(dates):
        if i % 2 == 0 or i == n - 1:
            parts.append(f'<text x="{x(i):.1f}" y="{H - pb + 24}" text-anchor="middle" font-size="11" fill="#94a3b8">{d[5:]}</text>')
    # 曲线 + 渐变面积
    defs = []
    for si, (name, color, vals) in enumerate(series):
        pts = [(x(i), y(v)) for i, v in enumerate(vals) if v is not None]
        path = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        area = (f"M{pts[0][0]:.1f},{H - pb} " +
                " ".join(f"L{px:.1f},{py:.1f}" for px, py in pts) +
                f" L{pts[-1][0]:.1f},{H - pb} Z")
        defs.append(
            f'<linearGradient id="g{si}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{color}" stop-opacity="0.22"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient>'
        )
        parts.append(f'<path d="{area}" fill="url(#g{si})"/>')
        parts.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
        for px, py in pts:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="#fff" stroke="{color}" stroke-width="2"/>')
    return f'<svg viewBox="0 0 {W} {H}" width="100%"><defs>{"".join(defs)}</defs>{"".join(parts)}</svg>'


ICON_BOLT = '<svg viewBox="0 0 24 24" width="20" height="20" fill="#fff"><path d="M13.5 2 5.5 13h5l-1 9 8-11h-5l1-9z"/></svg>'
ICON_HOME = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"><path d="M4 10.5 12 4l8 6.5V20h-5.5v-5h-5v5H4z"/></svg>'
ICON_GRID = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"><rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/></svg>'
ICON_LIST = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round"><path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4.5" cy="6" r="1.3" fill="{c}" stroke="none"/><circle cx="4.5" cy="12" r="1.3" fill="{c}" stroke="none"/><circle cx="4.5" cy="18" r="1.3" fill="{c}" stroke="none"/></svg>'
ICON_CHART = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round"><path d="M5 20V10M12 20V4M19 20v-7"/></svg>'
ICON_GEAR = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M12 3.5v2.2M12 18.3v2.2M20.5 12h-2.2M5.7 12H3.5M17.9 6.1l-1.6 1.6M7.7 16.3l-1.6 1.6M17.9 17.9l-1.6-1.6M7.7 7.7 6.1 6.1"/></svg>'


# --------------------------------------------------------------------------- HTML
def unit_card(name: str, d: dict, accent: str) -> str:
    fee = d["fee"] or 0
    if fee <= 0:
        pill = '<span class="pill bad">已欠费</span>'
    elif fee < 100:
        pill = '<span class="pill warn">余额偏低</span>'
    else:
        pill = '<span class="pill ok">余额充足</span>'
    days = f'预计可用约 <b>{d["days_left"]} 天</b>' if d["days_left"] else "预计可用 <b>--</b>"
    return f"""
    <div class="card unit-card" style="--accent:{accent}">
      <div class="unit-head">
        <div class="unit-avatar">{ICON_HOME.format(c=accent)}</div>
        <div class="unit-title"><div class="unit-name">{name}</div>{pill}</div>
        <div class="unit-fee"><span class="fee-num">{fmt(fee)}</span><span class="fee-unit">元</span></div>
      </div>
      <div class="unit-meta">剩余电量 <b>{fmt(d['kwh'])}</b> 度 · {days}</div>
      <div class="unit-stats">
        <div class="stat"><span>累计充值</span><b>{fmt(d['topup_sum'])} 元</b></div>
        <div class="stat"><span>累计用电</span><b>{fmt(d['delta_sum'])} 度</b></div>
        <div class="stat"><span>公摊电量</span><b>{fmt(d['common_sum'])} 度</b></div>
      </div>
    </div>"""


def metric_card(icon: str, label: str, value: str, sub: str, color: str) -> str:
    return f"""
      <div class="card metric">
        <div class="metric-icon" style="background:{color}1a;color:{color}">{icon}</div>
        <div><div class="metric-label">{label}</div><div class="metric-value">{value}</div><div class="metric-sub">{sub}</div></div>
      </div>"""


def recent_rows(data: dict) -> str:
    units = data["units"]
    rows = []
    for r in reversed(data["records"][-5:]):
        vals = {u.unit: u for u in r.units}
        topup_total = sum(u.topup for u in r.units)
        topup_txt = fmt(topup_total) if topup_total else "—"
        cells = "".join(
            f'<td class="num">{fmt(vals[u.unit].meter_value)}</td>'
            for u in r.units if u.unit in vals
        )
        rows.append(
            f'<tr><td class="date">{r.date}</td>{cells}'
            f'<td class="num">{fmt(r.property_kwh)}</td>'
            f'<td class="num">{fmt(r.common_kwh)}</td>'
            f'<td class="num money">{topup_txt}</td>'
            f'<td class="num strong">{fmt(r.total_fee)}</td></tr>'
        )
    return "".join(rows)


CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family:"Segoe UI","Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;
       background:#f5f7fb; color:#0f172a; -webkit-font-smoothing:antialiased; }
.app { display:flex; min-height:100vh; }

.sidebar { width:232px; background:#fff; border-right:1px solid #eef2f7;
           display:flex; flex-direction:column; padding:22px 14px; position:sticky; top:0; height:100vh; }
.brand { display:flex; align-items:center; gap:12px; padding:0 8px 20px; }
.logo { width:40px; height:40px; border-radius:12px; display:flex; align-items:center; justify-content:center;
        background:linear-gradient(135deg,#3b82f6,#2563eb); box-shadow:0 6px 14px rgba(37,99,235,.35); }
.brand-name { font-size:15px; font-weight:700; }
.brand-sub { font-size:11.5px; color:#94a3b8; margin-top:1px; }
.nav { display:flex; flex-direction:column; gap:4px; }
.nav-item { display:flex; align-items:center; gap:11px; padding:10px 12px; border-radius:10px;
            font-size:13.5px; color:#475569; font-weight:500; cursor:pointer; }
.nav-item.active { background:#eff5ff; color:#2563eb; font-weight:600; }
.nav-item:hover { background:#f6f8fb; }
.sidebar-footer { margin-top:auto; display:flex; flex-direction:column; gap:4px; }
.version { font-size:11px; color:#cbd5e1; padding:8px 12px 0; }

.main { flex:1; padding:26px 30px 34px; max-width:1180px; }
.topbar { display:flex; align-items:flex-end; justify-content:space-between; margin-bottom:20px; }
h1 { font-size:24px; font-weight:700; letter-spacing:.2px; }
.sub { font-size:12.5px; color:#94a3b8; margin-top:4px; }
.actions { display:flex; gap:10px; }
.btn { border:none; border-radius:10px; padding:9px 16px; font-size:13px; font-weight:600; cursor:pointer;
       font-family:inherit; }
.btn.primary { background:linear-gradient(135deg,#3b82f6,#2563eb); color:#fff; box-shadow:0 6px 16px rgba(37,99,235,.32); }
.btn.ghost { background:#fff; color:#475569; border:1px solid #e6ecf4; }

.card { background:#fff; border-radius:16px; border:1px solid #eef2f7;
        box-shadow:0 1px 2px rgba(15,23,42,.03), 0 10px 28px rgba(15,23,42,.05); }

.unit-cards { display:grid; grid-template-columns:1fr 1fr; gap:18px; }
.unit-card { padding:20px 22px; position:relative; overflow:hidden; }
.unit-card::before { content:""; position:absolute; inset:0 auto 0 0; width:4px; background:var(--accent); }
.unit-head { display:flex; align-items:center; gap:12px; }
.unit-avatar { width:42px; height:42px; border-radius:12px; display:flex; align-items:center; justify-content:center;
               background:color-mix(in srgb, var(--accent) 12%, white); }
.unit-name { font-size:14.5px; font-weight:700; }
.pill { display:inline-block; margin-top:4px; font-size:11px; font-weight:600; padding:2px 9px; border-radius:999px; }
.pill.ok { background:#e8f7f0; color:#0d9f6e; }
.pill.warn { background:#fff4e5; color:#d97706; }
.pill.bad { background:#fdecec; color:#dc2626; }
.unit-fee { margin-left:auto; text-align:right; }
.fee-num { font-size:31px; font-weight:750; color:var(--accent); letter-spacing:-.5px; font-variant-numeric:tabular-nums; }
.fee-unit { font-size:13px; color:#94a3b8; margin-left:4px; }
.unit-meta { font-size:13px; color:#64748b; margin:14px 0 16px; }
.unit-meta b { color:#0f172a; }
.unit-stats { display:grid; grid-template-columns:repeat(3,1fr); border-top:1px dashed #eef2f7; padding-top:14px; }
.stat span { display:block; font-size:11.5px; color:#94a3b8; margin-bottom:3px; }
.stat b { font-size:13.5px; font-weight:650; font-variant-numeric:tabular-nums; }

.metrics { display:grid; grid-template-columns:repeat(4,1fr); gap:18px; margin-top:18px; }
.metric { padding:16px 18px; display:flex; align-items:center; gap:13px; }
.metric-icon { width:40px; height:40px; border-radius:11px; display:flex; align-items:center;
               justify-content:center; font-size:17px; font-weight:700; flex:none; }
.metric-label { font-size:12px; color:#94a3b8; }
.metric-value { font-size:18px; font-weight:700; margin-top:2px; font-variant-numeric:tabular-nums; }
.metric-sub { font-size:11px; color:#cbd5e1; margin-top:2px; }

.charts-row { display:grid; grid-template-columns:1.55fr 1fr; gap:18px; margin-top:18px; }
.chart-card, .donut-card { padding:20px 22px; }
.card-title { font-size:14.5px; font-weight:700; }
.card-sub { font-size:12px; color:#94a3b8; margin-top:3px; }
.legend { display:flex; gap:16px; margin-top:6px; }
.legend span { display:flex; align-items:center; gap:6px; font-size:12px; color:#64748b; }
.dot { width:8px; height:8px; border-radius:50%; display:inline-block; }
.donut-wrap { display:flex; align-items:center; justify-content:center; margin-top:8px; }
.donut-legend { display:flex; flex-direction:column; gap:10px; margin-top:14px; }
.donut-legend .row { display:flex; align-items:center; gap:8px; font-size:12.5px; color:#475569; }
.donut-legend .row b { margin-left:auto; font-variant-numeric:tabular-nums; }

.table-card { margin-top:18px; padding:6px 0 6px; overflow:hidden; }
.table-head { padding:16px 22px 12px; }
table { width:100%; border-collapse:collapse; font-size:13px; }
thead th { text-align:left; font-size:12px; color:#94a3b8; font-weight:600; padding:9px 22px;
           border-bottom:1px solid #eef2f7; background:#fbfcfe; }
tbody td { padding:12px 22px; border-bottom:1px solid #f4f7fb; font-variant-numeric:tabular-nums; }
tbody tr:last-child td { border-bottom:none; }
tbody tr:hover td { background:#f8fafd; }
.date { color:#64748b; font-weight:600; }
.num { color:#334155; }
.money { color:#0d9f6e; font-weight:650; }
.strong { font-weight:700; color:#0f172a; }
th.right, td.right { text-align:right; }
"""


def render(data: dict) -> str:
    units = data["units"]
    colors = [BLUE, PURPLE]
    ud = data["unit_data"]
    last_r = data["records"][-1]

    cards = "".join(unit_card(u, ud[u], c) for u, c in zip(units, colors))

    metrics = "".join([
        metric_card("⚡", "最新物业报电量", f"{fmt(last_r.property_kwh)} 度", f"{data['last_date']} 上报", "#3b82f6"),
        metric_card("◍", "最新一期公共耗电", f"{fmt(last_r.common_kwh)} 度", "两户均摊各半", "#8b5cf6"),
        metric_card("¥", "剩余总电费", f"{fmt(data['total_fee'])} 元", "两户合计", "#0d9f6e"),
        metric_card("↗", "月均用电量", f"{fmt(data['monthly_use'])} 度", "两户合计估算", "#f59e0b"),
    ])

    trend_svg = line_svg(data["trend"], units, colors)
    donut = donut_svg(
        [(u, c, ud[u]["fee"]) for u, c in zip(units, colors)],
        f"{fmt(data['total_fee'])}", "剩余总电费 / 元",
    )
    donut_legend = "".join(
        f'<div class="row"><span class="dot" style="background:{c}"></span>{u}'
        f'<b>{fmt(ud[u]["fee"])} 元</b></div>'
        for u, c in zip(units, colors)
    )
    legend = "".join(
        f'<span><span class="dot" style="background:{c}"></span>{u}</span>'
        for u, c in zip(units, colors)
    )
    headers = "".join(f'<th class="right">{u} 电表读数</th>' for u in units)
    nav_icon = lambda tpl: tpl.format(c="currentColor")
    active_icon = lambda tpl: tpl.format(c="#2563eb")
    gray_icon = lambda tpl: tpl.format(c="#94a3b8")

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>电费管家 · 界面预览</title>
<style>{CSS}</style></head>
<body><div class="app">
  <aside class="sidebar">
    <div class="brand">
      <div class="logo">{ICON_BOLT}</div>
      <div><div class="brand-name">电费管家</div><div class="brand-sub">10-403 · 合租电费</div></div>
    </div>
    <nav class="nav">
      <div class="nav-item active">{active_icon(ICON_GRID)}概览</div>
      <div class="nav-item">{gray_icon(ICON_LIST)}明细记录</div>
      <div class="nav-item">{gray_icon(ICON_CHART)}数据图表</div>
    </nav>
    <div class="sidebar-footer">
      <div class="nav-item">{gray_icon(ICON_GEAR)}设置</div>
      <div class="version">v1.0 · 本地数据</div>
    </div>
  </aside>
  <main class="main">
    <header class="topbar">
      <div><h1>概览</h1><p class="sub">数据更新至 {data['last_date']} · 共 {len(data['records'])} 次抄表记录</p></div>
      <div class="actions">
        <button class="btn ghost">导出 Excel</button>
        <button class="btn primary">＋ 记一笔</button>
      </div>
    </header>
    <section class="unit-cards">{cards}</section>
    <section class="metrics">{metrics}</section>
    <section class="charts-row">
      <div class="card chart-card">
        <div class="card-title">余额趋势</div>
        <div class="card-sub">每次抄表后的剩余电费（元）</div>
        <div class="legend">{legend}</div>
        <div style="margin-top:10px">{trend_svg}</div>
      </div>
      <div class="card donut-card">
        <div class="card-title">余额构成</div>
        <div class="card-sub">两户剩余电费占比</div>
        <div class="donut-wrap">{donut}</div>
        <div class="donut-legend">{donut_legend}</div>
      </div>
    </section>
    <section class="card table-card">
      <div class="table-head"><div class="card-title">最近记录</div></div>
      <table>
        <thead><tr><th>日期</th>{headers}<th class="right">物业报电量</th><th class="right">公共耗电</th><th class="right">充值合计</th><th class="right">剩余总电费</th></tr></thead>
        <tbody>{recent_rows(data)}</tbody>
      </table>
    </section>
  </main>
</div></body></html>"""


def main():
    data = build_data()
    html = render(data)
    DOCS.mkdir(exist_ok=True)
    out = DOCS / "preview_web.html"
    out.write_text(html, encoding="utf-8")
    print("saved:", out)


if __name__ == "__main__":
    main()