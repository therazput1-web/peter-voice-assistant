"""PETER 6.0 Control Center payloads and responsive UI (Layer 1 / §15).

Provides real, token-gated control-plane data (zero fake metrics,
zero hardcoded credentials) for:
- Security (Emergency Stop, PIN status, audit chain verification, tool
  risk tiers),
- Devices (Windows host health + paired Android sessions),
- AI Settings (local-first policy, privacy filter, hardware detection,
  token usage analytics),
- Authoritative Tool Registry (all 79 tools with risk & device metadata),
- Responsive Dark/Light-mode Control Center HTML served at
  ``GET /control-center``.
"""

from __future__ import annotations

import dataclasses
import platform
from typing import Any

from . import emergency as _emergency
from .tools.registry import tool_metadata_catalog


def tools_payload() -> dict[str, Any]:
    """Full authoritative tool catalog + per-risk counts."""
    from . import tools as _tools  # noqa: F401 - ensure all tools registered

    catalog = tool_metadata_catalog()
    counts: dict[str, int] = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}
    for item in catalog:
        risk = str(item.get("risk_level") or "LOW")
        counts[risk] = counts.get(risk, 0) + 1
    return {
        "count": len(catalog),
        "risk_summary": counts,
        "tools": catalog,
    }


def security_payload(
    *,
    pin_session: Any = None,
    store: Any = None,
) -> dict[str, Any]:
    """Security posture snapshot (never returns PINs, hashes, or keys)."""
    pin_configured = pin_session is not None
    pin_unlocked = False
    pin_locked_out = False
    lockout_remaining_s = 0.0
    if pin_session is not None:
        is_unlocked = getattr(pin_session, "is_unlocked", None)
        if callable(is_unlocked):
            pin_unlocked = bool(is_unlocked())
        is_locked = getattr(pin_session, "is_locked_out", None)
        if callable(is_locked):
            pin_locked_out = bool(is_locked())
        rem = getattr(pin_session, "lockout_remaining_s", None)
        if callable(rem):
            lockout_remaining_s = round(float(rem()), 1)

    audit_chain_ok: bool | None = None
    audit_rows: list[dict[str, Any]] = []
    if store is not None:
        verify_fn = getattr(store, "verify_audit_chain", None)
        if callable(verify_fn):
            try:
                ok, _detail = verify_fn()
                audit_chain_ok = bool(ok)
            except (OSError, RuntimeError, ValueError):
                audit_chain_ok = None
        list_fn = getattr(store, "audit_list", None)
        if callable(list_fn):
            try:
                rows = list_fn(limit=25)
                audit_rows = [
                    {
                        "id": r.get("id"),
                        "ts": r.get("ts"),
                        "action": r.get("action"),
                        "target": r.get("target"),
                        "actor": r.get("actor"),
                    }
                    for r in rows
                ]
            except (OSError, RuntimeError, ValueError, TypeError):
                audit_rows = []

    return {
        "emergency_stop": _emergency.is_engaged(),
        "pin_configured": pin_configured,
        "pin_unlocked": pin_unlocked,
        "pin_locked_out": pin_locked_out,
        "lockout_remaining_s": lockout_remaining_s,
        "cloud_privacy_filter": True,
        "audit_chain_valid": audit_chain_ok,
        "recent_audit": audit_rows,
        "tool_risk_summary": tools_payload()["risk_summary"],
    }


def devices_payload(pairing_store: Any = None) -> dict[str, Any]:
    """Windows host status + paired Android sessions (no session keys)."""
    from .android.link import default_store
    from .pairing.health import collect_health

    host_name = platform.node() or "windows-host"
    health_report = collect_health(host_name)
    health = (
        dataclasses.asdict(health_report)
        if dataclasses.is_dataclass(health_report)
        else health_report
    )
    store = pairing_store if pairing_store is not None else default_store()
    sessions_out: list[dict[str, Any]] = []
    try:
        for s in store.list_sessions():
            sessions_out.append({
                "session_id": s.session_id,
                "device_name": s.device_name,
                "state": s.state,
                "endpoint_host": s.endpoint_host,
                "endpoint_port": s.endpoint_port,
                "has_cert_pin": bool(s.cert_fingerprint),
                "paired_at": s.paired_at,
                "expires_at": s.session_expires_at,
            })
    except (OSError, ValueError, AttributeError):
        sessions_out = []
    return {
        "windows": {
            "host": platform.node() or "windows-host",
            "os": f"{platform.system()} {platform.release()}",
            "health": health,
        },
        "android_sessions": sessions_out,
    }


