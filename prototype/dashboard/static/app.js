/* T5 dashboard: single-page app over the JSON API of dashboard/server.py. */
"use strict";

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (minor, cur = "USD") => `${(Number(minor) / 100).toLocaleString("es", { minimumFractionDigits: 2 })} ${cur}`;
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : "k-" + Date.now() + "-" + Math.random().toString(16).slice(2));
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString("es", { hour12: false }) + "." + String(new Date(iso).getMilliseconds()).padStart(3, "0") : "—");
const int = (v) => String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");   // 20 666 (narrow space)
const ms = (a, b) => (a && b ? `${int(new Date(b) - new Date(a))} ms` : "—");

/* One JSON log line -> "LEVEL fn  msg  key=value …" (falls back to the raw line). */
function logLine(l) {
  const t = new Date(l.ts).toLocaleTimeString("es", { hour12: false });
  try {
    const j = JSON.parse(l.message);
    const { ts, level, fn, msg, ...rest } = j;
    const extra = Object.entries(rest).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join("  ");
    return `${t}  ${(level || "").padEnd(7)} ${(fn || l.function).padEnd(18)} ${msg || ""}  ${extra}`;
  } catch { return `${t}  ${l.message}`; }
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.body ? "POST" : "GET",
    headers: opts.body ? { "Content-Type": "application/json" } : {},
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

/* ---------- semantics shared by every view ---------- */
const STATUS = {
  authorized: { cls: "good", label: "authorized", color: "--good" },
  pending: { cls: "warning", label: "pending", color: "--warning" },
  requires_review: { cls: "serious", label: "requires_review", color: "--serious" },
  failed: { cls: "critical", label: "failed", color: "--critical" },
  processing: { cls: "", label: "processing", color: "--neutral" },
  created: { cls: "", label: "created", color: "--neutral" },
};
const badge = (status) => `<span class="badge ${STATUS[status]?.cls || ""}">${esc(status)}</span>`;
const httpClass = (code) => (code >= 200 && code < 300 ? "good" : code >= 500 || code === 0 ? "critical" : "warning");
const httpBadge = (code) => `<span class="badge ${httpClass(code)}">HTTP ${code || "error"}</span>`;

/* ===================================================================== tabs */
const views = {};
let current = "overview";
function show(tab) {
  current = tab;
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".tab").forEach((s) => s.classList.toggle("active", s.id === "tab-" + tab));
  history.replaceState(null, "", "#" + tab);
  views[tab]?.enter?.();
}
$("#tabs").addEventListener("click", (e) => e.target.dataset.tab && show(e.target.dataset.tab));
document.addEventListener("click", (e) => {
  const goto = e.target.closest("[data-goto]");
  if (goto) { e.preventDefault(); show(goto.dataset.goto); }
});

window.addEventListener("hashchange", () => {
  const tab = location.hash.slice(1);
  if (tab !== current && document.getElementById("tab-" + tab)) show(tab);
});

/* theme toggle: OS default, then explicit choice */
$("#theme").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "light" : "dark";
  localStorage.setItem("t5-theme", document.documentElement.dataset.theme);
  views[current]?.enter?.();
});
if (localStorage.getItem("t5-theme")) document.documentElement.dataset.theme = localStorage.getItem("t5-theme");

/* ===================================================================== health */
async function refreshHealth() {
  try {
    const h = await api("/api/health");
    const pill = (ok, label, title) => `<span class="pill ${ok ? "ok" : "bad"}" title="${esc(title)}">${label}</span>`;
    $("#health").innerHTML =
      pill(h.floci, "Floci :4566", "Emulador AWS") + pill(h.postgres, "PostgreSQL", "contenedor t5-postgres") +
      pill(h.api, "API Gateway", h.api_base) + pill(h.webhook_receiver, "Webhook :8080", "receptor de webhooks de prueba");
  } catch (e) {
    $("#health").innerHTML = `<span class="pill bad">dashboard sin conexión</span>`;
  }
}
refreshHealth();
setInterval(refreshHealth, 15000);

/* ===================================================================== overview */
const ARCH = {
  /* grid: columns x = 10 / 140 / 285 / 470 / 660 / 845 ; rows y = 40 / 180 / 320 / 420 */
  nodes: [
    { id: "client", x: 10, y: 180, w: 100, h: 56, label: "Cliente", sub: "curl / dashboard", tab: "create" },
    { id: "apigw", x: 140, y: 180, w: 115, h: 56, label: "API Gateway", sub: "REST · dev", tab: "create" },
    { id: "payment_api", x: 285, y: 180, w: 140, h: 56, label: "λ payment-api", sub: "orquestador", kind: "fn", tab: "logs" },
    { id: "idem", x: 140, y: 40, w: 115, h: 56, label: "DynamoDB", sub: "idempotency", kind: "data", tab: "payments" },
    { id: "fraud", x: 285, y: 40, w: 140, h: 56, label: "λ fraud-scoring", sub: "allow/review/block", kind: "fn", tab: "logs" },
    { id: "bank", x: 140, y: 320, w: 115, h: 56, label: "λ bank-sim", sub: "autorización", kind: "fn", tab: "logs" },
    { id: "pg", x: 285, y: 320, w: 140, h: 64, label: "PostgreSQL", sub: "payments + outbox", kind: "data", tab: "payments", metric: "pg" },
    { id: "relay", x: 470, y: 320, w: 150, h: 56, label: "λ outbox-relay", sub: "EventBridge 1 min", kind: "fn", tab: "queues" },
    { id: "q_events", x: 470, y: 180, w: 150, h: 56, label: "SQS payment-events", kind: "queue", tab: "queues", metric: "t5-payment-events" },
    { id: "dlq_events", x: 470, y: 40, w: 150, h: 56, label: "DLQ payment-events", kind: "queue", tab: "queues", metric: "t5-payment-events-dlq" },
    { id: "ledger", x: 660, y: 180, w: 150, h: 56, label: "λ ledger-worker", sub: "partida doble", kind: "fn", tab: "ledger" },
    { id: "pg_ledger", x: 660, y: 40, w: 150, h: 56, label: "PostgreSQL ledger", kind: "data", tab: "ledger", metric: "ledger" },
    { id: "q_notif", x: 660, y: 320, w: 150, h: 56, label: "SQS notifications", kind: "queue", tab: "queues", metric: "t5-notifications" },
    { id: "dlq_notif", x: 660, y: 420, w: 150, h: 56, label: "DLQ notifications", kind: "queue", tab: "queues", metric: "t5-notifications-dlq" },
    { id: "webhook", x: 845, y: 320, w: 150, h: 56, label: "λ webhook-worker", sub: "firma HMAC", kind: "fn", tab: "queues" },
    { id: "receiver", x: 845, y: 180, w: 150, h: 56, label: "Webhook vendedor", sub: "receptor :8080", tab: "queues" },
    { id: "deliveries", x: 845, y: 420, w: 150, h: 64, label: "DynamoDB", sub: "webhook-deliveries", kind: "data", tab: "queues", metric: "wh" },
  ],
  edges: [
    ["client", "apigw"], ["apigw", "payment_api"], ["payment_api", "idem", "reserva"], ["payment_api", "fraud"],
    ["payment_api", "bank"], ["payment_api", "pg", "1 transacción"], ["payment_api", "q_events", "publica", true],
    ["pg", "relay", "", true], ["relay", "q_events", "pendientes", true], ["q_events", "ledger", "", true],
    ["q_events", "dlq_events", "5 fallos", true], ["ledger", "pg_ledger"], ["ledger", "q_notif", "", true],
    ["q_notif", "dlq_notif", "5 fallos", true], ["q_notif", "webhook", "", true], ["webhook", "receiver", "POST firmado"],
    ["webhook", "deliveries"],
  ],
};

