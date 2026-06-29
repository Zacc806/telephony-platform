"""Operational monitoring dashboard.

A single self-contained HTML page (no build step, no external assets) served at
``/dashboard``. The page itself is public — it carries no data — and is mounted
*outside* the global ``X-API-Key`` guard so it can load in a browser. The data it
shows comes from the protected JSON endpoints (``/calls/stats``, ``/calls``,
``/calls/queue-status``), which the page calls with an API key the operator
enters once and we keep in ``localStorage``.
"""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["dashboard"])


_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telephony — Monitoring</title>
<style>
  :root {
    --bg:#0f1419; --panel:#1a2029; --panel2:#222a35; --line:#2d3744;
    --txt:#e6edf3; --muted:#8b98a5; --accent:#3b82f6;
    --green:#2ea043; --amber:#d29922; --red:#da3633; --grey:#6e7681;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--txt);
    font:14px/1.4 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; }
  header { display:flex; align-items:center; gap:16px; padding:14px 20px;
    background:var(--panel); border-bottom:1px solid var(--line); position:sticky; top:0; z-index:5; }
  header h1 { font-size:16px; margin:0; font-weight:600; }
  header .spacer { flex:1; }
  .status { font-size:12px; color:var(--muted); }
  .status.err { color:var(--red); }
  input { background:var(--panel2); border:1px solid var(--line); color:var(--txt);
    padding:6px 10px; border-radius:6px; font-size:13px; }
  button { background:var(--accent); border:0; color:#fff; padding:6px 12px;
    border-radius:6px; cursor:pointer; font-size:13px; }
  button.ghost { background:var(--panel2); border:1px solid var(--line); }
  main { padding:20px; max-width:1200px; margin:0 auto; }
  .grid { display:grid; gap:16px; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:16px; }
  .card h2 { font-size:12px; text-transform:uppercase; letter-spacing:.06em;
    color:var(--muted); margin:0 0 12px; font-weight:600; }
  .kpis { display:flex; gap:24px; }
  .kpi .n { font-size:30px; font-weight:700; }
  .kpi .l { font-size:12px; color:var(--muted); }
  .row { display:flex; align-items:center; gap:8px; margin:6px 0; }
  .row .lbl { width:110px; color:var(--muted); font-size:12px; text-transform:capitalize; }
  .bar { flex:1; height:18px; background:var(--panel2); border-radius:4px; overflow:hidden; }
  .bar > span { display:block; height:100%; background:var(--accent); }
  .row .v { width:36px; text-align:right; font-variant-numeric:tabular-nums; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); }
  th { color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; }
  td.num { text-align:right; font-variant-numeric:tabular-nums; }
  .pill { display:inline-block; padding:1px 8px; border-radius:10px; font-size:11px; font-weight:600; }
  .pill.answered{background:rgba(46,160,67,.18);color:#4ac26b}
  .pill.no_answer,.pill.busy{background:rgba(210,153,34,.18);color:#e3b341}
  .pill.failed{background:rgba(218,54,51,.18);color:#f06b68}
  .pill.dropped,.pill.pending{background:rgba(110,118,129,.2);color:#adbac7}
  .pill.inbound{background:rgba(59,130,246,.18);color:#6aa6ff}
  .pill.outbound{background:rgba(110,118,129,.2);color:#adbac7}
  .full { grid-column:1/-1; }
  .empty { color:var(--muted); padding:12px 0; }
  a { color:var(--accent); }
</style>
</head>
<body>
<header>
  <h1>📞 Telephony Monitoring</h1>
  <span class="status" id="status">—</span>
  <span class="spacer"></span>
  <input id="apikey" type="password" placeholder="X-API-Key" size="22">
  <button class="ghost" id="save">Save key</button>
  <button id="refresh">Refresh</button>
</header>
<main>
  <div class="grid">
    <div class="card">
      <h2>Totals</h2>
      <div class="kpis">
        <div class="kpi"><div class="n" id="t-leads">–</div><div class="l">leads</div></div>
        <div class="kpi"><div class="n" id="t-calls24">–</div><div class="l">calls / 24h</div></div>
        <div class="kpi"><div class="n" id="t-calls">–</div><div class="l">calls total</div></div>
      </div>
    </div>
    <div class="card">
      <h2>Queue (live)</h2>
      <div id="queue" class="empty">…</div>
    </div>
    <div class="card">
      <h2>Call outcomes · last hour</h2>
      <div id="calls-hour"></div>
    </div>
    <div class="card">
      <h2>Call outcomes · last 24h</h2>
      <div id="calls-24h"></div>
    </div>
    <div class="card">
      <h2>Leads by status</h2>
      <div id="lead-status"></div>
    </div>
    <div class="card">
      <h2>Leads by funnel stage</h2>
      <div id="lead-funnel"></div>
    </div>
    <div class="card">
      <h2>Attempts distribution</h2>
      <div id="attempts"></div>
    </div>
    <div class="card full">
      <h2>Recent calls</h2>
      <table>
        <thead><tr><th>ID</th><th>Lead</th><th>Dir</th><th>Result</th>
          <th class="num">Dur (s)</th><th>Started</th><th>Recording</th></tr></thead>
        <tbody id="recent"></tbody>
      </table>
    </div>
  </div>
</main>
<script>
const $ = id => document.getElementById(id);
const REFRESH_MS = 10000;
let timer = null;

function key() { return localStorage.getItem("tp_api_key") || ""; }
$("apikey").value = key();
$("save").onclick = () => { localStorage.setItem("tp_api_key", $("apikey").value.trim()); load(); };
$("refresh").onclick = load;

async function api(path) {
  const r = await fetch(path, { headers: { "X-API-Key": key() } });
  if (!r.ok) throw new Error(path + " → " + r.status);
  return r.json();
}

function bars(el, obj, opts={}) {
  const entries = Object.entries(obj || {});
  const max = Math.max(1, ...entries.map(([,v]) => v));
  const hideZero = opts.hideZero;
  const rows = entries.filter(([,v]) => !hideZero || v > 0);
  if (!rows.length) { el.innerHTML = '<div class="empty">no data</div>'; return; }
  el.innerHTML = rows.map(([k,v]) =>
    `<div class="row"><span class="lbl">${k.replace(/_/g,' ')}</span>
     <span class="bar"><span style="width:${(v/max*100).toFixed(1)}%;${opts.color?'background:'+opts.color(k):''}"></span></span>
     <span class="v">${v}</span></div>`).join("");
}

const RESULT_COLOR = { answered:"#2ea043", no_answer:"#d29922", busy:"#d29922",
  failed:"#da3633", dropped:"#6e7681", pending:"#6e7681" };

function fmtTime(s){ if(!s) return "–"; const d=new Date(s);
  return d.toLocaleString([], {month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"}); }

function recentRows(calls){
  if(!calls.length) { $("recent").innerHTML = '<tr><td colspan="7" class="empty">no calls</td></tr>'; return; }
  $("recent").innerHTML = calls.map(c => `<tr>
    <td>${c.id}</td>
    <td><a href="#" title="lead ${c.lead_id}">#${c.lead_id}</a></td>
    <td><span class="pill ${c.direction}">${c.direction}</span></td>
    <td>${c.result ? `<span class="pill ${c.result}">${c.result}</span>` : '<span class="pill pending">pending</span>'}</td>
    <td class="num">${c.duration_seconds ?? 0}</td>
    <td>${fmtTime(c.started_at)}</td>
    <td>${c.recording_path ? '🎧' : '–'}</td>
  </tr>`).join("");
}

async function load() {
  if (!key()) { setStatus("Enter an API key to load data.", true); return; }
  setStatus("Loading…");
  try {
    const [stats, calls] = await Promise.all([ api("/calls/stats"), api("/calls?limit=25") ]);
    $("t-leads").textContent = stats.totals.leads;
    $("t-calls24").textContent = stats.totals.calls_last_24h;
    $("t-calls").textContent = stats.totals.calls;
    bars($("calls-hour"), stats.calls_last_hour, {hideZero:true, color:k=>RESULT_COLOR[k]});
    bars($("calls-24h"), stats.calls_last_24h, {hideZero:true, color:k=>RESULT_COLOR[k]});
    bars($("lead-status"), stats.leads_by_status, {hideZero:true});
    bars($("lead-funnel"), stats.leads_by_funnel, {hideZero:true});
    bars($("attempts"), stats.attempt_distribution);
    recentRows(calls);
    // Queue status is best-effort — Asterisk may be unreachable.
    try {
      const q = await api("/calls/queue-status");
      $("queue").innerHTML = '<pre style="margin:0;white-space:pre-wrap;font-size:12px">'
        + JSON.stringify(q, null, 2) + '</pre>';
    } catch(e) { $("queue").innerHTML = '<div class="empty">unavailable</div>'; }
    setStatus("Updated " + new Date().toLocaleTimeString());
  } catch (e) {
    setStatus(String(e.message || e), true);
  }
}

function setStatus(msg, err=false){ const s=$("status"); s.textContent=msg; s.className="status"+(err?" err":""); }

load();
timer = setInterval(load, REFRESH_MS);
</script>
</body>
</html>"""


@router.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
async def dashboard() -> HTMLResponse:
    """Serve the monitoring dashboard page (data is fetched client-side)."""
    return HTMLResponse(_PAGE)
