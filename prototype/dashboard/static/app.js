/* T5 dashboard: single-page app over the JSON API of dashboard/server.py. */
"use strict";

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (minor, cur = "USD") => `${(Number(minor) / 100).toLocaleString("en-US", { minimumFractionDigits: 2 })} ${cur}`;
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : "k-" + Date.now() + "-" + Math.random().toString(16).slice(2));
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString("en-GB", { hour12: false }) + "." + String(new Date(iso).getMilliseconds()).padStart(3, "0") : "—");
const int = (v) => String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");   // 20,666
const ms = (a, b) => (a && b ? `${int(new Date(b) - new Date(a))} ms` : "—");

/* One JSON log line -> "LEVEL fn  msg  key=value …" (falls back to the raw line). */
function logLine(l) {
  const t = new Date(l.ts).toLocaleTimeString("en-GB", { hour12: false });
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
      pill(h.floci, "Floci :4566", "AWS emulator") + pill(h.postgres, "PostgreSQL", "t5-postgres container") +
      pill(h.api, "API Gateway", h.api_base) + pill(h.webhook_receiver, "Webhook :8080", "test webhook receiver");
  } catch (e) {
    $("#health").innerHTML = `<span class="pill bad">dashboard offline</span>`;
  }
}
refreshHealth();
setInterval(refreshHealth, 15000);