function anchor(n, toward) {
  const cx = n.x + n.w / 2, cy = n.y + n.h / 2;
  const dx = toward.x - cx, dy = toward.y - cy;
  const sx = Math.abs(dx) / (n.w / 2), sy = Math.abs(dy) / (n.h / 2);
  const s = Math.max(sx, sy) || 1;
  return { x: cx + dx / s, y: cy + dy / s };
}

function drawArch(metrics = {}) {
  const box = $("#arch");
  const nodes = Object.fromEntries(ARCH.nodes.map((n) => [n.id, n]));
  let svg = `<svg viewBox="0 0 1005 520" role="img" aria-label="Arquitectura del prototipo">
    <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="var(--axis)"/></marker></defs>`;
  for (const [a, b, label, async] of ARCH.edges) {
    const A = nodes[a], B = nodes[b];
    const p = anchor(A, { x: B.x + B.w / 2, y: B.y + B.h / 2 }), q = anchor(B, { x: A.x + A.w / 2, y: A.y + A.h / 2 });
    svg += `<path class="edge ${async ? "async" : ""}" d="M${p.x},${p.y} L${q.x},${q.y}"/>`;
    if (label) {
      const vertical = Math.abs(q.x - p.x) < Math.abs(q.y - p.y);
      svg += vertical
        ? `<text class="edge-label" x="${(p.x + q.x) / 2 + 6}" y="${(p.y + q.y) / 2 + 4}">${label}</text>`
        : `<text class="edge-label" text-anchor="middle" x="${(p.x + q.x) / 2}" y="${(p.y + q.y) / 2 - 6}">${label}</text>`;
    }
  }
  for (const n of ARCH.nodes) {
    const m = metrics[n.metric];
    const alert = m && m.alert ? " alert" : "";
    svg += `<g class="node kind-${n.kind || "ext"}${alert}" data-tab="${n.tab}" tabindex="0">
      <title>${esc(n.label)} ${esc(n.sub || "")}</title>
      <rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="8"/>
      <text x="${n.x + 10}" y="${n.y + 19}">${esc(n.label)}</text>
      ${n.sub ? `<text class="sub" x="${n.x + 10}" y="${n.y + 35}">${esc(n.sub)}</text>` : ""}
      ${m ? `<text class="metric" x="${n.x + 10}" y="${n.y + n.h - 8}">${esc(m.text)}</text>` : ""}
    </g>`;
  }
  svg += `<g class="legend" transform="translate(10,505)">
      <line x1="0" x2="30" y1="0" y2="0" class="edge"/><text x="36" y="4">síncrono</text>
      <line x1="110" x2="140" y1="0" y2="0" class="edge async"/><text x="146" y="4">asíncrono (SQS / relay)</text>
      <rect x="320" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--s1)"/><text x="340" y="4">Lambda</text>
      <rect x="410" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--s2)"/><text x="430" y="4">cola</text>
      <rect x="480" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--s3)"/><text x="500" y="4">datos</text>
      <rect x="560" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--critical)" stroke-width="2"/><text x="580" y="4">requiere atención</text>
    </g></svg>`;
  box.innerHTML = svg;
  box.querySelectorAll(".node").forEach((g) => g.addEventListener("click", () => show(g.dataset.tab)));
}

function kpi(label, value, sub = "") {
  return `<div class="kpi"><div class="label">${label}</div><div class="value">${value}</div><div class="sub">${sub}</div></div>`;
}

views.overview = {
  async enter() {
    let o;
    try { o = await api("/api/overview"); } catch (e) { $("#overview-errors").textContent = e.message; drawArch(); return; }
    $("#overview-errors").innerHTML = (o.errors || []).map(esc).join("<br>") +
      ((o.errors || []).length ? "<br>¿Está levantado el entorno? Ejecuta <code>./setup.sh</code> en prototype/." : "");
    const db = o.db || {}, q = o.queues || {}, wh = o.webhooks || {};
    const s = db.by_status || {};
    const dlq = (q["t5-payment-events-dlq"]?.visible || 0) + (q["t5-notifications-dlq"]?.visible || 0);
    const inQueues = ["t5-payment-events", "t5-notifications"].reduce((a, k) => a + (q[k]?.visible || 0) + (q[k]?.in_flight || 0), 0);
    $("#kpis").innerHTML =
      kpi("Pagos", (db.payments ?? "—").toLocaleString("es"), `${s.authorized || 0} autorizados`) +
      kpi("Outbox sin publicar", db.outbox_unsent ?? "—", `de ${db.outbox_total ?? "—"} eventos`) +
      kpi("Asientos del ledger", db.journals ?? "—", `${db.posted_journals ?? "—"} con líneas · ${db.entries ?? "—"} líneas`) +
      kpi("Webhooks entregados", wh.delivered || 0, `${wh.retrying || 0} reintentando · ${wh.failed || 0} fallidos`) +
      kpi("Mensajes en colas", inQueues, "visibles + en vuelo") +
      kpi("Mensajes en DLQ", dlq, dlq ? "revisa Colas y webhooks" : "ninguno");
    const qm = (name) => {
      const v = q[name];
      return v ? { text: `${v.visible} visibles · ${v.in_flight} en vuelo`, alert: name.endsWith("-dlq") && v.visible > 0 } : null;
    };
    drawArch({
      "t5-payment-events": qm("t5-payment-events"), "t5-notifications": qm("t5-notifications"),
      "t5-payment-events-dlq": qm("t5-payment-events-dlq"), "t5-notifications-dlq": qm("t5-notifications-dlq"),
      pg: db.payments != null ? { text: `${db.payments} pagos · ${db.outbox_unsent} pend.` } : null,
      ledger: db.journals != null ? { text: `${db.journals} asientos`, alert: db.ledger_imbalance !== 0 || db.duplicated_journals > 0 } : null,
      wh: { text: `${wh.delivered || 0} entregados` },
    });
    Charts.bars($("#by-status"), Object.keys(STATUS).map((k) => ({
      label: badge(k), value: s[k] || 0, color: `var(${STATUS[k].color})`,
      title: `<b>${k}</b>: ${s[k] || 0} pagos`,
    })));
    const inv = (ok, text, val) => `<li><span>${text}</span><span class="badge ${ok ? "good" : "critical"}">${esc(val)}</span></li>`;
    $("#invariants").innerHTML = db.payments == null ? "<li>Sin conexión a PostgreSQL.</li>" :
      inv(db.duplicated_journals === 0, "Pagos contabilizados dos veces", db.duplicated_journals) +
      inv(db.ledger_imbalance === 0, "Ledger balanceado (Σ D − Σ C)", db.ledger_imbalance) +
      inv(db.stuck_processing === 0, "Pagos atascados en processing (> 1 min)", db.stuck_processing) +
      inv(db.outbox_unsent === 0 || inQueues > 0, "Outbox sin publicar", db.outbox_unsent) +
      inv(dlq === 0, "Mensajes en las DLQ", dlq);
  },
};
setInterval(() => current === "overview" && views.overview.enter(), 3000);

