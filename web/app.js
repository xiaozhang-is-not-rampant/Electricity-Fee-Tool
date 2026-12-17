/* 电费管家 v2.0 —— 前端逻辑（与 Python 通过 pywebview.api 通信） */

/* ------------------------------------------------ 工具函数 */
const COLORS = ["#3b82f6", "#8b5cf6", "#f59e0b", "#10b981"];

function colorFor(i) { return COLORS[i] || "#94a3b8"; }

function fmt(v, d = 2) {
  if (v === null || v === undefined || v === "" || isNaN(v)) return "";
  return Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}

function fmtG(v) {
  if (v === null || v === undefined || isNaN(v)) return "0";
  return String(+Number(v).toFixed(2));
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ------------------------------------------------ 应用主体 */
const App = {
  state: {
    units: [],
    price: 0.8,
    dbPath: "",
    records: [],
    dashboard: null,
    selectedId: null,
  },
  editing: null,
  _isInitial: false,
  _inputs: {},
  _previewSeq: 0,
  _previewTimer: null,

  /* ---------------------------- 通信 */
  async api(method, ...args) {
    if (!window.pywebview || !window.pywebview.api) throw new Error("应用桥接未就绪");
    return await window.pywebview.api[method](...args);
  },

  async init() {
    this.bindNav();
    document.getElementById("fDate").addEventListener("input", () => this.onFormInput());
    document.getElementById("fProperty").addEventListener("input", () => this.onFormInput());
    document.getElementById("confirmCancel").onclick = () => this.closeConfirm();
    let kicked = false;
    const kick = () => {
      if (kicked) return;
      kicked = true;
      this.loadAll();
    };
    if (window.pywebview && window.pywebview.api) {
      kick();
    } else {
      window.addEventListener("pywebviewready", kick);
      // 兜底：ready 事件若迟迟未到，轮询等待桥接对象出现
      let tries = 0;
      const timer = setInterval(() => {
        tries += 1;
        if (window.pywebview && window.pywebview.api) {
          clearInterval(timer);
          kick();
        } else if (tries >= 20) {
          clearInterval(timer);
          document.getElementById("ovSub").textContent = "加载失败：应用桥接未就绪";
        }
      }, 500);
    }
  },

  async loadAll(retried = false) {
    try {
      const s = await this.api("get_settings");
      this.state.units = s.units;
      this.state.price = s.price;
      this.state.dbPath = s.db_path;
      const r = await this.api("get_records");
      this.state.records = r.records || [];
      const d = await this.api("get_dashboard");
      this.state.dashboard = d;
      this.renderAll();
    } catch (err) {
      // 首次启动偶发桥接未就绪/超时：稍后自动重试一次
      if (!retried) {
        setTimeout(() => this.loadAll(true), 1200);
        return;
      }
      document.getElementById("ovSub").textContent = "加载失败：" + err.message;
      this.showToast("加载失败：" + err.message, "err");
    }
  },

  bindNav() {
    document.querySelectorAll(".nav-item[data-page]").forEach(el => {
      el.addEventListener("click", () => this.switchPage(el.dataset.page));
    });
  },

  switchPage(name) {
    document.querySelectorAll(".nav-item[data-page]").forEach(el =>
      el.classList.toggle("active", el.dataset.page === name));
    document.querySelectorAll(".page").forEach(el =>
      el.classList.toggle("active", el.id === "page-" + name));
    if (name === "records") this.renderRecordsTable();
    if (name === "charts") this.renderCharts();
    if (name === "settings") this.renderSettings();
  },

  renderAll() {
    this.renderDashboard();
    this.renderRecordsTable();
    this.renderCharts();
    this.renderSettings();
  },

  /* ---------------------------- 概览页 */
  renderDashboard() {
    const d = this.state.dashboard;
    const cards = document.getElementById("ovUnitCards");
    const metrics = document.getElementById("ovMetrics");
    const units = this.state.units;

    if (!d || d.empty) {
      document.getElementById("ovSub").textContent = "还没有记录，点击右上角「记一笔」开始";
      cards.innerHTML = `<div class="card unit-card" style="grid-column:1/-1"><div class="empty"><div class="big">⚡</div>暂无数据</div></div>`;
      metrics.innerHTML = "";
      document.getElementById("ovTrend").innerHTML = "";
      document.getElementById("ovDonut").innerHTML = "";
      document.getElementById("ovDonutLegend").innerHTML = "";
      document.getElementById("ovLegend").innerHTML = "";
      document.getElementById("ovRecent").innerHTML = "";
      return;
    }

    document.getElementById("ovSub").textContent =
      `数据更新至 ${d.last_date} · 共 ${d.record_count} 次抄表记录`;

    cards.innerHTML = units.map((un, i) => {
      const s = d.unit_stats[un];
      const fee = s.fee || 0;
      const pill = fee <= 0 ? '<span class="pill bad">已欠费</span>'
        : fee < 100 ? '<span class="pill warn">余额偏低</span>'
        : '<span class="pill ok">余额充足</span>';
      const days = s.days_left ? `预计可用约 <b>${s.days_left} 天</b>` : "预计可用 <b>--</b>";
      return `<div class="card unit-card" style="--accent:${colorFor(i)}">
        <div class="unit-head">
          <div class="unit-avatar"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="${colorFor(i)}" stroke-width="2" stroke-linejoin="round"><path d="M4 10.5 12 4l8 6.5V20h-5.5v-5h-5v5H4z"/></svg></div>
          <div class="unit-title"><div class="unit-name">${esc(un)}</div>${pill}</div>
          <div class="unit-fee"><span class="fee-num">${fmt(fee)}</span><span class="fee-unit">元</span></div>
        </div>
        <div class="unit-meta">剩余电量 <b>${fmt(s.kwh)}</b> 度 · ${days}</div>
        <div class="unit-stats">
          <div class="stat"><span>累计充值</span><b>${fmt(s.topup_sum)} 元</b></div>
          <div class="stat"><span>累计用电</span><b>${fmt(s.delta_sum)} 度</b></div>
          <div class="stat"><span>公摊电量</span><b>${fmt(s.common_sum)} 度</b></div>
        </div>
      </div>`;
    }).join("");

    metrics.innerHTML = `
      <div class="card metric"><div class="metric-icon" style="background:#3b82f61a;color:#3b82f6">⚡</div>
        <div><div class="metric-label">最新物业报电量</div><div class="metric-value">${fmt(d.last_property_kwh)} 度</div><div class="metric-sub">${d.last_date} 上报</div></div></div>
      <div class="card metric"><div class="metric-icon" style="background:#8b5cf61a;color:#8b5cf6">◍</div>
        <div><div class="metric-label">最新一期公共耗电</div><div class="metric-value">${fmt(d.last_common_kwh)} 度</div><div class="metric-sub">两户均摊各半</div></div></div>
      <div class="card metric"><div class="metric-icon" style="background:#0d9f6e1a;color:#0d9f6e">¥</div>
        <div><div class="metric-label">剩余总电费</div><div class="metric-value">${fmt(d.total_fee)} 元</div><div class="metric-sub">两户合计</div></div></div>
      <div class="card metric"><div class="metric-icon" style="background:#f59e0b1a;color:#f59e0b">↗</div>
        <div><div class="metric-label">月均用电量</div><div class="metric-value">${fmt(d.monthly_use, 1)} 度</div><div class="metric-sub">两户合计估算</div></div></div>`;

    // 余额趋势 + 环形
    const trend = d.trend;
    document.getElementById("ovLegend").innerHTML = units.map((un, i) =>
      `<span><span class="dot" style="background:${colorFor(i)}"></span>${esc(un)}</span>`).join("");
    document.getElementById("ovTrend").innerHTML = this.lineChart(trend, units);

    const items = units.map((un, i) => ({ name: un, color: colorFor(i), value: d.unit_stats[un].fee || 0 }));
    document.getElementById("ovDonut").innerHTML = this.donutChart(items, fmt(d.total_fee), "剩余总电费 / 元");
    document.getElementById("ovDonutLegend").innerHTML = items.map(it =>
      `<div class="row"><span class="dot" style="background:${it.color}"></span>${esc(it.name)}<b>${fmt(it.value)} 元</b></div>`).join("");

    // 最近记录（单行一条）
    const t = document.getElementById("ovRecent");
    const recs = this.state.records.slice(-5).reverse();
    const head = `<thead><tr><th>日期</th>${units.map(u => `<th class="r">${esc(u)} 读数</th>`).join("")}<th class="r">物业报电量</th><th class="r">公共耗电</th><th class="r">充值合计</th><th class="r">剩余总电费</th></tr></thead>`;
    const body = recs.map(r => {
      const topup = r.units.reduce((s, u) => s + (u.topup || 0), 0);
      return `<tr><td class="date-cell">${r.date}</td>
        ${units.map(un => `<td class="num">${fmt((r.units.find(u => u.unit === un) || {}).meter_value)}</td>`).join("")}
        <td class="num">${fmt(r.property_kwh)}</td>
        <td class="num">${fmt(r.common_kwh)}</td>
        <td class="num ${topup ? "money-green" : ""}">${topup ? fmt(topup) : "—"}</td>
        <td class="num strong">${fmt(r.total_fee)}</td></tr>`;
    }).join("");
    t.innerHTML = head + `<tbody>${body}</tbody>`;
  },

  /* ---------------------------- 明细记录页 */
  renderRecordsTable() {
    const t = document.getElementById("recTable");
    const recs = this.state.records;
    if (!recs.length) {
      t.innerHTML = `<tbody><tr><td><div class="empty"><div class="big">🗒</div>暂无记录，点击右上角「＋ 新增记录」</div></td></tr></tbody>`;
      this.syncButtons();
      return;
    }
    const COLS = ["时间", "户", "电表读数", "本期用电", "充值前电量", "充值前金额", "充值", "充值后金额", "物业报电量", "公共耗电", "充值后总电量", "剩余总电费"];
    const head = `<thead><tr>${COLS.map((c, i) => `<th class="${i >= 2 ? "r" : ""}">${c}</th>`).join("")}</tr></thead>`;
    const rows = [];
    for (const r of recs) {
      const n = r.units.length;
      r.units.forEach((u, ui) => {
        const cells = [];
        if (ui === 0) cells.push(`<td class="date-cell" rowspan="${n}">${r.date}</td>`);
        cells.push(`<td class="unit-cell"><span class="unit-tag"><i style="background:${colorFor(this.state.units.indexOf(u.unit))}"></i>${esc(u.unit)}</span></td>`);
        const vals = [fmt(u.meter_value), fmt(u.delta_kwh), fmt(u.balance_before_kwh), fmt(u.balance_before_fee), fmt(u.topup), fmt(u.balance_after_fee)];
        vals.forEach((v, k) => {
          const col = 2 + k;
          let cls = "num";
          if (r.is_initial && col !== 4 && col !== 7) cls += " dim";
          if (col === 4 && u.balance_before_kwh !== null && u.balance_before_kwh < 0) cls += " money-red";
          if (col === 7 && u.balance_after_fee !== null && u.balance_after_fee < 0) cls += " money-red";
          if (col === 6 && u.topup) cls += " money-green";
          cells.push(`<td class="${cls}">${v}</td>`);
        });
        if (ui === 0) {
          const merged = [fmt(r.property_kwh), fmt(r.common_kwh), fmt(r.total_after_kwh), fmt(r.total_fee)];
          merged.forEach((v, k) => {
            const strong = k === 3 ? " strong" : "";
            cells.push(`<td class="num${r.is_initial ? " dim" : ""}${strong}" rowspan="${n}">${v}</td>`);
          });
        }
        rows.push(`<tr class="selectable${this.state.selectedId === r.id ? " selected" : ""}" data-id="${r.id}">${cells.join("")}</tr>`);
      });
    }
    t.innerHTML = head + `<tbody>${rows.join("")}</tbody>`;
    t.querySelectorAll("tr.selectable").forEach(tr => {
      tr.addEventListener("click", () => {
        this.state.selectedId = +tr.dataset.id;
        this.syncSelection();
      });
      tr.addEventListener("dblclick", () => this.openRecordDialog(+tr.dataset.id));
    });
    this.syncButtons();
    document.getElementById("recSub").textContent = `共 ${recs.length} 次抄表 · 点击行选中，双击编辑`;
  },

  syncSelection() {
    document.querySelectorAll("#recTable tr.selectable").forEach(tr =>
      tr.classList.toggle("selected", +tr.dataset.id === this.state.selectedId));
    this.syncButtons();
  },

  syncButtons() {
    const has = this.state.records.some(r => r.id === this.state.selectedId);
    document.getElementById("recEditBtn").disabled = !has;
    document.getElementById("recDelBtn").disabled = !has;
  },

  editSelected() {
    const rec = this.state.records.find(r => r.id === this.state.selectedId);
    if (!rec) { this.showToast("请先选择一条记录", "err"); return; }
    this.openRecordDialog(rec.id);
  },

  deleteSelected() {
    const rec = this.state.records.find(r => r.id === this.state.selectedId);
    if (!rec) { this.showToast("请先选择一条记录", "err"); return; }
    if (rec.is_initial) { this.showToast("初始记录不能删除", "err"); return; }
    this.confirmDialog("删除确认", `确定删除 ${rec.date} 的记录吗？删除后其余记录将自动重算。`, async () => {
      const res = await this.api("delete_record", rec.id);
      if (!res.ok) { this.showToast(res.error, "err"); return; }
      this.state.records = res.records;
      this.state.selectedId = null;
      const d = await this.api("get_dashboard");
      this.state.dashboard = d;
      this.renderAll();
      this.showToast("已删除记录");
    }, "删除");
  },

  /* ---------------------------- 图表页 */
  renderCharts() {
    const d = this.state.dashboard;
    if (!d || d.empty) {
      ["chTrend", "chDonut", "chUsage", "chCommon"].forEach(id => document.getElementById(id).innerHTML = '<div class="empty">暂无数据</div>');
      return;
    }
    const units = this.state.units;
    const trend = d.trend;
    document.getElementById("chLegend").innerHTML = units.map((un, i) =>
      `<span><span class="dot" style="background:${colorFor(i)}"></span>${esc(un)}</span>`).join("");
    document.getElementById("chTrend").innerHTML = this.lineChart(trend, units, 780, 320);

    const items = units.map((un, i) => ({ name: un, color: colorFor(i), value: d.unit_stats[un].fee || 0 }));
    document.getElementById("chDonut").innerHTML = this.donutChart(items, fmt(d.total_fee), "剩余总电费 / 元");
    document.getElementById("chDonutLegend").innerHTML = items.map(it =>
      `<div class="row"><span class="dot" style="background:${it.color}"></span>${esc(it.name)}<b>${fmt(it.value)} 元</b></div>`).join("");

    // 每期用电对比（跳过初始记录）
    const normal = this.state.records.filter(r => !r.is_initial);
    const labels = normal.map(r => r.date.slice(5));
    const series = units.map((un, i) => ({
      name: un, color: colorFor(i),
      vals: normal.map(r => { const u = r.units.find(x => x.unit === un); return u && u.delta_kwh != null ? u.delta_kwh : 0; }),
    }));
    document.getElementById("chUsage").innerHTML = this.barChart(labels, series, 780, 280);

    // 公共耗电
    const common = this.state.records.filter(r => !r.is_initial && r.common_kwh != null);
    document.getElementById("chCommon").innerHTML = this.simpleBars(
      common.map(r => r.date.slice(5)), common.map(r => r.common_kwh), "#8b5cf6", 460, 280);
  },

  /* ---------------------------- SVG 图表 */
  lineChart(trend, units, W = 780, H = 300) {
    if (!trend || !trend.length) return "";
    const pl = 62, pr = 24, pt = 20, pb = 46;
    const dates = trend.map(t => t[0]);
    const series = units.map((un, i) => ({ name: un, color: colorFor(i), vals: trend.map(t => t[1][i]) }));
    const all = series.flatMap(s => s.vals).filter(v => v !== null && v !== undefined);
    let lo = Math.min(...all), hi = Math.max(...all);
    const span0 = Math.max(hi - lo, 1);
    lo -= span0 * 0.15; hi += span0 * 0.18;
    const n = dates.length;
    const x = i => pl + (W - pl - pr) * (n === 1 ? 0.5 : i / (n - 1));
    const y = v => pt + (H - pt - pb) * (1 - (v - lo) / (hi - lo));
    const parts = [], defs = [];
    for (let k = 0; k < 5; k++) {
      const gv = lo + (hi - lo) * k / 4, gy = y(gv);
      parts.push(`<line x1="${pl}" y1="${gy.toFixed(1)}" x2="${W - pr}" y2="${gy.toFixed(1)}" stroke="#eef2f7"/>`);
      parts.push(`<text x="${pl - 10}" y="${(gy + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#94a3b8">${Math.round(gv).toLocaleString()}</text>`);
    }
    dates.forEach((d, i) => {
      if (i % 2 === 0 || i === n - 1)
        parts.push(`<text x="${x(i).toFixed(1)}" y="${H - pb + 24}" text-anchor="middle" font-size="11" fill="#94a3b8">${d.slice(5)}</text>`);
    });
    series.forEach((s, si) => {
      const pts = s.vals.map((v, i) => [x(i), y(v)]);
      const path = pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
      const area = `M${pts[0][0].toFixed(1)},${H - pb} ` + pts.map(p => `L${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ") + ` L${pts[pts.length - 1][0].toFixed(1)},${H - pb} Z`;
      defs.push(`<linearGradient id="lg${si}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${s.color}" stop-opacity="0.2"/><stop offset="1" stop-color="${s.color}" stop-opacity="0"/></linearGradient>`);
      parts.push(`<path d="${area}" fill="url(#lg${si})"/>`);
      parts.push(`<polyline points="${path}" fill="none" stroke="${s.color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>`);
      pts.forEach((p, i) => {
        parts.push(`<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.2" fill="#fff" stroke="${s.color}" stroke-width="2"><title>${dates[i]} · ${esc(s.name)}: ${fmt(s.vals[i])} 元</title></circle>`);
      });
    });
    return `<svg viewBox="0 0 ${W} ${H}" width="100%"><defs>${defs.join("")}</defs>${parts.join("")}</svg>`;
  },

  donutChart(items, centerTop, centerSub) {
    const total = items.reduce((s, it) => s + Math.max(it.value, 0), 0) || 1;
    const r = 62, cx = 90, cy = 90, circ = 2 * Math.PI * r;
    let offset = 0;
    const segs = items.map(it => {
      const len = circ * Math.max(it.value, 0) / total;
      const seg = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${it.color}" stroke-width="20"
        stroke-linecap="round" stroke-dasharray="${(len - 6).toFixed(2)} ${(circ - len + 6).toFixed(2)}"
        stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"><title>${esc(it.name)}: ${fmt(it.value)} 元</title></circle>`;
      offset += len;
      return seg;
    }).join("");
    return `<svg viewBox="0 0 180 180" width="180" height="180">${segs}
      <text x="${cx}" y="${cy - 4}" text-anchor="middle" font-size="21" font-weight="700" fill="#0f172a">${centerTop}</text>
      <text x="${cx}" y="${cy + 18}" text-anchor="middle" font-size="11" fill="#94a3b8">${centerSub}</text></svg>`;
  },

  barChart(labels, series, W = 780, H = 280) {
    const pl = 46, pr = 20, pt = 16, pb = 40;
    const n = labels.length;
    if (!n) return '<div class="empty">暂无数据</div>';
    const all = series.flatMap(s => s.vals).map(v => Math.max(v, 0));
    const hi = Math.max(...all, 1) * 1.15;
    const innerW = W - pl - pr, groupW = innerW / n, barW = Math.min(groupW * 0.3, 26);
    const y0 = H - pb;
    const y = v => pt + (y0 - pt) * (1 - Math.max(v, 0) / hi);
    const parts = [];
    for (let k = 0; k < 4; k++) {
      const gv = hi * k / 3, gy = y(gv);
      parts.push(`<line x1="${pl}" y1="${gy.toFixed(1)}" x2="${W - pr}" y2="${gy.toFixed(1)}" stroke="#eef2f7"/>`);
      parts.push(`<text x="${pl - 8}" y="${(gy + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#94a3b8">${Math.round(gv)}</text>`);
    }
    labels.forEach((d, i) => {
      const cx = pl + groupW * (i + 0.5);
      series.forEach((s, si) => {
        const bx = cx + (si - (series.length - 1) / 2) * (barW + 4) - barW / 2;
        const v = Math.max(s.vals[i] || 0, 0);
        const by = y(v), bh = y0 - by;
        parts.push(`<rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(bh, 0).toFixed(1)}" rx="4" fill="${s.color}" opacity="0.9"><title>${d} · ${esc(s.name)}: ${fmt(v)} 度</title></rect>`);
      });
      parts.push(`<text x="${cx.toFixed(1)}" y="${H - pb + 22}" text-anchor="middle" font-size="10.5" fill="#94a3b8">${d}</text>`);
    });
    return `<svg viewBox="0 0 ${W} ${H}" width="100%">${parts.join("")}</svg>`;
  },

  simpleBars(labels, values, color, W = 460, H = 280) {
    const n = labels.length;
    if (!n) return '<div class="empty">暂无数据</div>';
    const pl = 40, pr = 16, pt = 16, pb = 40;
    const hi = Math.max(...values.map(v => Math.max(v, 0)), 1) * 1.15;
    const innerW = W - pl - pr, groupW = innerW / n, barW = Math.min(groupW * 0.55, 30);
    const y0 = H - pb;
    const y = v => pt + (y0 - pt) * (1 - Math.max(v, 0) / hi);
    const parts = [];
    for (let k = 0; k < 4; k++) {
      const gv = hi * k / 3, gy = y(gv);
      parts.push(`<line x1="${pl}" y1="${gy.toFixed(1)}" x2="${W - pr}" y2="${gy.toFixed(1)}" stroke="#eef2f7"/>`);
      parts.push(`<text x="${pl - 8}" y="${(gy + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#94a3b8">${gv.toFixed(1)}</text>`);
    }
    labels.forEach((d, i) => {
      const cx = pl + groupW * (i + 0.5);
      const v = Math.max(values[i] || 0, 0);
      const by = y(v), bh = y0 - by;
      parts.push(`<rect x="${(cx - barW / 2).toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(bh, 0).toFixed(1)}" rx="5" fill="${color}" opacity="0.88"><title>${d}: ${fmt(v)} 度</title></rect>`);
      parts.push(`<text x="${cx.toFixed(1)}" y="${H - pb + 22}" text-anchor="middle" font-size="10.5" fill="#94a3b8">${d}</text>`);
    });
    return `<svg viewBox="0 0 ${W} ${H}" width="100%">${parts.join("")}</svg>`;
  },

  /* ---------------------------- 设置页 */
  renderSettings() {
    document.getElementById("setPrice").value = this.state.price;
    document.getElementById("setUnits").innerHTML = this.state.units.map((un, i) =>
      `<label class="field">户名 ${i + 1}
        <input class="setUnit" data-i="${i}" value="${esc(un)}" style="width:180px">
      </label>`).join("");
    document.getElementById("dataPath").textContent = "数据文件：" + this.state.dbPath;
  },

  async savePrice() {
    const v = parseFloat(document.getElementById("setPrice").value);
    if (!isFinite(v) || v <= 0) { this.showToast("请输入大于 0 的单价", "err"); return; }
    const res = await this.api("set_settings", { price: v });
    if (!res.ok) { this.showToast(res.error, "err"); return; }
    this.state.price = res.price;
    this.showToast("单价已保存，新增记录将使用新单价");
  },

  async saveUnits() {
    const units = Array.from(document.querySelectorAll(".setUnit")).map(el => el.value.trim());
    if (units.some(u => !u)) { this.showToast("户名不能为空", "err"); return; }
    if (new Set(units).size !== units.length) { this.showToast("户名不能重复", "err"); return; }
    const res = await this.api("set_settings", { units });
    if (!res.ok) { this.showToast(res.error, "err"); return; }
    this.state.units = res.units;
    await this.loadAll();
    this.showToast("户名已保存");
  },

  /* ---------------------------- 记录弹窗 */
  openRecordDialog(recordId) {
    const rec = recordId != null ? this.state.records.find(r => r.id === recordId) : null;
    if (recordId != null && !rec) { this.showToast("记录不存在", "err"); return; }
    this.editing = rec;
    this._isInitial = rec ? rec.is_initial : this.state.records.length === 0;

    document.getElementById("modalTitle").textContent = rec ? "编辑记录" : "新增记录";
    document.getElementById("fDate").value = rec ? rec.date : new Date().toISOString().slice(0, 10);
    document.getElementById("fProperty").value = rec ? rec.property_kwh : "";

    const last = this.state.records[this.state.records.length - 1];
    const wrap = document.getElementById("fUnits");
    this._inputs = {};
    wrap.innerHTML = this.state.units.map((un, i) => {
      const u = rec ? rec.units.find(x => x.unit === un) : null;
      const prevMeter = (!rec && last) ? (last.units.find(x => x.unit === un) || {}).meter_value : null;
      const meterPh = prevMeter != null ? `上次 ${fmtG(prevMeter)}` : "上次读数";
      return `<div class="unit-form">
        <h3><i style="background:${colorFor(i)}"></i>${esc(un)}</h3>
        <label class="field">电表读数（度）
          <input type="number" step="0.001" data-k="meter" data-u="${esc(un)}" value="${u && u.meter_value != null ? u.meter_value : ""}" placeholder="${meterPh}">
        </label>
        ${this._isInitial ? `<label class="field">初始剩余电量（度）
          <input type="number" step="0.001" data-k="g" data-u="${esc(un)}" value="${u && u.balance_before_kwh != null ? u.balance_before_kwh : ""}" placeholder="合计须等于物业报电量">
        </label>` : ""}
        <label class="field">充值数额（元）
          <input type="number" step="0.01" data-k="topup" data-u="${esc(un)}" value="${u && u.topup ? u.topup : ""}" placeholder="未充值留空">
        </label>
      </div>`;
    }).join("");

    this._inputs = {};
    wrap.querySelectorAll("input").forEach(inp => {
      const un = inp.dataset.u;
      this._inputs[un] = this._inputs[un] || {};
      this._inputs[un][inp.dataset.k] = inp;
      inp.addEventListener("input", () => this.onFormInput());
    });

    document.getElementById("fWarn").textContent = "";
    document.getElementById("recordModal").classList.add("show");
    this.updatePreview();
  },

  closeRecordDialog() {
    document.getElementById("recordModal").classList.remove("show");
    this.editing = null;
  },

  onFormInput() {
    clearTimeout(this._previewTimer);
    this._previewTimer = setTimeout(() => this.updatePreview(), 260);
  },

  collectForm() {
    const date = document.getElementById("fDate").value;
    if (!date) return { error: "请填写抄表日期" };
    const propRaw = document.getElementById("fProperty").value.trim();
    if (propRaw === "" || !isFinite(parseFloat(propRaw))) return { error: "请填写物业报剩余电量" };
    const units = [];
    for (const un of this.state.units) {
      const box = this._inputs[un] || {};
      const meterRaw = (box.meter?.value || "").trim();
      if (meterRaw === "" || !isFinite(parseFloat(meterRaw))) return { error: `请填写「${un}」的电表读数` };
      let g = null;
      if (this._isInitial) {
        const gRaw = (box.g?.value || "").trim();
        if (gRaw === "" || !isFinite(parseFloat(gRaw))) return { error: `请填写「${un}」的初始剩余电量` };
        g = parseFloat(gRaw);
      }
      const topRaw = (box.topup?.value || "").trim();
      units.push({
        unit: un,
        meter_value: parseFloat(meterRaw),
        topup: topRaw === "" ? 0 : (parseFloat(topRaw) || 0),
        balance_before_kwh: g,
      });
    }
    return {
      payload: {
        id: this.editing ? this.editing.id : null,
        date,
        property_kwh: parseFloat(propRaw),
        is_initial: this._isInitial,
        units,
      },
    };
  },

  async updatePreview() {
    const { error, payload } = this.collectForm();
    const pre = document.getElementById("fPreview");
    const warn = document.getElementById("fWarn");
    if (error) { pre.textContent = error; warn.textContent = ""; return; }
    const seq = ++this._previewSeq;
    const res = await this.api("preview_record", payload);
    if (seq !== this._previewSeq) return;
    if (!res.ok) { pre.textContent = "无法计算：" + res.error; warn.textContent = ""; return; }
    pre.textContent = this.previewText(res.preview);
    warn.textContent = (res.warnings || []).join("；");
  },

  previewText(rec) {
    const lines = [];
    if (rec.is_initial) {
      lines.push("【初始记录】直接填入各户初始剩余电量，合计须等于物业报电量");
    } else {
      lines.push(`公共区域耗电 F = ${fmt(rec.common_kwh)} 度（两户均摊）`);
    }
    for (const u of rec.units) {
      if (rec.is_initial) {
        lines.push(`${u.unit}: 初始剩余 ${fmt(u.balance_before_kwh)} 度 ≈ ${fmt(u.balance_before_fee)} 元 | 充值 ${fmtG(u.topup)} 元 | 充值后剩余 ${fmt(u.balance_after_fee)} 元`);
      } else {
        lines.push(`${u.unit}: 本期用电 ${fmt(u.delta_kwh)} 度 | 充值前剩余 ${fmt(u.balance_before_kwh)} 度 ≈ ${fmt(u.balance_before_fee)} 元 | 充值 ${fmtG(u.topup)} 元 | 充值后剩余 ${fmt(u.balance_after_fee)} 元`);
      }
    }
    lines.push(`充值后总剩余电量 K = ${fmt(rec.total_after_kwh)} 度 ｜ 剩余总电费 I = ${fmt(rec.total_fee)} 元`);
    return lines.join("\n");
  },

  async saveRecord() {
    const { error, payload } = this.collectForm();
    if (error) { this.showToast(error, "err"); return; }
    const pre = await this.api("preview_record", payload);
    if (!pre.ok) {
      document.getElementById("fWarn").textContent = pre.error;
      this.showToast("无法保存：" + pre.error, "err");
      return;
    }
    const doSave = async () => {
      const res = await this.api("save_record", payload);
      if (!res.ok) { this.showToast("保存失败：" + res.error, "err"); return; }
      this.state.records = res.records;
      this.closeRecordDialog();
      const d = await this.api("get_dashboard");
      this.state.dashboard = d;
      this.renderAll();
      this.showToast("已保存");
    };
    if (pre.warnings && pre.warnings.length) {
      this.confirmDialog("确认保存", "存在以下提示：\n\n• " + pre.warnings.join("\n• ") + "\n\n仍要保存吗？", doSave, "仍要保存");
    } else {
      doSave();
    }
  },

  /* ---------------------------- 导出 / 确认 / 提示 */
  async exportExcel() {
    const res = await this.api("export_excel");
    if (!res.ok) { this.showToast(res.error, "err"); return; }
    if (res.cancelled) return;
    this.showToast("已导出到：" + res.path);
  },

  confirmDialog(title, text, onOk, okText = "确定") {
    document.getElementById("confirmTitle").textContent = title;
    document.getElementById("confirmText").textContent = text;
    const ok = document.getElementById("confirmOk");
    ok.textContent = okText;
    ok.onclick = () => { this.closeConfirm(); onOk(); };
    document.getElementById("confirmModal").classList.add("show");
  },

  closeConfirm() {
    document.getElementById("confirmModal").classList.remove("show");
  },

  showToast(text, type = "ok") {
    const box = document.getElementById("toasts");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.innerHTML = `<span class="t-icon">${type === "ok" ? "✓" : type === "err" ? "!" : "i"}</span><span>${esc(text)}</span>`;
    box.appendChild(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 300); }, type === "err" ? 4200 : 3000);
  },
};

document.addEventListener("DOMContentLoaded", () => App.init());