/* ===================================================================== overview */
const ARCH = {
  /* Icons: official AWS Architecture Icons (static/icons/README.md).
     grid: columns x = 10 / 135 / 285 / 470 / 660 / 845 ; rows y = 40 / 180 / 320 / 420 */
  nodes: [
    { id: "client", x: 10, y: 180, w: 100, h: 56, icon: "client", label: "Client", sub: "curl, UI", tab: "create" },
    { id: "apigw", x: 135, y: 180, w: 130, h: 56, icon: "api_gateway", label: "API GW", sub: "REST · dev", tab: "create" },
    { id: "payment_api", x: 285, y: 180, w: 145, h: 56, icon: "lambda", label: "payment-api", sub: "orchestrator", kind: "fn", tab: "logs" },
    { id: "idem", x: 135, y: 40, w: 130, h: 56, icon: "dynamodb", label: "idempotency", sub: "DynamoDB", kind: "data", tab: "payments" },
    { id: "fraud", x: 285, y: 40, w: 145, h: 56, icon: "lambda", label: "fraud-scoring", sub: "risk decision", kind: "fn", tab: "logs" },
    { id: "bank", x: 135, y: 320, w: 130, h: 56, icon: "lambda", label: "bank-sim", sub: "authorization", kind: "fn", tab: "logs" },
    { id: "pg", x: 285, y: 320, w: 165, h: 64, icon: "rds", label: "PostgreSQL", sub: "payments + outbox", kind: "data", tab: "payments", metric: "pg" },
    { id: "relay", x: 470, y: 320, w: 150, h: 56, icon: "lambda", label: "outbox-relay", sub: "EventBridge 1 min", kind: "fn", tab: "queues" },
    { id: "q_events", x: 470, y: 180, w: 150, h: 56, icon: "sqs_queue", label: "payment-events", sub: "SQS", kind: "queue", tab: "queues", metric: "t5-payment-events" },
    { id: "dlq_events", x: 470, y: 40, w: 150, h: 56, icon: "sqs_queue", label: "DLQ", sub: "payment-events", kind: "queue", tab: "queues", metric: "t5-payment-events-dlq" },
    { id: "ledger", x: 660, y: 180, w: 150, h: 56, icon: "lambda", label: "ledger-worker", sub: "double entry", kind: "fn", tab: "ledger" },
    { id: "pg_ledger", x: 660, y: 40, w: 150, h: 56, icon: "rds", label: "ledger", sub: "PostgreSQL", kind: "data", tab: "ledger", metric: "ledger" },
    { id: "q_notif", x: 660, y: 320, w: 150, h: 56, icon: "sqs_queue", label: "notifications", sub: "SQS", kind: "queue", tab: "queues", metric: "t5-notifications" },
    { id: "dlq_notif", x: 660, y: 420, w: 150, h: 56, icon: "sqs_queue", label: "DLQ", sub: "notifications", kind: "queue", tab: "queues", metric: "t5-notifications-dlq" },
    { id: "webhook", x: 845, y: 320, w: 150, h: 56, icon: "lambda", label: "webhook-worker", sub: "HMAC signature", kind: "fn", tab: "queues" },
    { id: "receiver", x: 845, y: 180, w: 150, h: 56, icon: "server", label: "Seller", sub: "receiver :8080", tab: "queues" },
    { id: "deliveries", x: 845, y: 420, w: 150, h: 64, icon: "dynamodb", label: "deliveries", sub: "DynamoDB", kind: "data", tab: "queues", metric: "wh" },
  ],
  edges: [
    ["client", "apigw"], ["apigw", "payment_api"], ["payment_api", "idem", "reserve"], ["payment_api", "fraud"],
    ["payment_api", "bank"], ["payment_api", "pg", "1 transaction"], ["payment_api", "q_events", "publish", true],
    ["pg", "relay", "", true], ["relay", "q_events", "unsent", true], ["q_events", "ledger", "", true],
    ["q_events", "dlq_events", "5 failures", true], ["ledger", "pg_ledger"], ["ledger", "q_notif", "", true],
    ["q_notif", "dlq_notif", "5 failures", true], ["q_notif", "webhook", "", true], ["webhook", "receiver", "signed POST"],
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
  let svg = `<svg viewBox="0 0 1005 520" role="img" aria-label="Prototype architecture">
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
      <image href="icons/${n.icon}.svg" class="ico ico-${n.icon}" x="${n.x + 8}" y="${n.y + 8}" width="26" height="26"/>
      <text x="${n.x + 42}" y="${n.y + 19}">${esc(n.label)}</text>
      ${n.sub ? `<text class="sub" x="${n.x + 42}" y="${n.y + 35}">${esc(n.sub)}</text>` : ""}
      ${m ? `<text class="metric" x="${n.x + 10}" y="${n.y + n.h - 8}">${esc(m.text)}</text>` : ""}
    </g>`;
  }
  svg += `<g class="legend" transform="translate(10,505)">
      <line x1="0" x2="30" y1="0" y2="0" class="edge"/><text x="36" y="4">synchronous</text>
      <line x1="110" x2="140" y1="0" y2="0" class="edge async"/><text x="146" y="4">asynchronous (SQS / relay)</text>
      <rect x="320" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--s1)"/><text x="340" y="4">Lambda</text>
      <rect x="410" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--s2)"/><text x="430" y="4">queue</text>
      <rect x="480" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--s3)"/><text x="500" y="4">data</text>
      <rect x="560" y="-7" width="14" height="14" rx="3" fill="none" stroke="var(--critical)" stroke-width="2"/><text x="580" y="4">needs attention</text>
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
      ((o.errors || []).length ? "<br>Is the environment up? Run <code>./setup.sh</code> in prototype/." : "");
    const db = o.db || {}, q = o.queues || {}, wh = o.webhooks || {};
    const s = db.by_status || {};
    const dlq = (q["t5-payment-events-dlq"]?.visible || 0) + (q["t5-notifications-dlq"]?.visible || 0);
    const inQueues = ["t5-payment-events", "t5-notifications"].reduce((a, k) => a + (q[k]?.visible || 0) + (q[k]?.in_flight || 0), 0);
    $("#kpis").innerHTML =
      kpi("Payments", (db.payments ?? "—").toLocaleString("en-US"), `${s.authorized || 0} authorized`) +
      kpi("Unsent outbox", db.outbox_unsent ?? "—", `of ${db.outbox_total ?? "—"} events`) +
      kpi("Ledger journals", db.journals ?? "—", `${db.posted_journals ?? "—"} with entries · ${db.entries ?? "—"} entries`) +
      kpi("Webhooks delivered", wh.delivered || 0, `${wh.retrying || 0} retrying · ${wh.failed || 0} failed`) +
      kpi("Messages in queues", inQueues, "visible + in flight") +
      kpi("Messages in DLQs", dlq, dlq ? "check Queues & webhooks" : "none");
    const qm = (name) => {
      const v = q[name];
      return v ? { text: `${v.visible} visible · ${v.in_flight} in flight`, alert: name.endsWith("-dlq") && v.visible > 0 } : null;
    };
    drawArch({
      "t5-payment-events": qm("t5-payment-events"), "t5-notifications": qm("t5-notifications"),
      "t5-payment-events-dlq": qm("t5-payment-events-dlq"), "t5-notifications-dlq": qm("t5-notifications-dlq"),
      pg: db.payments != null ? { text: `${db.payments} payments · ${db.outbox_unsent} unsent` } : null,
      ledger: db.journals != null ? { text: `${db.journals} journals`, alert: db.ledger_imbalance !== 0 || db.duplicated_journals > 0 } : null,
      wh: { text: `${wh.delivered || 0} delivered` },
    });
    Charts.bars($("#by-status"), Object.keys(STATUS).map((k) => ({
      label: badge(k), value: s[k] || 0, color: `var(${STATUS[k].color})`,
      title: `<b>${k}</b>: ${s[k] || 0} payments`,
    })));
    const inv = (ok, text, val) => `<li><span>${text}</span><span class="badge ${ok ? "good" : "critical"}">${esc(val)}</span></li>`;
    $("#invariants").innerHTML = db.payments == null ? "<li>No connection to PostgreSQL.</li>" :
      inv(db.duplicated_journals === 0, "Payments posted twice", db.duplicated_journals) +
      inv(db.ledger_imbalance === 0, "Ledger balanced (Σ D − Σ C)", db.ledger_imbalance) +
      inv(db.stuck_processing === 0, "Payments stuck in processing (> 1 min)", db.stuck_processing) +
      inv(db.outbox_unsent === 0 || inQueues > 0, "Unsent outbox", db.outbox_unsent) +
      inv(dlq === 0, "Messages in the DLQs", dlq);
  },
};
setInterval(() => current === "overview" && views.overview.enter(), 3000);

/* ===================================================================== create payment */
const PRESETS = [
  { id: "approved", label: "Approved", token: "tok_visa_approved", amount: 2500, hint: "201 · status authorized. Creates a ledger journal and a webhook." },
  { id: "declined", label: "Card declined", token: "tok_card_declined", amount: 2500, hint: "402 · failure_reason card_declined." },
  { id: "bank_error", label: "Bank error", token: "tok_bank_error", amount: 2500, hint: "402 · failure_reason bank_error." },
  { id: "timeout", label: "Bank timeout", token: "tok_bank_timeout", amount: 2500, hint: "201 · status pending (the bank did not answer in time)." },
  { id: "review", label: "Manual review (token)", token: "tok_review", amount: 2500, hint: "201 · status requires_review." },
  { id: "review_amount", label: "Review by amount", token: "tok_visa_approved", amount: 500000, hint: "201 · requires_review: an amount ≥ 500,000 triggers a fraud review." },
  { id: "block", label: "Fraud block", token: "tok_visa_approved", amount: 1000000, hint: "402 · fraud_blocked: an amount ≥ 1,000,000 is blocked." },
  { id: "invalid", label: "Invalid request", token: "", amount: 2500, hint: "400 · invalid_request (payment_method.token is missing)." },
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
  $("#preset-hint").textContent = "Expected: " + p.hint;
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
      ${body.fraud ? `<dt>fraud</dt><dd>${esc(body.fraud.decision)} · score ${esc(body.fraud.score)}${body.fraud.fallback_used ? " · <b>fallback</b>" : ""}</dd>` : ""}
      <dt>trace_id</dt><dd class="mono">${esc(body.trace_id || body.error?.trace_id || r.headers["x-trace-id"] || "—")}</dd>
      ${r.headers["retry-after"] ? `<dt>Retry-After</dt><dd>${esc(r.headers["retry-after"])} s</dd>` : ""}
    </dl>
    ${pid ? `<div class="actions" style="margin-top:10px"><button class="primary" data-trace="${esc(pid)}">View full trace →</button></div>` : ""}
    <details open><summary>JSON body</summary><pre class="mono">${esc(JSON.stringify(body, null, 2))}</pre></details>
    <details><summary>Headers</summary><pre class="mono">${esc(Object.entries(r.headers).map(([k, v]) => `${k}: ${v}`).join("\n"))}</pre></details>`;
}