/* ===================================================================== create payment */
const PRESETS = [
  { id: "approved", label: "Aprobado", token: "tok_visa_approved", amount: 2500, hint: "201 · status authorized. Genera asiento en el ledger y webhook." },
  { id: "declined", label: "Tarjeta rechazada", token: "tok_card_declined", amount: 2500, hint: "402 · failure_reason card_declined." },
  { id: "bank_error", label: "Error del banco", token: "tok_bank_error", amount: 2500, hint: "402 · failure_reason bank_error." },
  { id: "timeout", label: "Timeout del banco", token: "tok_bank_timeout", amount: 2500, hint: "201 · status pending (el banco no respondió a tiempo)." },
  { id: "review", label: "Revisión manual (token)", token: "tok_review", amount: 2500, hint: "201 · status requires_review." },
  { id: "review_amount", label: "Revisión por monto", token: "tok_visa_approved", amount: 500000, hint: "201 · requires_review: el monto ≥ 500 000 dispara revisión de fraude." },
  { id: "block", label: "Bloqueo por fraude", token: "tok_visa_approved", amount: 1000000, hint: "402 · fraud_blocked: el monto ≥ 1 000 000 se bloquea." },
  { id: "invalid", label: "Petición inválida", token: "", amount: 2500, hint: "400 · invalid_request (falta payment_method.token)." },
];
const history_ = [];

function formBody() {
  const token = $("#f-token").value;
  return {
    seller_id: $("#f-seller").value.trim(),
    amount_minor: Number($("#f-amount").value),
    currency: $("#f-currency").value.trim().toUpperCase(),
    payment_method: token ? { token } : {},
  };
}
function updateCurl() {
  const key = $("#f-omit").checked ? "" : ` -H 'Idempotency-Key: ${$("#f-key").value}'`;
  $("#curl").textContent = `source .env.generated\ncurl -s -i -X POST "$API_BASE_URL/v1/payments" \\\n  -H 'Content-Type: application/json'${key} \\\n  -d '${JSON.stringify(formBody())}'`;
}
function applyPreset(id) {
  const p = PRESETS.find((x) => x.id === id);
  $("#f-token").value = p.token;
  $("#f-amount").value = p.amount;
  $("#preset-hint").textContent = "Esperado: " + p.hint;
  $("#f-key").value = uuid();
  updateCurl();
}
$("#preset").innerHTML = PRESETS.map((p) => `<option value="${p.id}">${p.label}</option>`).join("");
$("#preset").addEventListener("change", (e) => applyPreset(e.target.value));
$("#new-key").addEventListener("click", () => { $("#f-key").value = uuid(); updateCurl(); });
$("#pay-form").addEventListener("input", updateCurl);
applyPreset("approved");

function renderResponse(r) {
  const body = r.body || {};
  const pid = body.payment_id;
  const replay = r.headers["idempotent-replayed"] === "true";
  return `
    <div class="actions">${httpBadge(r.status)} ${body.status ? badge(body.status) : ""}
      ${replay ? '<span class="badge good">Idempotent-Replayed: true</span>' : ""}
      <span class="muted">${r.latency_ms} ms</span></div>
    <dl class="kv" style="margin-top:10px">
      ${pid ? `<dt>payment_id</dt><dd class="mono">${esc(pid)}</dd>` : ""}
      ${body.failure_reason ? `<dt>failure_reason</dt><dd>${esc(body.failure_reason)}</dd>` : ""}
      ${body.error ? `<dt>error</dt><dd>${esc(body.error.code)}: ${esc(body.error.message)}</dd>` : ""}
      ${body.fraud ? `<dt>fraude</dt><dd>${esc(body.fraud.decision)} · score ${esc(body.fraud.score)}${body.fraud.fallback_used ? " · <b>fallback</b>" : ""}</dd>` : ""}
      <dt>trace_id</dt><dd class="mono">${esc(body.trace_id || body.error?.trace_id || r.headers["x-trace-id"] || "—")}</dd>
      ${r.headers["retry-after"] ? `<dt>Retry-After</dt><dd>${esc(r.headers["retry-after"])} s</dd>` : ""}
    </dl>
    ${pid ? `<div class="actions" style="margin-top:10px"><button class="primary" data-trace="${esc(pid)}">Ver traza completa →</button></div>` : ""}
    <details open><summary>Cuerpo JSON</summary><pre class="mono">${esc(JSON.stringify(body, null, 2))}</pre></details>
    <details><summary>Cabeceras</summary><pre class="mono">${esc(Object.entries(r.headers).map(([k, v]) => `${k}: ${v}`).join("\n"))}</pre></details>`;
}

async function sendPayment() {
  const btns = $$("#pay-form button");
  btns.forEach((b) => (b.disabled = true));
  $("#pay-result").innerHTML = '<span class="badge running">enviando… (la primera petición puede tardar ~20 s por el cold start)</span>';
  try {
    const r = await api("/api/payments", { body: { request: formBody(), idempotency_key: $("#f-key").value, omit_key: $("#f-omit").checked } });
    $("#pay-result").innerHTML = renderResponse(r);
    history_.unshift({ at: new Date(), key: $("#f-omit").checked ? "(sin key)" : $("#f-key").value, r });
    $("#pay-history").innerHTML = `<table class="table"><thead><tr><th>Hora</th><th>HTTP</th><th>Estado</th><th>payment_id</th><th>Idempotency-Key</th><th class="num">Latencia</th></tr></thead><tbody>${
      history_.map((h) => `<tr><td>${h.at.toLocaleTimeString("es")}</td><td>${httpBadge(h.r.status)}</td><td>${h.r.body.status ? badge(h.r.body.status) : esc(h.r.body.error?.code || "")}</td>
        <td class="mono">${h.r.body.payment_id ? `<a href="#" data-trace="${esc(h.r.body.payment_id)}">${esc(h.r.body.payment_id)}</a>` : ""}</td>
        <td class="mono">${esc(h.key)}${h.r.headers["idempotent-replayed"] === "true" ? " ↺" : ""}</td><td class="num">${h.r.latency_ms} ms</td></tr>`).join("")}</tbody></table>`;
  } catch (e) {
    $("#pay-result").innerHTML = `<div class="errors">${esc(e.message)}</div>`;
  } finally {
    btns.forEach((b) => (b.disabled = false));
  }
}
$("#pay-form").addEventListener("submit", (e) => { e.preventDefault(); sendPayment(); });
$("#resend").addEventListener("click", sendPayment);
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-trace]");
  if (t) { e.preventDefault(); show("payments"); loadTrace(t.dataset.trace); }
});

