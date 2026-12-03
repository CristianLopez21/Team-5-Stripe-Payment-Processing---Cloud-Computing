/* Small SVG chart kit for the dashboard: scatter over time, multi-line, horizontal bars, sparkline.
   No dependencies. Colors come from CSS variables so light/dark themes stay in one place. */
"use strict";

const Charts = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const tip = () => document.getElementById("tooltip");

  function el(tag, attrs = {}, parent) {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (parent) parent.appendChild(node);
    return node;
  }

  function showTip(evt, html) {
    const t = tip();
    t.innerHTML = html;
    t.hidden = false;
    const pad = 14, w = t.offsetWidth, h = t.offsetHeight;
    let x = evt.clientX + pad, y = evt.clientY + pad;
    if (x + w > window.innerWidth - 8) x = evt.clientX - w - pad;
    if (y + h > window.innerHeight - 8) y = evt.clientY - h - pad;
    t.style.left = x + "px";
    t.style.top = y + "px";
  }
  const hideTip = () => { tip().hidden = true; };

  /* "nice" axis ticks */
  function ticks(min, max, count = 5) {
    if (max === min) max = min + 1;
    const raw = (max - min) / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
    const out = [];
    const last = Math.ceil(max / step - 1e-9) * step;
    for (let v = Math.floor(min / step) * step; v <= last + step * 0.001; v += step) out.push(+v.toFixed(10));
    return out;
  }

  function fmt(v) {
    if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + " M";
    if (Math.abs(v) >= 1e4) return (v / 1e3).toFixed(0) + " k";
    return Number.isInteger(v) ? String(v) : v.toFixed(1);
  }

  function frame(container, { width, height = 300, xMin, xMax, yMin, yMax, xTitle, yTitle }) {
    container.innerHTML = "";
    container.classList.add("chart");
    width = width || Math.max(480, Math.round(container.clientWidth || 900));
    const m = { l: 56, r: 16, t: 26, b: 38 };
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" }, container);
    const xt = ticks(xMin, xMax), yt = ticks(yMin, yMax);
    const x0 = xt[0], x1 = Math.max(xt[xt.length - 1], xMax), y0 = Math.min(0, yt[0]), y1 = yt[yt.length - 1];
    const sx = (v) => m.l + ((v - x0) / (x1 - x0 || 1)) * (width - m.l - m.r);
    const sy = (v) => height - m.b - ((v - y0) / (y1 - y0 || 1)) * (height - m.t - m.b);
    const g = el("g", {}, svg);
    for (const v of yt) {
      el("line", { class: "gridline", x1: m.l, x2: width - m.r, y1: sy(v), y2: sy(v) }, g);
      el("text", { class: "tick", x: m.l - 6, y: sy(v) + 4, "text-anchor": "end" }, g).textContent = fmt(v);
    }
    for (const v of xt) {
      el("text", { class: "tick", x: sx(v), y: height - m.b + 16, "text-anchor": "middle" }, g).textContent = fmt(v);
    }
    el("line", { class: "axis", x1: m.l, x2: width - m.r, y1: sy(y0), y2: sy(y0) }, g);
    if (xTitle) el("text", { class: "title", x: width - m.r, y: height - 4, "text-anchor": "end" }, g).textContent = xTitle;
    if (yTitle) el("text", { class: "title", x: 4, y: 10, "text-anchor": "start" }, g).textContent = "↑ " + yTitle;
    return { svg, sx, sy, m, width, height, x0, x1, y0, y1 };
  }

  function legend(container, items) {
    const div = document.createElement("div");
    div.className = "legend";
    div.innerHTML = items.map((i) => `<span><i style="background:${i.color}"></i>${i.label}</span>`).join("");
    container.prepend(div);
  }

  /* Vertical shaded bands, e.g. the fault window of a chaos run. bands: [{from, to, label}] */
  function drawBands(f, bands = []) {
    for (const b of bands) {
      const x = f.sx(Math.max(b.from, f.x0)), w = f.sx(Math.min(b.to, f.x1)) - x;
      if (w <= 0) continue;
      el("rect", { class: "band", x, y: f.m.t, width: w, height: f.height - f.m.t - f.m.b }, f.svg.firstChild);
      el("text", { class: "band-label", x: x + 4, y: f.m.t - 4 }, f.svg).textContent = b.label;
    }
  }

  /* points: [{x, y, group, html}] ; groups: [{key, label, color}] */
  function scatter(container, points, { groups, xTitle, yTitle, bands, height = 300 }) {
    if (!points.length) { container.innerHTML = '<p class="empty">Sin datos.</p>'; return; }
    const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
    const f = frame(container, { height, xMin: Math.min(...xs), xMax: Math.max(...xs), yMin: 0, yMax: Math.max(...ys),
      xTitle, yTitle });
    drawBands(f, bands);
    const colors = Object.fromEntries(groups.map((g) => [g.key, g.color]));
    const r = points.length > 2000 ? 2.5 : 4;
    for (const p of points) {
      const c = el("circle", { class: "dot", cx: f.sx(p.x), cy: f.sy(p.y), r, fill: colors[p.group] || css("--neutral") }, f.svg);
      c.addEventListener("mousemove", (e) => showTip(e, p.html));
      c.addEventListener("mouseleave", hideTip);
    }
    const present = new Set(points.map((p) => p.group));
    legend(container, groups.filter((g) => present.has(g.key)));
  }

  /* series: [{label, color, points:[{x,y}]}] — crosshair tooltip with every series at the hovered x */
  function lines(container, series, { xTitle, yTitle, bands, height = 280 }) {
    const all = series.flatMap((s) => s.points);
    if (!all.length) { container.innerHTML = '<p class="empty">Sin datos.</p>'; return; }
    const f = frame(container, { height, xMin: Math.min(...all.map((p) => p.x)), xMax: Math.max(...all.map((p) => p.x)),
      yMin: 0, yMax: Math.max(1, ...all.map((p) => p.y)), xTitle, yTitle });
    drawBands(f, bands);
    for (const s of series) {
      const d = s.points.map((p, i) => `${i ? "L" : "M"}${f.sx(p.x).toFixed(1)},${f.sy(p.y).toFixed(1)}`).join("");
      el("path", { class: "line", d, stroke: s.color }, f.svg);
    }
    const cross = el("line", { class: "crosshair", y1: f.m.t, y2: f.height - f.m.b, visibility: "hidden" }, f.svg);
    const hit = el("rect", { x: f.m.l, y: f.m.t, width: f.width - f.m.l - f.m.r, height: f.height - f.m.t - f.m.b,
      fill: "transparent" }, f.svg);
    const xsSorted = [...new Set(all.map((p) => p.x))].sort((a, b) => a - b);
    hit.addEventListener("mousemove", (e) => {
      const box = f.svg.getBoundingClientRect();
      const px = ((e.clientX - box.left) / box.width) * f.width;
      const xv = f.x0 + ((px - f.m.l) / (f.width - f.m.l - f.m.r)) * (f.x1 - f.x0);
      const near = xsSorted.reduce((a, b) => (Math.abs(b - xv) < Math.abs(a - xv) ? b : a), xsSorted[0]);
      cross.setAttribute("x1", f.sx(near)); cross.setAttribute("x2", f.sx(near)); cross.setAttribute("visibility", "visible");
      const rows = series.map((s) => {
        const p = s.points.find((q) => q.x === near);
        return p ? `<div><i style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${s.color}"></i> ${s.label}: <b>${fmt(p.y)}</b></div>` : "";
      }).join("");
      showTip(e, `<div class="muted">${xTitle || "x"} = ${fmt(near)}</div>${rows}`);
    });
    hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
    legend(container, series.map((s) => ({ label: s.label, color: s.color })));
  }

  /* items: [{label, value, color, title}] */
  function bars(container, items, { unit = "" } = {}) {
    const max = Math.max(1, ...items.map((i) => i.value));
    container.innerHTML = `<div class="bars">${items.map((i, k) => `
      <div class="bar-row" data-k="${k}">
        <span>${i.label}</span>
        <div class="track"><div class="fill" style="width:${(i.value / max) * 100}%;background:${i.color}"></div></div>
        <span class="val">${i.value.toLocaleString("es")}${unit}</span>
      </div>`).join("")}</div>`;
    container.querySelectorAll(".bar-row").forEach((row) => {
      const i = items[row.dataset.k];
      row.addEventListener("mousemove", (e) => showTip(e, i.title || `<b>${i.label}</b>: ${i.value}`));
      row.addEventListener("mouseleave", hideTip);
    });
  }

  function sparkline(container, values, color) {
    container.innerHTML = "";
    const w = 220, h = 40;
    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, width: "100%", height: h }, container);
    if (values.length < 2) return;
    const max = Math.max(1, ...values);
    const d = values.map((v, i) => `${i ? "L" : "M"}${((i / (values.length - 1)) * w).toFixed(1)},${(h - 3 - (v / max) * (h - 6)).toFixed(1)}`).join("");
    el("path", { d, fill: "none", stroke: color, "stroke-width": 2 }, svg);
  }

  function percentile(sorted, p) {
    if (!sorted.length) return NaN;
    const idx = Math.min(sorted.length - 1, Math.max(0, Math.ceil((p / 100) * sorted.length) - 1));
    return sorted[idx];
  }

  return { el, scatter, lines, bars, sparkline, percentile, showTip, hideTip, css, fmt };
})();