async function sendPayment() {
  const btns = $$("#pay-form button");
  btns.forEach((b) => (b.disabled = true));
  $("#pay-result").innerHTML = '<span class="badge running">sending… (the first request can take ~20 s because of the cold start)</span>';
  try {
    const r = await api("/api/payments", { body: { request: formBody(), idempotency_key: $("#f-key").value, omit_key: $("#f-omit").checked } });
    $("#pay-result").innerHTML = renderResponse(r);
    history_.unshift({ at: new Date(), key: $("#f-omit").checked ? "(no key)" : $("#f-key").value, r });
    $("#pay-history").innerHTML = `<table class="table"><thead><tr><th>Time</th><th>HTTP</th><th>Status</th><th>payment_id</th><th>Idempotency-Key</th><th class="num">Latency</th></tr></thead><tbody>${
      history_.map((h) => `<tr><td>${h.at.toLocaleTimeString("en-GB")}</td><td>${httpBadge(h.r.status)}</td><td>${h.r.body.status ? badge(h.r.body.status) : esc(h.r.body.error?.code || "")}</td>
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
  { id: "approved", name: "Approved payment", expect: "201 · authorized", run: async (ctx) => {
      ctx.key = uuid(); const r = await post(base(), ctx.key); ctx.approved = r;
      return [r, r.status === 201 && r.body.status === "authorized"]; } },
  { id: "replay", name: "Retry with the same key (replay)", expect: "201 · Idempotent-Replayed: true · same payment_id", run: async (ctx) => {
      const r = await post(base(), ctx.key);
      return [r, r.status === 201 && r.headers["idempotent-replayed"] === "true" && r.body.payment_id === ctx.approved?.body.payment_id]; } },
  { id: "conflict", name: "Same key, different body", expect: "409 · idempotency_conflict", run: async (ctx) => {
      const r = await post(withToken("tok_card_declined"), ctx.key);
      return [r, r.status === 409 && r.body.error?.code === "idempotency_conflict"]; } },
  { id: "declined", name: "Card declined", expect: "402 · card_declined", run: async () => {
      const r = await post(withToken("tok_card_declined")); return [r, r.status === 402 && r.body.failure_reason === "card_declined"]; } },
  { id: "bank_error", name: "Bank error", expect: "402 · bank_error", run: async () => {
      const r = await post(withToken("tok_bank_error")); return [r, r.status === 402 && r.body.failure_reason === "bank_error"]; } },
  { id: "timeout", name: "Bank timeout", expect: "201 · pending", run: async () => {
      const r = await post(withToken("tok_bank_timeout")); return [r, r.status === 201 && r.body.status === "pending"]; } },
  { id: "review", name: "Review by token", expect: "201 · requires_review", run: async () => {
      const r = await post(withToken("tok_review")); return [r, r.status === 201 && r.body.status === "requires_review"]; } },
  { id: "review_amount", name: "Review by amount (500,000)", expect: "201 · requires_review", run: async () => {
      const r = await post({ ...base(), amount_minor: 500000 }); return [r, r.status === 201 && r.body.status === "requires_review"]; } },
  { id: "block", name: "Fraud block (1,000,000)", expect: "402 · fraud_blocked", run: async () => {
      const r = await post({ ...base(), amount_minor: 1000000 }); return [r, r.status === 402 && r.body.failure_reason === "fraud_blocked"]; } },
  { id: "invalid", name: "Invalid body (no token)", expect: "400 · invalid_request", run: async () => {
      const r = await post({ ...base(), payment_method: {} }); return [r, r.status === 400 && r.body.error?.code === "invalid_request"]; } },
  { id: "no_key", name: "No Idempotency-Key", expect: "400 · invalid_request", run: async () => {
      const r = await api("/api/payments", { body: { request: base(), omit_key: true } });
      return [r, r.status === 400 && r.body.error?.code === "invalid_request"]; } },
  { id: "get", name: "Get the approved payment", expect: "200 · same status", run: async (ctx) => {
      const r = await api("/api/payments/" + ctx.approved?.body.payment_id);
      return [r, r.status === 200 && r.body.status === "authorized"]; } },
  { id: "not_found", name: "Get a missing payment", expect: "404 · not_found", run: async () => {
      const r = await api("/api/payments/pay_does_not_exist"); return [r, r.status === 404 && r.body.error?.code === "not_found"]; } },
  { id: "async", name: "Async path of the approved payment", expect: "outbox sent · 1 balanced journal · webhook delivered", run: async (ctx) => {
      const pid = ctx.approved?.body.payment_id; let t, ok = false;
      for (let i = 0; i < 45 && !ok; i++) {
        t = await api(`/api/payments/${pid}/trace`);
        ok = t.outbox?.every((o) => o.sent_at) && t.journals?.length === 1 && t.journals[0].entries?.length >= 2 && t.webhooks?.some((w) => w.status === "delivered");
        if (!ok) await new Promise((res) => setTimeout(res, 2000));
      }
      const r = { status: 200, latency_ms: 0, body: { payment_id: pid,
        status: `${t.journals?.length || 0} journal(s) · webhook ${t.webhooks?.[0]?.status || "pending"}` }, headers: {} };
      return [r, ok]; } },
];
const post = (request, key) => api("/api/payments", { body: { request, idempotency_key: key || uuid() } });

function renderCases(results = {}) {
  $("#cases-table").innerHTML = `<thead><tr><th>#</th><th>Case</th><th>Expected</th><th>Got</th><th>payment_id</th><th class="num">Latency</th><th>Result</th></tr></thead><tbody>${
    CASES.map((c, i) => {
      const r = results[c.id];
      const got = r?.r ? `${httpBadge(r.r.status)} ${esc(r.r.body.status || r.r.body.failure_reason || r.r.body.error?.code || "")}${r.r.headers?.["idempotent-replayed"] === "true" ? " ↺" : ""}` : r?.error ? esc(r.error) : "";
      const pid = r?.r?.body?.payment_id;
      const res = !r ? "" : r.running ? '<span class="badge running">running</span>' : r.ok ? '<span class="badge good">PASS</span>' : '<span class="badge critical">FAIL</span>';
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
  $("#cases-summary").innerHTML = `<span class="${passed === CASES.length ? "pass" : "fail"}">${passed} of ${CASES.length} cases pass.</span>`;
  btn.disabled = false;
});

/* ===================================================================== payments & trace */
views.payments = {
  async enter() {
    const st = $("#pay-filter").value;
    try {
      const rows = await api("/api/payments?limit=200" + (st ? "&status=" + st : ""));
      $("#pay-table").innerHTML = `<thead><tr><th>Created</th><th>payment_id</th><th>Status</th><th class="num">Amount</th><th>Seller</th><th>Async</th></tr></thead><tbody>${
        rows.map((p) => `<tr data-id="${esc(p.payment_id)}"><td>${time(p.created_at)}</td><td class="mono">${esc(p.payment_id)}</td>
          <td>${badge(p.status)}${p.failure_reason ? ` <span class="muted">${esc(p.failure_reason)}</span>` : ""}</td>
          <td class="num">${money(p.amount_minor, p.currency)}</td><td>${esc(p.seller_id)}</td>
          <td title="published events / journals">${p.events_sent} ev · ${p.journals} jr</td></tr>`).join("") || '<tr><td colspan="6" class="muted">No payments yet.</td></tr>'}</tbody>`;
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
  $("#trace").innerHTML = '<span class="badge running">loading trace…</span>';
  let t;
  try { t = await api(`/api/payments/${encodeURIComponent(id)}/trace`); }
  catch (e) { $("#trace").innerHTML = `<div class="errors">${esc(e.message)}</div>`; return; }
  if (!t.payment) { $("#trace").innerHTML = `<p class="muted">There is no payment ${esc(id)} in PostgreSQL.</p>`; return; }
  const p = t.payment;
  const terminal = ["authorized", "failed", "pending", "requires_review"].includes(p.status);
  const ev = t.outbox[0];
  const step = (state, mark, title, body) => `<li class="${state}" data-mark="${mark}"><h3>${title}</h3>${body}</li>`;
  const entries = (j) => !j.entries ? '<p class="muted">Audit journal without entries (only payment.authorized moves money).</p>' : `<table class="table"><thead><tr><th>Account</th><th>D/C</th><th class="num">Amount</th></tr></thead><tbody>${
    (j.entries || []).map((e) => `<tr><td class="mono">${esc(e.account)}</td><td>${e.direction === "D" ? "Debit" : "Credit"}</td><td class="num">${money(e.amount_minor, j.currency)}</td></tr>`).join("")}</tbody></table>`;
  const wh = t.webhooks[0];
  $("#trace").innerHTML = `
    <div class="actions" style="margin-bottom:10px">${badge(p.status)} <b>${money(p.amount_minor, p.currency)}</b>
      <span class="muted">seller ${esc(p.seller_id)}</span><button class="ghost" id="trace-reload">Reload</button></div>
    <ol class="timeline">
      ${step(terminal ? "done" : "missing", "1", "Synchronous API: payment-api → fraud → bank → PostgreSQL", `<dl class="kv">
        <dt>payment_id</dt><dd class="mono">${esc(p.payment_id)}</dd><dt>trace_id</dt><dd class="mono">${esc(p.trace_id)}</dd>
        <dt>Fraud</dt><dd>${esc(p.fraud_decision || "—")} · score ${esc(p.fraud_score ?? "—")}${p.fraud_fallback ? " · <b>fallback used</b>" : ""}</dd>
        <dt>Bank</dt><dd>${esc(p.bank_reference || p.failure_reason || "—")}</dd>
        <dt>Created / updated</dt><dd>${time(p.created_at)} → ${time(p.updated_at)} (${ms(p.created_at, p.updated_at)})</dd></dl>`)}
      ${step(ev ? (ev.sent_at ? "done" : "missing") : "na", "2", "Outbox (same transaction as the payment)", ev ? t.outbox.map((o) => `<dl class="kv">
        <dt>event</dt><dd class="mono">${esc(o.event_type)} · ${esc(o.event_id)}</dd>
        <dt>Published to SQS</dt><dd>${o.sent_at ? `${time(o.sent_at)} (${ms(o.created_at, o.sent_at)} after commit)` : "<b>pending</b>: the outbox relay will publish it"}</dd>
        <dt>Attempts</dt><dd>${o.attempts}</dd></dl>`).join("") : '<p class="muted">No events.</p>')}
      ${step(t.journals.length ? "done" : "missing", "3", "Ledger (SQS payment-events → ledger-worker)", t.journals.length ? t.journals.map((j) => `
        <dl class="kv"><dt>journal</dt><dd class="mono">${esc(j.journal_id)}</dd><dt>Recorded</dt><dd>${time(j.created_at)} (${ms(p.created_at, j.created_at)} after the payment)</dd></dl>${entries(j)}`).join("")
        : '<p class="muted">No journal yet: the event is in SQS or waiting for the outbox relay.</p>')}
      ${step(wh ? (wh.status === "delivered" ? "done" : "missing") : "na", "4", "Seller webhook (SQS notifications → webhook-worker)", wh ? t.webhooks.map((w) => `<dl class="kv">
        <dt>Status</dt><dd><span class="badge ${w.status === "delivered" ? "good" : w.status === "failed" ? "critical" : "warning"}">${esc(w.status)}</span> · ${w.attempts} attempt(s) · HTTP ${esc(w.last_status_code)}</dd>
        <dt>Endpoint</dt><dd class="mono">${esc(w.endpoint)}</dd><dt>Signature</dt><dd class="mono">${esc(w.signature)}</dd>
        <dt>Updated</dt><dd>${time(w.updated_at)}</dd></dl>`).join("") : '<p class="muted">No deliveries recorded yet.</p>')}
      ${step(t.logs.length ? "done" : "na", "5", `Logs with this trace_id / payment_id (${t.logs.length})`,
        `<pre class="console mono" style="max-height:260px">${t.logs.map((l) => esc(logLine(l))).join("\n") || "no lines"}</pre>`)}
    </ol>${t.errors?.length ? `<div class="errors">${t.errors.map(esc).join("<br>")}</div>` : ""}`;
  $("#trace-reload").addEventListener("click", () => loadTrace(id));
}

/* ===================================================================== ledger */
views.ledger = {
  async enter() {
    let l;
    try { l = await api("/api/ledger"); } catch (e) { $("#balances").innerHTML = `<tr><td class="fail">${esc(e.message)}</td></tr>`; return; }
    const D = l.balances.reduce((a, b) => a + Number(b.debits), 0), C = l.balances.reduce((a, b) => a + Number(b.credits), 0);
    $("#ledger-kpis").innerHTML = kpi("Σ debits", money(D)) + kpi("Σ credits", money(C)) +
      kpi("Difference", money(D - C), D === C ? '<span class="pass">✓ balanced</span>' : '<span class="fail">✕ unbalanced</span>') +
      kpi("Accounts", l.balances.length);
    $("#balances").innerHTML = `<thead><tr><th>Account</th><th class="num">Debits</th><th class="num">Credits</th><th class="num">Balance (D − C)</th><th class="num">Entries</th></tr></thead><tbody>${
      l.balances.map((b) => `<tr><td class="mono">${esc(b.account)}</td><td class="num">${money(b.debits)}</td><td class="num">${money(b.credits)}</td>
        <td class="num">${money(b.debits - b.credits)}</td><td class="num">${b.entries}</td></tr>`).join("") || '<tr><td colspan="5" class="muted">Empty ledger.</td></tr>'}</tbody>`;
    $("#journals").innerHTML = l.journals.map((j) => `<div style="margin-bottom:12px"><div class="actions"><span class="mono">${esc(j.journal_id)}</span>
      <a href="#" data-trace="${esc(j.payment_id)}" class="mono">${esc(j.payment_id)}</a><span class="muted">${time(j.created_at)}</span></div>
      ${j.entries ? `<table class="table">${j.entries.map((e) => `<tr><td class="mono">${esc(e.account)}</td><td>${e.direction}</td><td class="num">${money(e.amount_minor, j.currency)}</td></tr>`).join("")}</table>` : '<p class="muted">No entries: audit event (not authorized).</p>'}</div>`).join("")
      || '<p class="muted">No journals.</p>';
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
          <div class="value">${v.visible}</div><div class="sub">${v.in_flight} in flight · ${v.delayed} delayed${dlq ? (v.visible ? " · <b class='fail'>check</b>" : " · empty ✓") : ""}</div>
          <div class="spark" data-q="${name}"></div></div>`;
      }).join("");
      $$(".spark").forEach((s) => Charts.sparkline(s, qHistory[s.dataset.q], Charts.css(color[s.dataset.q])));
    } catch (e) { $("#queue-cards").innerHTML = `<div class="errors">${esc(e.message)}</div>`; }
    try {
      const rows = await api("/api/webhooks");
      $("#webhooks").innerHTML = `<thead><tr><th>Updated</th><th>payment_id</th><th>Status</th><th class="num">Attempts</th><th>HTTP</th><th>Signature</th></tr></thead><tbody>${
        rows.map((w) => `<tr><td>${time(w.updated_at)}</td><td class="mono"><a href="#" data-trace="${esc(w.payment_id)}">${esc(w.payment_id)}</a></td>
          <td><span class="badge ${w.status === "delivered" ? "good" : w.status === "failed" ? "critical" : "warning"}">${esc(w.status)}</span></td>
          <td class="num">${w.attempts}</td><td>${esc(w.last_status_code)}</td><td class="mono muted">${esc(String(w.signature || "").slice(0, 34))}…</td></tr>`).join("")
          || '<tr><td colspan="6" class="muted">No deliveries.</td></tr>'}</tbody>`;
    } catch (e) { $("#webhooks").innerHTML = `<tr><td class="fail">${esc(e.message)}</td></tr>`; }
  },
};
setInterval(() => current === "queues" && views.queues.enter(), 2000);