/* ===================================================================== cases */
const base = () => ({ seller_id: "sel_123", amount_minor: 2500, currency: "USD", payment_method: { token: "tok_visa_approved" } });
const withToken = (token) => ({ ...base(), payment_method: { token } });
const CASES = [
  { id: "approved", name: "Pago aprobado", expect: "201 · authorized", run: async (ctx) => {
      ctx.key = uuid(); const r = await post(base(), ctx.key); ctx.approved = r;
      return [r, r.status === 201 && r.body.status === "authorized"]; } },
  { id: "replay", name: "Reintento con la misma key (replay)", expect: "201 · Idempotent-Replayed: true · mismo payment_id", run: async (ctx) => {
      const r = await post(base(), ctx.key);
      return [r, r.status === 201 && r.headers["idempotent-replayed"] === "true" && r.body.payment_id === ctx.approved?.body.payment_id]; } },
  { id: "conflict", name: "Misma key, otro cuerpo", expect: "409 · idempotency_conflict", run: async (ctx) => {
      const r = await post(withToken("tok_card_declined"), ctx.key);
      return [r, r.status === 409 && r.body.error?.code === "idempotency_conflict"]; } },
  { id: "declined", name: "Tarjeta rechazada", expect: "402 · card_declined", run: async () => {
      const r = await post(withToken("tok_card_declined")); return [r, r.status === 402 && r.body.failure_reason === "card_declined"]; } },
  { id: "bank_error", name: "Error del banco", expect: "402 · bank_error", run: async () => {
      const r = await post(withToken("tok_bank_error")); return [r, r.status === 402 && r.body.failure_reason === "bank_error"]; } },
  { id: "timeout", name: "Timeout del banco", expect: "201 · pending", run: async () => {
      const r = await post(withToken("tok_bank_timeout")); return [r, r.status === 201 && r.body.status === "pending"]; } },
  { id: "review", name: "Revisión por token", expect: "201 · requires_review", run: async () => {
      const r = await post(withToken("tok_review")); return [r, r.status === 201 && r.body.status === "requires_review"]; } },
  { id: "review_amount", name: "Revisión por monto (500 000)", expect: "201 · requires_review", run: async () => {
      const r = await post({ ...base(), amount_minor: 500000 }); return [r, r.status === 201 && r.body.status === "requires_review"]; } },
  { id: "block", name: "Bloqueo por fraude (1 000 000)", expect: "402 · fraud_blocked", run: async () => {
      const r = await post({ ...base(), amount_minor: 1000000 }); return [r, r.status === 402 && r.body.failure_reason === "fraud_blocked"]; } },
  { id: "invalid", name: "Cuerpo inválido (sin token)", expect: "400 · invalid_request", run: async () => {
      const r = await post({ ...base(), payment_method: {} }); return [r, r.status === 400 && r.body.error?.code === "invalid_request"]; } },
  { id: "no_key", name: "Sin Idempotency-Key", expect: "400 · invalid_request", run: async () => {
      const r = await api("/api/payments", { body: { request: base(), omit_key: true } });
      return [r, r.status === 400 && r.body.error?.code === "invalid_request"]; } },
  { id: "get", name: "Consultar el pago aprobado", expect: "200 · mismo estado", run: async (ctx) => {
      const r = await api("/api/payments/" + ctx.approved?.body.payment_id);
      return [r, r.status === 200 && r.body.status === "authorized"]; } },
  { id: "not_found", name: "Consultar un pago inexistente", expect: "404 · not_found", run: async () => {
      const r = await api("/api/payments/pay_does_not_exist"); return [r, r.status === 404 && r.body.error?.code === "not_found"]; } },
  { id: "async", name: "Camino asíncrono del pago aprobado", expect: "outbox enviado · 1 asiento balanceado · webhook delivered", run: async (ctx) => {
      const pid = ctx.approved?.body.payment_id; let t, ok = false;
      for (let i = 0; i < 45 && !ok; i++) {
        t = await api(`/api/payments/${pid}/trace`);
        ok = t.outbox?.every((o) => o.sent_at) && t.journals?.length === 1 && t.journals[0].entries?.length >= 2 && t.webhooks?.some((w) => w.status === "delivered");
        if (!ok) await new Promise((res) => setTimeout(res, 2000));
      }
      const r = { status: 200, latency_ms: 0, body: { payment_id: pid,
        status: `${t.journals?.length || 0} asiento(s) · webhook ${t.webhooks?.[0]?.status || "pendiente"}` }, headers: {} };
      return [r, ok]; } },
];
const post = (request, key) => api("/api/payments", { body: { request, idempotency_key: key || uuid() } });

function renderCases(results = {}) {
  $("#cases-table").innerHTML = `<thead><tr><th>#</th><th>Caso</th><th>Esperado</th><th>Obtenido</th><th>payment_id</th><th class="num">Latencia</th><th>Resultado</th></tr></thead><tbody>${
    CASES.map((c, i) => {
      const r = results[c.id];
      const got = r?.r ? `${httpBadge(r.r.status)} ${esc(r.r.body.status || r.r.body.failure_reason || r.r.body.error?.code || "")}${r.r.headers?.["idempotent-replayed"] === "true" ? " ↺" : ""}` : r?.error ? esc(r.error) : "";
      const pid = r?.r?.body?.payment_id;
      const res = !r ? "" : r.running ? '<span class="badge running">ejecutando</span>' : r.ok ? '<span class="badge good">PASA</span>' : '<span class="badge critical">FALLA</span>';
      return `<tr><td>${i + 1}</td><td>${c.name}</td><td class="muted">${c.expect}</td><td>${got}</td>
        <td class="mono">${pid ? `<a href="#" data-trace="${esc(pid)}">${esc(pid)}</a>` : ""}</td><td class="num">${r?.r?.latency_ms ? r.r.latency_ms + " ms" : ""}</td><td>${res}</td></tr>`;
    }).join("")}</tbody>`;
}
renderCases();
$("#run-cases").addEventListener("click", async () => {
  const btn = $("#run-cases"); btn.disabled = true;
  const results = {}, ctx = {};
  for (const c of CASES) {
    results[c.id] = { running: true }; renderCases(results);
    try { const [r, ok] = await c.run(ctx); results[c.id] = { r, ok }; }
    catch (e) { results[c.id] = { ok: false, error: e.message }; }
    renderCases(results);
  }
  const passed = Object.values(results).filter((r) => r.ok).length;
  $("#cases-summary").innerHTML = `<span class="${passed === CASES.length ? "pass" : "fail"}">${passed} de ${CASES.length} casos pasan.</span>`;
  btn.disabled = false;
});