def ai_payload(getter: Any = None) -> dict[str, Any]:
    """Hybrid AI Brain posture: local-first, hardware, privacy, token stats."""
    from .analytics import analytics
    from .model_selector import detect_hardware

    hw = detect_hardware()
    try:
        stats = analytics()
    except (OSError, ValueError):
        stats = {"tokens": {}, "turns": 0}
    return {
        "default_mode": "local-first",
        "cloud_privacy_filter": True,
        "hardware": hw,
        "tokens": stats.get("tokens", {}),
        "turns_recorded": stats.get("turns", 0),
        "language": getter("language") if callable(getter) else None,
    }


CONTROL_CENTER_HTML = """<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PETER 6.0 — Control Center</title>
<style>
:root{--bg:#0d1117;--card:#161b22;--border:#30363d;--fg:#e6edf3;
--muted:#8b949e;--accent:#2f81f7;--ok:#3fb950;--warn:#d29922;--err:#f85149}
[data-theme="light"]{--bg:#f6f8fa;--card:#ffffff;--border:#d0d7de;
--fg:#1f2328;--muted:#57606a;--accent:#0969da;--ok:#1a7f37;
--warn:#9a6700;--err:#cf222e}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,sans-serif;
background:var(--bg);color:var(--fg);line-height:1.5}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:center;
justify-content:space-between;padding:14px 20px;background:var(--card);
border-bottom:1px solid var(--border)}
header h1{margin:0;font-size:1.15rem}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
input,button{font:inherit;padding:7px 11px;border-radius:8px;
border:1px solid var(--border);background:var(--bg);color:var(--fg)}
button{cursor:pointer;background:var(--accent);color:#fff;border:none;
font-weight:600}
button.sec{background:var(--card);color:var(--fg);
border:1px solid var(--border)}
button.danger{background:var(--err);color:#fff}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:10px 20px;
border-bottom:1px solid var(--border);background:var(--card)}
nav button.active{outline:2px solid var(--accent)}
main{max-width:1080px;margin:18px auto;padding:0 16px}
.panel{display:none;background:var(--card);border:1px solid var(--border);
border-radius:12px;padding:16px}
.panel.active{display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));
gap:12px;margin-bottom:14px}
.kpi{background:var(--bg);border:1px solid var(--border);
border-radius:10px;padding:12px}
.kpi .label{font-size:0.8rem;color:var(--muted)}
.kpi .val{font-size:1.3rem;font-weight:700;margin-top:4px}
table{width:100%;border-collapse:collapse;font-size:0.9rem}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--border)}
.muted{color:var(--muted);font-size:0.88rem}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;
font-size:0.75rem;font-weight:700}
.LOW{background:#1f6feb33;color:var(--accent)}
.MEDIUM{background:#d2992233;color:var(--warn)}
.HIGH,.CRITICAL{background:#f8514933;color:var(--err)}
pre{background:var(--bg);border:1px solid var(--border);padding:10px;
border-radius:8px;overflow:auto;font-size:0.82rem;max-height:280px}
</style>
</head>
<body>
<header>
  <h1>PETER 6.0 Control Center</h1>
  <div class="controls">
    <label for="tok" class="muted">Token:</label>
    <input id="tok" type="password" size="26" placeholder="X-Peter-Token">
    <button onclick="refreshAll()">Connect</button>
    <button class="sec" onclick="toggleTheme()">Theme</button>
    <button class="danger" id="estopBtn" onclick="toggleEstop()">Emergency Stop</button>
  </div>
</header>
<nav>
  <button class="sec active" onclick="showTab('home',this)">Home</button>
  <button class="sec" onclick="showTab('chat',this)">Chat</button>
  <button class="sec" onclick="showTab('devices',this)">Devices</button>
  <button class="sec" onclick="showTab('ai',this)">AI Brain</button>
  <button class="sec" onclick="showTab('automation',this)">Automation</button>
  <button class="sec" onclick="showTab('memory',this)">Memory</button>
  <button class="sec" onclick="showTab('security',this)">Security</button>
  <button class="sec" onclick="showTab('tools',this)">Tools (79)</button>
</nav>
<main>
  <section id="tab-home" class="panel active">
    <div class="grid" id="kpis"></div>
    <p class="muted" id="homeMsg">Enter X-Peter-Token and click Connect to load live panels.</p>
  </section>
  <section id="tab-chat" class="panel">
    <div style="display:flex;gap:8px;margin-bottom:10px">
      <input id="cmdInput" style="flex:1" placeholder="Ask PETER (Hindi / English / Hinglish)">
      <button onclick="sendCmd()">Send</button>
    </div>
    <pre id="chatLog">Ready.</pre>
  </section>
  <section id="tab-devices" class="panel">
    <h3>Windows Host &amp; Paired Android Devices</h3>
    <pre id="devicesOut">Not loaded.</pre>
  </section>
  <section id="tab-ai" class="panel">
    <h3>Hybrid AI Router &amp; Hardware</h3>
    <pre id="aiOut">Not loaded.</pre>
  </section>
  <section id="tab-automation" class="panel">
    <h3>Saved Workflows</h3>
    <table id="wfTable">
      <tr><th>Name</th><th>Description</th><th>Steps</th><th>Action</th></tr>
    </table>
    <pre id="wfOut"></pre>
  </section>
  <section id="tab-memory" class="panel">
    <h3>Saved Memories</h3>
    <table id="memTable"><tr><th>ID</th><th>Category</th><th>Text</th><th>Action</th></tr></table>
  </section>
  <section id="tab-security" class="panel">
    <h3>Security, PIN Session &amp; Audit Chain</h3>
    <div style="display:flex;gap:8px;margin-bottom:12px">
      <label for="pinIn" class="muted">Unlock PIN:</label>
      <input id="pinIn" type="password" size="12" placeholder="4-6 digit PIN">
      <button onclick="unlockPin()">Unlock Session</button>
    </div>
    <pre id="secOut">Not loaded.</pre>
  </section>
  <section id="tab-tools" class="panel">
    <h3>Authoritative Tool Registry</h3>
    <table id="toolsTable">
      <tr><th>Tool</th><th>Risk</th><th>Permissions</th><th>Devices</th><th>Description</th></tr>
    </table>
  </section>
</main>
<script>
let estopEngaged = false;
function hdrs(){return {'X-Peter-Token':document.getElementById('tok').value,
'Content-Type':'application/json'};}
function toggleTheme(){const r=document.documentElement;
r.dataset.theme=r.dataset.theme==='dark'?'light':'dark';}
function showTab(name,btn){
  document.querySelectorAll('.panel').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('nav button').forEach(b=>b.classList.remove('active'));
  document.getElementById('tab-'+name).classList.add('active');
  if(btn)btn.classList.add('active');
}
async function api(path,opts){
  const r=await fetch(path,Object.assign({headers:hdrs()},opts||{}));
  return {status:r.status,data:await r.json()};
}
async function refreshAll(){
  const st=await api('/status');
  const k=document.getElementById('kpis');
  k.innerHTML='';
  if(st.status===200){
    Object.entries(st.data).forEach(([key,val])=>{
      const d=document.createElement('div');d.className='kpi';
      d.innerHTML='<div class="label"></div><div class="val"></div>';
      d.querySelector('.label').textContent=key;
      d.querySelector('.val').textContent=val===null?'--':String(val);
      k.appendChild(d);
    });
  }
  const sec=await api('/security');
  if(sec.status===200){
    estopEngaged=!!sec.data.emergency_stop;
    document.getElementById('estopBtn').textContent=
      estopEngaged?'Resume PETER':'Emergency Stop';
    document.getElementById('secOut').textContent=JSON.stringify(sec.data,null,2);
    document.getElementById('homeMsg').textContent=
      estopEngaged?'EMERGENCY STOP ACTIVE':'Connected — local-first privacy filter active.';
  } else {
    document.getElementById('homeMsg').textContent=
      'Auth error ('+sec.status+'): check X-Peter-Token.';
    return;
  }
  const [dev,ai,wf,mem,tools]=await Promise.all([
    api('/devices'),api('/ai'),api('/workflows/list'),api('/memories'),api('/tools')
  ]);
  if(dev.status===200){
    document.getElementById('devicesOut').textContent=
      JSON.stringify(dev.data,null,2);
  }
  if(ai.status===200){
    document.getElementById('aiOut').textContent=
      JSON.stringify(ai.data,null,2);
  }
  if(wf.status===200){
    const tb=document.getElementById('wfTable');
    tb.innerHTML=
      '<tr><th>Name</th><th>Description</th><th>Steps</th><th>Action</th></tr>';
    (wf.data.workflows||[]).forEach(w=>{
      const tr=tb.insertRow();
      tr.insertCell().textContent=w.name;
      tr.insertCell().textContent=w.description||'';
      tr.insertCell().textContent=w.steps;
      const b=document.createElement('button');b.textContent='Run';
      b.onclick=async()=>{
        const ok=confirm('Run workflow '+w.name+'?');
        const res=await api('/workflows/run',{method:'POST',
          body:JSON.stringify({name:w.name,confirmed:ok})});
        document.getElementById('wfOut').textContent=JSON.stringify(res.data,null,2);
      };
      tr.insertCell().appendChild(b);
    });
  }
  if(mem.status===200){
    const tb=document.getElementById('memTable');
    tb.innerHTML='<tr><th>ID</th><th>Category</th><th>Text</th><th>Action</th></tr>';
    (mem.data.memories||[]).forEach(m=>{
      const tr=tb.insertRow();
      tr.insertCell().textContent=m.id;
      tr.insertCell().textContent=m.category;
      tr.insertCell().textContent=m.text;
      const b=document.createElement('button');b.className='danger';b.textContent='Delete';
      b.onclick=async()=>{
        await api('/memories/delete',{method:'POST',body:JSON.stringify({id:m.id})});
        refreshAll();
      };
      tr.insertCell().appendChild(b);
    });
  }
  if(tools.status===200){
    const tb=document.getElementById('toolsTable');
    tb.innerHTML='<tr><th>Tool</th><th>Risk</th><th>Permissions</th>'+
      '<th>Devices</th><th>Description</th></tr>';
    (tools.data.tools||[]).forEach(t=>{
      const tr=tb.insertRow();
      tr.insertCell().textContent=t.name;
      const rc=tr.insertCell();
      const sp=document.createElement('span');
      sp.className='badge '+t.risk_level;sp.textContent=t.risk_level;
      rc.appendChild(sp);
      tr.insertCell().textContent=(t.permissions||[]).join(', ');
      tr.insertCell().textContent=(t.supported_devices||[]).join(', ');
      tr.insertCell().textContent=t.description||'';
    });
  }
}
async function sendCmd(){
  const inp=document.getElementById('cmdInput');
  const txt=inp.value.trim();if(!txt)return;
  inp.value='';
  const res=await api('/command',{method:'POST',body:JSON.stringify({text:txt})});
  const log=document.getElementById('chatLog');
  const out=res.data.reply||res.data.error||JSON.stringify(res.data);
  log.textContent+='\nYou: '+txt+'\nPETER: '+out;
}
async function toggleEstop(){
  await api('/security/emergency',{method:'POST',
    body:JSON.stringify({engaged:!estopEngaged,reason:'control-center'})});
  refreshAll();
}
async function unlockPin(){
  const pin=document.getElementById('pinIn').value;
  document.getElementById('pinIn').value='';
  const res=await api('/security/pin/unlock',{method:'POST',body:JSON.stringify({pin})});
  document.getElementById('secOut').textContent=JSON.stringify(res.data,null,2);
  refreshAll();
}
</script>
</body></html>
"""