/* ===================================================================== jobs */
const RUNNERS = [
  { job: "demo", title: "End-to-end demo", text: "One approved payment followed through outbox, ledger and webhook (client/demo.py)." },
  { job: "scenarios", title: "Functional scenarios (CLI)", text: "The 8 cases of client/scenarios.py with assertions." },
  { job: "test-infra", title: "Check infrastructure", text: "Checks that the contract resources exist (tests/p1_infra)." },
  { job: "tests-p2", title: "P2 unit tests", text: "Synchronous path: idempotency, fraud, bank." },
  { job: "tests-p3", title: "P3 unit tests", text: "Asynchronous path: relay, ledger, webhooks." },
  { job: "tests-p4", title: "P4 client tests", text: "HTTP client, mock and load test (uses client/.venv)." },
  { job: "chaos-a", title: "Scenario A · instance failure", text: "Kills the payment-api container in the middle of the load. The client retries with the same key: 0 duplicates.",
    params: [["PRE_S", 10, "s before"], ["POST_S", 30, "s after"], ["RATE", 4, "req/s"]], evidence: "chaos-a" },
  { job: "chaos-b", title: "Scenario B · AZ failure", text: "Kills the warm Lambdas and stops the PostgreSQL writer (everything in AZ-a). A probe measures the outage window.",
    params: [["DOWN_S", 30, "s down"], ["PRE_S", 10, "s before"], ["POST_S", 40, "s after"], ["RATE", 2, "req/s"]], evidence: "chaos-b" },
  { job: "chaos-c", title: "Scenario C · database outage", text: "PostgreSQL down for 2–5 min. The API answers 503 + Retry-After; events wait in SQS and drain on recovery.",
    params: [["DOWN_S", 180, "s down"], ["PRE_S", 15, "s before"], ["POST_S", 90, "s after"], ["RATE", 3, "req/s"]], evidence: "chaos-c" },
  { job: "loadtest", title: "Load test", text: "Open-loop rate with 503 retries. The CSV is written to prototype/build/dashboard/ and charted at the end.",
    params: [["rps", 5, "req/s"], ["duration", 30, "seconds"], ["concurrency", 16, "threads"]] },
];
const simple = RUNNERS.filter((r) => !r.params), heavy = RUNNERS.filter((r) => r.params);
$("#runners").innerHTML = `<div class="card runner"><h2>Demo and tests</h2><table class="table">${simple.map((r) =>
  `<tr><td><b>${r.title}</b><br><span class="muted">${r.text}</span></td><td class="num"><button class="ghost" data-job="${r.job}">Run</button></td></tr>`).join("")}</table></div>` +
  heavy.map((r) => `<div class="card runner" data-runner="${r.job}"><h2>${r.title}</h2><p>${r.text}</p>
  ${r.params ? `<div class="params">${r.params.map(([k, v, u]) => `<label>${k} <small>${u}</small><input type="number" name="${k}" value="${v}"></label>`).join("")}</div>` : ""}
  <div class="actions"><button class="primary" data-job="${r.job}">Run</button>
  ${r.evidence ? `<a href="#" data-goto="evidence" data-ev="${r.evidence}">view evidence</a>` : ""}</div></div>`).join("");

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
  const label = { running: "running", stopping: "stopping", ok: "finished OK", failed: `failed (exit code ${j.exit_code})`, stopped: "stopped" }[j.state];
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
    || '<p class="muted">No matches.</p>';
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
  target.innerHTML = '<span class="badge running">loading…</span>';
  let f;
  try { f = await api("/api/evidence/file?path=" + encodeURIComponent(path)); }
  catch (e) { target.innerHTML = `<div class="errors">${esc(e.message)}</div>`; return; }
  const rows = f.rows;
  const cols = rows.length ? Object.keys(rows[0]) : [];
  target.innerHTML = '<div class="stats"></div><div class="plot"></div><details><summary>Table (first 300 rows)</summary><div class="scroll"><table class="table"></table></div></details>';
  $(".scroll table", target).innerHTML = `<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${
    rows.slice(0, 300).map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`).join("")}</tbody>`;
  const plot = $(".plot", target), stats = $(".stats", target);
  const bands = await faultBands(path);

  if (cols.includes("payment_events")) {           // chaos-c queue depth
    const xs = rows.map((r) => Number(r.t_ms) / 1000);
    const mk = (k, label, v) => ({ label, color: Charts.css(v), points: rows.map((r, i) => ({ x: xs[i], y: Number(r[k]) })) });
    Charts.lines(plot, [mk("payment_events", "payment-events", "--s1"), mk("notifications", "notifications", "--s3"),
      mk("events_dlq", "DLQ events", "--s2"), mk("notif_dlq", "DLQ notifications", "--s4")],
      { xTitle: "seconds since start", yTitle: "messages", bands });
    stats.innerHTML = stat("Samples", rows.length) + stat("Max. in payment-events", Math.max(...rows.map((r) => +r.payment_events))) +
      stat("DLQ at the end", +rows.at(-1).events_dlq + +rows.at(-1).notif_dlq);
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
  const okLabel = probe ? "valid" : "2xx";
  const ok = codes.filter(isOk).length;
  const groups = [
    { key: "good", label: probe ? "valid response (404 expected)" : "2xx success", color: Charts.css("--good") },
    { key: "warning", label: "4xx", color: Charts.css("--warning") },
    { key: "critical", label: "5xx / network error (0)", color: Charts.css("--critical") },
  ];
  const byCode = {};
  codes.forEach((c) => (byCode[c] = (byCode[c] || 0) + 1));
  if (cols.includes("latency_ms")) {
    const lat = rows.map((r) => Number(r.latency_ms)).filter((v) => !Number.isNaN(v)).sort((a, b) => a - b);
    const okLat = rows.filter((r) => isOk(+r[code])).map((r) => +r.latency_ms).sort((a, b) => a - b);
    const dur = Math.max(...rows.map(xOf)) || 1;
    stats.innerHTML = stat("Requests", rows.length) + stat("Success", `${((ok / rows.length) * 100).toFixed(1)} %`) +
      stat(`p50 (${okLabel})`, fmtMs(Charts.percentile(okLat, 50))) + stat(`p95 (${okLabel})`, fmtMs(Charts.percentile(okLat, 95))) +
      stat(`p99 (${okLabel})`, fmtMs(Charts.percentile(okLat, 99))) + stat("Max.", fmtMs(lat.at(-1))) +
      stat(probe ? "Valid responses/s" : "Throughput", `${(ok / dur).toFixed(1)} req/s`) +
      stat("Codes", Object.entries(byCode).map(([c, n]) => `${c}: ${n}`).join(" · "));
    Charts.scatter(plot, rows.map((r) => ({
      x: xOf(r), y: Number(r.latency_ms) || 0, group: cls(Number(r[code])),
      html: `<b>HTTP ${esc(r[code])}</b> · ${esc(r.latency_ms)} ms<br>t = ${xOf(r).toFixed(1)} s${r.attempts ? ` · ${esc(r.attempts)} attempt(s)` : ""}${r.payment_id ? `<br><span class="mono">${esc(r.payment_id)}</span>` : ""}`,
    })), { groups, xTitle: "seconds since start", yTitle: "latency (ms)", bands });
  } else {
    stats.innerHTML = stat("Requests", rows.length) + stat("Success", `${((ok / rows.length) * 100).toFixed(1)} %`) +
      stat("Retried", rows.filter((r) => +r.attempts > 1).length) +
      stat("Codes", Object.entries(byCode).map(([c, n]) => `${c}: ${n}`).join(" · "));
    Charts.scatter(plot, rows.map((r) => ({ x: xOf(r), y: Number(r.attempts) || 1, group: cls(Number(r[code])),
      html: `<b>HTTP ${esc(r[code])}</b> · ${esc(r.attempts)} attempt(s)<br>t = ${xOf(r).toFixed(1)} s` })),
      { groups, xTitle: "seconds since start", yTitle: "attempts per request", bands });
  }
}
/* Fault window read from the run's events.log, written by every chaos script:
   start = "DATABASE DOWN" / "AZ-a FAILURE" / "Terminating", end = "RECOVERED" / "RECOVERY". */
async function faultBands(csvPath) {
  const log = csvPath.replace(/[^/]+$/, "events.log");
  let text;
  try { text = (await api("/api/evidence/file?path=" + encodeURIComponent(log))).text || ""; } catch { return []; }
  const at = (re) => { const m = text.split("\n").find((l) => re.test(l))?.match(/\[t=\s*([\d.]+)s\]/); return m ? Number(m[1]) : null; };
  const start = at(/DATABASE DOWN|AZ-a FAILURE|Terminating/);
  if (start == null) return [];
  const end = at(/RECOVERED|RECOVERY/);
  const label = /DATABASE DOWN/.test(text) ? "database down" : /AZ-a/.test(text) ? "AZ down" : "container terminated";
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
    out.textContent = lines.map(logLine).join("\n") || "(no lines in the period)";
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