/* ===================================================================== payments & trace */
views.payments = {
  async enter() {
    const st = $("#pay-filter").value;
    try {
      const rows = await api("/api/payments?limit=200" + (st ? "&status=" + st : ""));
      $("#pay-table").innerHTML = `<thead><tr><th>Creado</th><th>payment_id</th><th>Estado</th><th class="num">Monto</th><th>Vendedor</th><th>Async</th></tr></thead><tbody>${
        rows.map((p) => `<tr data-id="${esc(p.payment_id)}"><td>${time(p.created_at)}</td><td class="mono">${esc(p.payment_id)}</td>
          <td>${badge(p.status)}${p.failure_reason ? ` <span class="muted">${esc(p.failure_reason)}</span>` : ""}</td>
          <td class="num">${money(p.amount_minor, p.currency)}</td><td>${esc(p.seller_id)}</td>
          <td title="eventos publicados / asientos">${p.events_sent} ev · ${p.journals} as</td></tr>`).join("") || '<tr><td colspan="6" class="muted">No hay pagos todavía.</td></tr>'}</tbody>`;
    } catch (e) { $("#pay-table").innerHTML = `<tr><td class="fail">${esc(e.message)}</td></tr>`; }
  },
};
$("#pay-filter").addEventListener("change", () => views.payments.enter());
$("#pay-refresh").addEventListener("click", () => views.payments.enter());
$("#pay-table").addEventListener("click", (e) => { const tr = e.target.closest("tr[data-id]"); if (tr) loadTrace(tr.dataset.id); });
$("#trace-go").addEventListener("click", () => loadTrace($("#trace-id").value.trim()));

async function loadTrace(id) {
  $("#trace-id").value = id;
  $$("#pay-table tr").forEach((tr) => tr.classList.toggle("selected", tr.dataset.id === id));
  $("#trace").innerHTML = '<span class="badge running">cargando traza…</span>';
  let t;
  try { t = await api(`/api/payments/${encodeURIComponent(id)}/trace`); }
  catch (e) { $("#trace").innerHTML = `<div class="errors">${esc(e.message)}</div>`; return; }
  if (!t.payment) { $("#trace").innerHTML = `<p class="muted">No existe un pago ${esc(id)} en PostgreSQL.</p>`; return; }
  const p = t.payment;
  const terminal = ["authorized", "failed", "pending", "requires_review"].includes(p.status);
  const ev = t.outbox[0];
  const step = (state, mark, title, body) => `<li class="${state}" data-mark="${mark}"><h3>${title}</h3>${body}</li>`;
  const entries = (j) => !j.entries ? '<p class="muted">Asiento auditable sin líneas (solo payment.authorized mueve dinero).</p>' : `<table class="table"><thead><tr><th>Cuenta</th><th>D/C</th><th class="num">Monto</th></tr></thead><tbody>${
    (j.entries || []).map((e) => `<tr><td class="mono">${esc(e.account)}</td><td>${e.direction === "D" ? "Débito" : "Crédito"}</td><td class="num">${money(e.amount_minor, j.currency)}</td></tr>`).join("")}</tbody></table>`;
  const wh = t.webhooks[0];
  $("#trace").innerHTML = `
    <div class="actions" style="margin-bottom:10px">${badge(p.status)} <b>${money(p.amount_minor, p.currency)}</b>
      <span class="muted">vendedor ${esc(p.seller_id)}</span><button class="ghost" id="trace-reload">Recargar</button></div>
    <ol class="timeline">
      ${step(terminal ? "done" : "missing", "1", "API síncrona: payment-api → fraude → banco → PostgreSQL", `<dl class="kv">
        <dt>payment_id</dt><dd class="mono">${esc(p.payment_id)}</dd><dt>trace_id</dt><dd class="mono">${esc(p.trace_id)}</dd>
        <dt>Fraude</dt><dd>${esc(p.fraud_decision || "—")} · score ${esc(p.fraud_score ?? "—")}${p.fraud_fallback ? " · <b>fallback usado</b>" : ""}</dd>
        <dt>Banco</dt><dd>${esc(p.bank_reference || p.failure_reason || "—")}</dd>
        <dt>Creado / actualizado</dt><dd>${time(p.created_at)} → ${time(p.updated_at)} (${ms(p.created_at, p.updated_at)})</dd></dl>`)}
      ${step(ev ? (ev.sent_at ? "done" : "missing") : "na", "2", "Outbox (misma transacción que el pago)", ev ? t.outbox.map((o) => `<dl class="kv">
        <dt>event</dt><dd class="mono">${esc(o.event_type)} · ${esc(o.event_id)}</dd>
        <dt>Publicado en SQS</dt><dd>${o.sent_at ? `${time(o.sent_at)} (${ms(o.created_at, o.sent_at)} tras el commit)` : "<b>pendiente</b>: lo publicará el outbox relay"}</dd>
        <dt>Intentos</dt><dd>${o.attempts}</dd></dl>`).join("") : '<p class="muted">Sin eventos.</p>')}
      ${step(t.journals.length ? "done" : "missing", "3", "Ledger (SQS payment-events → ledger-worker)", t.journals.length ? t.journals.map((j) => `
        <dl class="kv"><dt>journal</dt><dd class="mono">${esc(j.journal_id)}</dd><dt>Registrado</dt><dd>${time(j.created_at)} (${ms(p.created_at, j.created_at)} desde el pago)</dd></dl>${entries(j)}`).join("")
        : '<p class="muted">Aún no hay asiento: el evento está en SQS o esperando al outbox relay.</p>')}
      ${step(wh ? (wh.status === "delivered" ? "done" : "missing") : "na", "4", "Webhook al vendedor (SQS notifications → webhook-worker)", wh ? t.webhooks.map((w) => `<dl class="kv">
        <dt>Estado</dt><dd><span class="badge ${w.status === "delivered" ? "good" : w.status === "failed" ? "critical" : "warning"}">${esc(w.status)}</span> · ${w.attempts} intento(s) · HTTP ${esc(w.last_status_code)}</dd>
        <dt>Endpoint</dt><dd class="mono">${esc(w.endpoint)}</dd><dt>Firma</dt><dd class="mono">${esc(w.signature)}</dd>
        <dt>Actualizado</dt><dd>${time(w.updated_at)}</dd></dl>`).join("") : '<p class="muted">Sin entregas registradas todavía.</p>')}
      ${step(t.logs.length ? "done" : "na", "5", `Logs con este trace_id / payment_id (${t.logs.length})`,
        `<pre class="console mono" style="max-height:260px">${t.logs.map((l) => esc(logLine(l))).join("\n") || "sin líneas"}</pre>`)}
    </ol>${t.errors?.length ? `<div class="errors">${t.errors.map(esc).join("<br>")}</div>` : ""}`;
  $("#trace-reload").addEventListener("click", () => loadTrace(id));
}

/* ===================================================================== ledger */
views.ledger = {
  async enter() {
    let l;
    try { l = await api("/api/ledger"); } catch (e) { $("#balances").innerHTML = `<tr><td class="fail">${esc(e.message)}</td></tr>`; return; }
    const D = l.balances.reduce((a, b) => a + Number(b.debits), 0), C = l.balances.reduce((a, b) => a + Number(b.credits), 0);
    $("#ledger-kpis").innerHTML = kpi("Σ débitos", money(D)) + kpi("Σ créditos", money(C)) +
      kpi("Diferencia", money(D - C), D === C ? '<span class="pass">✓ balanceado</span>' : '<span class="fail">✕ desbalanceado</span>') +
      kpi("Cuentas", l.balances.length);
    $("#balances").innerHTML = `<thead><tr><th>Cuenta</th><th class="num">Débitos</th><th class="num">Créditos</th><th class="num">Saldo (D − C)</th><th class="num">Líneas</th></tr></thead><tbody>${
      l.balances.map((b) => `<tr><td class="mono">${esc(b.account)}</td><td class="num">${money(b.debits)}</td><td class="num">${money(b.credits)}</td>
        <td class="num">${money(b.debits - b.credits)}</td><td class="num">${b.entries}</td></tr>`).join("") || '<tr><td colspan="5" class="muted">Ledger vacío.</td></tr>'}</tbody>`;
    $("#journals").innerHTML = l.journals.map((j) => `<div style="margin-bottom:12px"><div class="actions"><span class="mono">${esc(j.journal_id)}</span>
      <a href="#" data-trace="${esc(j.payment_id)}" class="mono">${esc(j.payment_id)}</a><span class="muted">${time(j.created_at)}</span></div>
      ${j.entries ? `<table class="table">${j.entries.map((e) => `<tr><td class="mono">${esc(e.account)}</td><td>${e.direction}</td><td class="num">${money(e.amount_minor, j.currency)}</td></tr>`).join("")}</table>` : '<p class="muted">Sin líneas: evento auditable (no autorizado).</p>'}</div>`).join("")
      || '<p class="muted">Sin asientos.</p>';
  },
};

/* ===================================================================== queues */
const qHistory = {};
views.queues = {
  async enter() {
    try {
      const { queues } = await api("/api/queues");
      const color = { "t5-payment-events": "--s1", "t5-notifications": "--s3", "t5-payment-events-dlq": "--critical", "t5-notifications-dlq": "--critical" };
      $("#queue-cards").innerHTML = Object.entries(queues).map(([name, v]) => {
        (qHistory[name] ||= []).push(v.visible + v.in_flight);
        if (qHistory[name].length > 150) qHistory[name].shift();
        const dlq = name.endsWith("-dlq");
        return `<div class="kpi ${dlq && v.visible ? "alert" : ""}"><div class="label mono">${name}</div>
          <div class="value">${v.visible}</div><div class="sub">${v.in_flight} en vuelo · ${v.delayed} con retraso${dlq ? (v.visible ? " · <b class='fail'>revisar</b>" : " · vacía ✓") : ""}</div>
          <div class="spark" data-q="${name}"></div></div>`;
      }).join("");
      $$(".spark").forEach((s) => Charts.sparkline(s, qHistory[s.dataset.q], Charts.css(color[s.dataset.q])));
    } catch (e) { $("#queue-cards").innerHTML = `<div class="errors">${esc(e.message)}</div>`; }
    try {
      const rows = await api("/api/webhooks");
      $("#webhooks").innerHTML = `<thead><tr><th>Actualizado</th><th>payment_id</th><th>Estado</th><th class="num">Intentos</th><th>HTTP</th><th>Firma</th></tr></thead><tbody>${
        rows.map((w) => `<tr><td>${time(w.updated_at)}</td><td class="mono"><a href="#" data-trace="${esc(w.payment_id)}">${esc(w.payment_id)}</a></td>
          <td><span class="badge ${w.status === "delivered" ? "good" : w.status === "failed" ? "critical" : "warning"}">${esc(w.status)}</span></td>
          <td class="num">${w.attempts}</td><td>${esc(w.last_status_code)}</td><td class="mono muted">${esc(String(w.signature || "").slice(0, 34))}…</td></tr>`).join("")
          || '<tr><td colspan="6" class="muted">Sin entregas.</td></tr>'}</tbody>`;
    } catch (e) { $("#webhooks").innerHTML = `<tr><td class="fail">${esc(e.message)}</td></tr>`; }
  },
};
setInterval(() => current === "queues" && views.queues.enter(), 2000);

/* ===================================================================== jobs */
const RUNNERS = [
  { job: "demo", title: "Demo de extremo a extremo", text: "Un pago aprobado seguido por outbox, ledger y webhook (client/demo.py)." },
  { job: "scenarios", title: "Escenarios funcionales (CLI)", text: "Los 8 casos de client/scenarios.py con aserciones." },
  { job: "test-infra", title: "Verificar infraestructura", text: "Comprueba que existen los recursos del contrato (tests/p1_infra)." },
  { job: "tests-p2", title: "Pruebas unitarias P2", text: "Camino síncrono: idempotencia, fraude, banco." },
  { job: "tests-p3", title: "Pruebas unitarias P3", text: "Camino asíncrono: relay, ledger, webhooks." },
  { job: "tests-p4", title: "Pruebas del cliente P4", text: "Cliente HTTP, mock y prueba de carga (usa client/.venv)." },
  { job: "chaos-a", title: "Escenario A · falla una instancia", text: "Mata el contenedor de payment-api a mitad de la carga. El cliente reintenta con la misma key: 0 duplicados.",
    params: [["PRE_S", 10, "s antes"], ["POST_S", 30, "s después"], ["RATE", 4, "req/s"]], evidence: "chaos-a" },
  { job: "chaos-b", title: "Escenario B · cae una AZ", text: "Mata las Lambdas calientes y detiene el writer de PostgreSQL (todo lo de la AZ-a). Una sonda mide la ventana sin servicio.",
    params: [["DOWN_S", 30, "s caída"], ["PRE_S", 10, "s antes"], ["POST_S", 40, "s después"], ["RATE", 2, "req/s"]], evidence: "chaos-b" },
  { job: "chaos-c", title: "Escenario C · base de datos caída", text: "PostgreSQL caído 2–5 min. La API responde 503 + Retry-After; los eventos esperan en SQS y se drenan al volver.",
    params: [["DOWN_S", 180, "s caída"], ["PRE_S", 15, "s antes"], ["POST_S", 90, "s después"], ["RATE", 3, "req/s"]], evidence: "chaos-c" },
  { job: "loadtest", title: "Prueba de carga", text: "Ritmo abierto con reintentos de 503. El CSV queda en prototype/build/dashboard/ y se grafica al terminar.",
    params: [["rps", 5, "req/s"], ["duration", 30, "segundos"], ["concurrency", 16, "hilos"]] },
];
const simple = RUNNERS.filter((r) => !r.params), heavy = RUNNERS.filter((r) => r.params);
$("#runners").innerHTML = `<div class="card runner"><h2>Demo y pruebas</h2><table class="table">${simple.map((r) =>
  `<tr><td><b>${r.title}</b><br><span class="muted">${r.text}</span></td><td class="num"><button class="ghost" data-job="${r.job}">Ejecutar</button></td></tr>`).join("")}</table></div>` +
  heavy.map((r) => `<div class="card runner" data-runner="${r.job}"><h2>${r.title}</h2><p>${r.text}</p>
  ${r.params ? `<div class="params">${r.params.map(([k, v, u]) => `<label>${k} <small>${u}</small><input type="number" name="${k}" value="${v}"></label>`).join("")}</div>` : ""}
  <div class="actions"><button class="primary" data-job="${r.job}">Ejecutar</button>
  ${r.evidence ? `<a href="#" data-goto="evidence" data-ev="${r.evidence}">ver evidencia</a>` : ""}</div></div>`).join("");

let jobPoll = null, jobNext = 0, jobId = null;
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-job]");
  if (!b) return;
  const card = b.closest("[data-runner]");
  const params = {};
  card?.querySelectorAll("input[name]").forEach((i) => (params[i.name] = Number(i.value)));
  try {
    await api("/api/jobs", { body: { name: b.dataset.job, params } });
    show("run");
    startJobPoll(true);
  } catch (err) { alertBox(err.message); }
});
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-ev]");
  if (a) setTimeout(() => { $("#ev-filter").value = a.dataset.ev; renderTree(); }, 50);
});
function alertBox(msg) {
  $("#job-state").className = "badge critical"; $("#job-state").textContent = msg;
}
$("#job-stop").addEventListener("click", () => api("/api/jobs/stop", { body: {} }).catch(() => {}));

function startJobPoll(reset) {
  if (reset) { jobNext = 0; jobId = null; $("#console").textContent = ""; $("#job-chart").innerHTML = ""; }
  clearInterval(jobPoll);
  jobPoll = setInterval(pollJob, 1000);
  pollJob();
}
async function pollJob() {
  let j;
  try { j = await api("/api/jobs/current?since=" + jobNext); } catch { return; }
  if (!j) return;
  if (jobId !== j.id) { jobId = j.id; jobNext = 0; $("#console").textContent = ""; return pollJob(); }
  const con = $("#console");
  const atBottom = con.scrollTop + con.clientHeight >= con.scrollHeight - 30;
  // strip ANSI colors from the scripts' output
  con.textContent += j.lines.map((l) => l.replace(/\x1b\[[0-9;]*m/g, "")).join("\n") + (j.lines.length ? "\n" : "");
  if (atBottom) con.scrollTop = con.scrollHeight;
  jobNext = j.next;
  $("#job-cmd").textContent = "$ " + j.command;
  const label = { running: "ejecutando", stopping: "deteniendo", ok: "terminó bien", failed: `falló (código ${j.exit_code})`, stopped: "detenido" }[j.state];
  $("#job-state").className = "badge " + ({ running: "running", stopping: "running", ok: "good", failed: "critical", stopped: "warning" }[j.state]);
  $("#job-state").textContent = `${j.name}: ${label}`;
  if (j.state !== "running" && j.state !== "stopping") {
    clearInterval(jobPoll);
    if (j.name === "loadtest" && j.state === "ok") {
      const m = j.description.match(/→ (\S+\.csv)/);
      if (m) showCsv("prototype/" + m[1].replace(/^prototype\//, ""), $("#job-chart"));
    }
  }
}
views.run = { enter() { startJobPoll(false); } };

/* ===================================================================== evidence */
let evFiles = [];
async function loadEvidence() {
  try { evFiles = await api("/api/evidence"); } catch (e) { $("#ev-tree").innerHTML = `<p class="fail">${esc(e.message)}</p>`; return; }
  renderTree();
}
function renderTree() {
  const f = $("#ev-filter").value.toLowerCase();
  const groups = {};
  for (const file of evFiles.filter((x) => x.path.toLowerCase().includes(f))) {
    const dir = file.path.split("/").slice(0, -1).join("/");
    (groups[dir] ||= []).push(file);
  }
  $("#ev-tree").innerHTML = Object.entries(groups).map(([dir, files]) => `<div class="dir">${esc(dir)}/</div>${
    files.map((x) => `<a href="#" data-path="${esc(x.path)}">${esc(x.path.split("/").pop())}<span>${(x.size / 1024).toFixed(1)} KB</span></a>`).join("")}`).join("")
    || '<p class="muted">Sin coincidencias.</p>';
}
$("#ev-filter").addEventListener("input", renderTree);
$("#ev-refresh").addEventListener("click", loadEvidence);
$("#ev-tree").addEventListener("click", (e) => {
  const a = e.target.closest("a[data-path]");
  if (!a) return;
  e.preventDefault();
  $$("#ev-tree a").forEach((x) => x.classList.toggle("selected", x === a));
  openEvidence(a.dataset.path);
});
views.evidence = { enter() { if (!evFiles.length) loadEvidence(); } };

async function openEvidence(path) {
  $("#ev-title").textContent = path;
  const view = $("#ev-view");
  if (path.endsWith(".png")) { view.innerHTML = `<img class="ev-img" alt="${esc(path)}" src="/api/evidence/raw?path=${encodeURIComponent(path)}">`; return; }
  if (path.endsWith(".csv")) return showCsv(path, view);
  const f = await api("/api/evidence/file?path=" + encodeURIComponent(path));
  view.innerHTML = `<pre class="mono">${esc(f.text)}</pre>`;
}

/* Detects the kind of CSV produced by the client and the chaos scripts and charts it. */
async function showCsv(path, target) {
  target.innerHTML = '<span class="badge running">cargando…</span>';
  let f;
  try { f = await api("/api/evidence/file?path=" + encodeURIComponent(path)); }
  catch (e) { target.innerHTML = `<div class="errors">${esc(e.message)}</div>`; return; }
  const rows = f.rows;
  const cols = rows.length ? Object.keys(rows[0]) : [];
  target.innerHTML = '<div class="stats"></div><div class="plot"></div><details><summary>Tabla (primeras 300 filas)</summary><div class="scroll"><table class="table"></table></div></details>';
  $(".scroll table", target).innerHTML = `<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${
    rows.slice(0, 300).map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`).join("")}</tbody>`;
  const plot = $(".plot", target), stats = $(".stats", target);
  const bands = await faultBands(path);

  if (cols.includes("payment_events")) {           // chaos-c queue depth
    const xs = rows.map((r) => Number(r.t_ms) / 1000);
    const mk = (k, label, v) => ({ label, color: Charts.css(v), points: rows.map((r, i) => ({ x: xs[i], y: Number(r[k]) })) });
    Charts.lines(plot, [mk("payment_events", "payment-events", "--s1"), mk("notifications", "notifications", "--s3"),
      mk("events_dlq", "DLQ events", "--s2"), mk("notif_dlq", "DLQ notifications", "--s4")],
      { xTitle: "segundos desde el inicio", yTitle: "mensajes", bands });
    stats.innerHTML = stat("Muestras", rows.length) + stat("Máx. en payment-events", Math.max(...rows.map((r) => +r.payment_events))) +
      stat("DLQ al final", +rows.at(-1).events_dlq + +rows.at(-1).notif_dlq);
    return;
  }
  const code = cols.includes("http_code") ? "http_code" : null;
  const xKey = ["t_ms", "epoch_ms", "scheduled_offset_s"].find((k) => cols.includes(k));
  if (!code || !xKey) return;
  const x0 = Math.min(...rows.map((r) => Number(r[xKey])));
  const xOf = (r) => (xKey === "scheduled_offset_s" ? Number(r[xKey]) : (Number(r[xKey]) - (xKey === "epoch_ms" ? x0 : 0)) / 1000);
  const codes = rows.map((r) => Number(r[code]));
  // chaos-b probes GET a payment that does not exist: 404 is the healthy answer there
  const probe = /probe\.csv$/.test(path);
  const isOk = (c) => (c >= 200 && c < 300) || (probe && c === 404);
  const cls = (c) => (isOk(c) ? "good" : httpClass(c));
  const okLabel = probe ? "válidas" : "2xx";
  const ok = codes.filter(isOk).length;
  const groups = [
    { key: "good", label: probe ? "respuesta válida (404 esperado)" : "2xx éxito", color: Charts.css("--good") },
    { key: "warning", label: "4xx", color: Charts.css("--warning") },
    { key: "critical", label: "5xx / error de red (0)", color: Charts.css("--critical") },
  ];
  const byCode = {};
  codes.forEach((c) => (byCode[c] = (byCode[c] || 0) + 1));
  if (cols.includes("latency_ms")) {
    const lat = rows.map((r) => Number(r.latency_ms)).filter((v) => !Number.isNaN(v)).sort((a, b) => a - b);
    const okLat = rows.filter((r) => isOk(+r[code])).map((r) => +r.latency_ms).sort((a, b) => a - b);
    const dur = Math.max(...rows.map(xOf)) || 1;
    stats.innerHTML = stat("Peticiones", rows.length) + stat("Éxito", `${((ok / rows.length) * 100).toFixed(1)} %`) +
      stat(`p50 (${okLabel})`, fmtMs(Charts.percentile(okLat, 50))) + stat(`p95 (${okLabel})`, fmtMs(Charts.percentile(okLat, 95))) +
      stat(`p99 (${okLabel})`, fmtMs(Charts.percentile(okLat, 99))) + stat("Máx.", fmtMs(lat.at(-1))) +
      stat(probe ? "Respuestas válidas/s" : "Throughput", `${(ok / dur).toFixed(1)} req/s`) +
      stat("Códigos", Object.entries(byCode).map(([c, n]) => `${c}: ${n}`).join(" · "));
    Charts.scatter(plot, rows.map((r) => ({
      x: xOf(r), y: Number(r.latency_ms) || 0, group: cls(Number(r[code])),
      html: `<b>HTTP ${esc(r[code])}</b> · ${esc(r.latency_ms)} ms<br>t = ${xOf(r).toFixed(1)} s${r.attempts ? ` · ${esc(r.attempts)} intento(s)` : ""}${r.payment_id ? `<br><span class="mono">${esc(r.payment_id)}</span>` : ""}`,
    })), { groups, xTitle: "segundos desde el inicio", yTitle: "latencia (ms)", bands });
  } else {
    stats.innerHTML = stat("Peticiones", rows.length) + stat("Éxito", `${((ok / rows.length) * 100).toFixed(1)} %`) +
      stat("Reintentadas", rows.filter((r) => +r.attempts > 1).length) +
      stat("Códigos", Object.entries(byCode).map(([c, n]) => `${c}: ${n}`).join(" · "));
    Charts.scatter(plot, rows.map((r) => ({ x: xOf(r), y: Number(r.attempts) || 1, group: cls(Number(r[code])),
      html: `<b>HTTP ${esc(r[code])}</b> · ${esc(r.attempts)} intento(s)<br>t = ${xOf(r).toFixed(1)} s` })),
      { groups, xTitle: "segundos desde el inicio", yTitle: "intentos por petición", bands });
  }
}
/* Fault window read from the run's events.log, written by every chaos script:
   start = "DATABASE DOWN" / "AZ-a FAILURE" / "Terminating", end = "RECOVERED" / "RECOVERY". */
async function faultBands(csvPath) {
  const log = csvPath.replace(/[^/]+$/, "events.log");
  let text;
  try { text = (await api("/api/evidence/file?path=" + encodeURIComponent(log))).text || ""; } catch { return []; }
  const at = (re) => { const m = text.split("\n").find((l) => re.test(l))?.match(/\[t=\s*([\d.]+)s\]/); return m ? Number(m[1]) : null; };
  const start = at(/DATABASE DOWN|AZ-a FAILURE|FALLA AZ-a|Terminating/);
  if (start == null) return [];
  const end = at(/RECOVERED|RECOVERY|RECUPERACI/);
  const label = /DATABASE DOWN/.test(text) ? "BD caída" : /AZ-a/.test(text) ? "AZ caída" : "contenedor terminado";
  return [{ from: start, to: end ?? start + 1, label }];
}
const stat = (label, v) => `<div><b>${v}</b><span>${label}</span></div>`;
const fmtMs = (v) => (Number.isFinite(v) ? `${int(v)} ms` : "—");

/* ===================================================================== logs */
const FNS = ["payment_api", "fraud_scoring", "bank_sim", "outbox_relay", "ledger_worker", "webhook_worker"];
$("#log-fn").innerHTML = FNS.map((f) => `<option value="${f}">t5-${f.replace("_", "-")}</option>`).join("");
async function loadLogs() {
  try {
    const lines = await api(`/api/logs?fn=${$("#log-fn").value}&minutes=${$("#log-min").value}&filter=${encodeURIComponent($("#log-filter").value)}`);
    const out = $("#log-out");
    out.textContent = lines.map(logLine).join("\n") || "(sin líneas en el periodo)";
    out.scrollTop = out.scrollHeight;
  } catch (e) { $("#log-out").textContent = e.message; }
}
$("#log-go").addEventListener("click", loadLogs);
$("#log-fn").addEventListener("change", loadLogs);
setInterval(() => current === "logs" && $("#log-follow").checked && loadLogs(), 3000);
views.logs = { enter: loadLogs };

/* ===================================================================== boot */
show((location.hash || "#overview").slice(1) in { overview: 1, create: 1, cases: 1, payments: 1, ledger: 1, queues: 1, run: 1, evidence: 1, logs: 1 }
  ? location.hash.slice(1) || "overview" : "overview");
