"""PyWebView Home Launchpad Dashboard (Precision Athletic Biomechanics Console)."""

from __future__ import annotations

import json
from typing import Any

from calisthenics_coach.core.analytics import compute_kpis
from calisthenics_coach.session import run_live_session
from calisthenics_coach.storage.db import CoachDB
from calisthenics_coach.ui.replay import ReplayInspector


def _build_html(kpis: dict[str, Any], sets_list: list[dict[str, Any]], db_path: str) -> str:
    sets_json = json.dumps(sets_list[:20])
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>CalisthenicsCoach v1.0.0</title>
<style>
  :root {{
    --bg: #111315; --card: #171A1D; --border: #24282D;
    --orange: #FF5C00; --green: #22C55E; --amber: #F59E0B;
    --text: #FFFFFF; --muted: #8E98A2; --mono: #38BDF8;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--text); font-family: 'Inter', 'Segoe UI', sans-serif; padding: 20px 28px; }}
  .topbar {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 12px; margin-bottom: 22px; }}
  .nav {{ display: flex; gap: 24px; font-size: 13px; font-weight: 600; letter-spacing: 0.06em; }}
  .nav span {{ cursor: pointer; padding-bottom: 6px; color: var(--muted); }}
  .nav span.active {{ color: var(--text); border-bottom: 2px solid var(--green); }}
  .status {{ font-family: 'JetBrains Mono', Consolas, monospace; font-size: 11px; color: var(--green); }}
  .center-box {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 24px; margin-bottom: 22px; }}
  .cards {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 16px 0; }}
  .ex-card {{ background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 18px; cursor: pointer; }}
  .ex-card.selected {{ border-color: var(--green); }}
  .ex-title {{ font-size: 18px; font-weight: 700; margin-bottom: 6px; }}
  .ex-sub {{ font-family: Consolas, monospace; font-size: 11px; color: var(--mono); margin-bottom: 8px; }}
  .ex-flags {{ font-size: 12px; color: var(--muted); }}
  .toggles {{ display: flex; gap: 16px; margin: 16px 0; }}
  .seg {{ display: flex; border: 1px solid var(--border); border-radius: 6px; overflow: hidden; }}
  .seg button {{ background: var(--bg); color: var(--muted); border: none; padding: 10px 18px; cursor: pointer; font-weight: 600; font-size: 12px; }}
  .seg button.active-orange {{ background: var(--orange); color: #fff; }}
  .seg button.active-green {{ background: var(--green); color: #111315; }}
  .cta {{ width: 100%; background: var(--orange); color: #fff; border: none; border-radius: 8px; padding: 16px; font-size: 16px; font-weight: 700; cursor: pointer; margin-top: 8px; }}
  .sub-note {{ text-align: center; font-size: 12px; color: var(--muted); margin-top: 8px; font-family: Consolas, monospace; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 16px; }}
  .kpi-lbl {{ font-size: 11px; color: var(--muted); font-family: Consolas, monospace; margin-bottom: 6px; }}
  .kpi-val {{ font-size: 24px; font-weight: 700; font-variant-numeric: tabular-nums; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 12px; }}
  th, td {{ text-align: left; padding: 10px; border-bottom: 1px solid var(--border); font-family: Consolas, monospace; }}
</style>
</head>
<body>
  <div class="topbar">
    <div class="nav">
      <span class="active" onclick="showTab('home', this)">HOME</span>
      <span onclick="showTab('history', this)">HISTORY</span>
      <span onclick="showTab('settings', this)">SETTINGS</span>
    </div>
    <div class="status">LOCAL SQLITE DB • CONNECTED &nbsp;|&nbsp; AUDIO TTS: ENABLED</div>
  </div>

  <div id="tab-home">
    <div class="center-box">
      <div style="font-size:12px;color:var(--muted);font-family:Consolas,monospace;">START NEW COACHING SESSION</div>
      <div class="cards">
        <div id="card-pushup" class="ex-card selected" onclick="pickEx('pushup')">
          <div class="ex-title">PUSH-UPS</div>
          <div class="ex-sub">PRIMARY EXERCISE • ELBOW &amp; PLANK</div>
          <div class="ex-flags">Form Flags: Hip Sag, Asymmetry, Shallow Depth</div>
        </div>
        <div id="card-pullup" class="ex-card" onclick="pickEx('pullup')">
          <div class="ex-title">PULL-UPS</div>
          <div class="ex-sub">DEAD-HANG &amp; BAR CLEARANCE</div>
          <div class="ex-flags">Form Flags: Kipping Sway, No Lockout, Incomplete Pull</div>
        </div>
      </div>
      <div class="toggles">
        <div class="seg">
          <button id="btn-strict" class="active-orange" onclick="pickMode('strict')">STRICT MODE</button>
          <button id="btn-var" onclick="pickMode('variation')">VARIATION MODE</button>
        </div>
        <div class="seg">
          <button id="btn-cam" class="active-green" onclick="pickSrc('webcam')">LIVE WEBCAM</button>
          <button id="btn-vid" onclick="pickSrc('video')">VIDEO FILE</button>
        </div>
      </div>
      <button id="btn-start" class="cta" onclick="startSession()">&#9658; START COACHING SESSION</button>
      <div id="err-banner" style="display:none;margin-top:10px;padding:10px;border-radius:6px;background:#3b1414;border:1px solid #EF4444;color:#FCA5A5;font-size:12px;font-family:Consolas,monospace;"></div>
      <div class="sub-note">Hands-free posture lock + 3-2-1 countdown &bull; 100% Local RAM Inference</div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="kpi-lbl">WEEKLY VOLUME</div><div id="kpi-vol" class="kpi-val">{kpis['weekly_volume']} REPS ({kpis['weekly_delta_pct']:+.0f}%)</div></div>
      <div class="kpi"><div class="kpi-lbl">AVG STRICT SCORE</div><div id="kpi-score" class="kpi-val">{kpis['avg_strict_score']:.0f}%</div></div>
      <div class="kpi"><div class="kpi-lbl">CURRENT STREAK</div><div id="kpi-streak" class="kpi-val">{kpis['current_streak_days']} DAYS</div></div>
      <div class="kpi"><div class="kpi-lbl">LOCAL DB (SQLITE)</div><div class="kpi-val" style="font-size:12px;color:var(--mono);">{db_path}</div></div>
    </div>
  </div>

  <div id="tab-history" style="display:none;" class="center-box">
    <div style="font-size:14px;font-weight:700;margin-bottom:8px;">SAVED SETS (CLICK REPLAY)</div>
    <table id="hist-table"><tr><th>ID</th><th>EXERCISE</th><th>MODE</th><th>VALID</th><th>FLAGGED</th><th>DRIFT</th><th>ACTION</th></tr></table>
  </div>

  <div id="tab-settings" style="display:none;" class="center-box">
    <div style="font-size:14px;font-weight:700;margin-bottom:8px;">LOCAL ENGINE SETTINGS</div>
    <div class="sub-note" style="text-align:left;">Pose Backend: MediaPipe BlazePose (CPU, 24 FPS) &bull; Smoothing: One Euro Filter &bull; DB: {db_path}</div>
  </div>

<script>
  let state = {{ exercise: 'pushup', mode: 'strict', source: 'webcam' }};
  function renderHistory(sets) {{
    const tbl = document.getElementById('hist-table');
    tbl.innerHTML = '<tr><th>ID</th><th>EXERCISE</th><th>MODE</th><th>VALID</th><th>FLAGGED</th><th>DRIFT</th><th>ACTION</th></tr>';
    sets.forEach(s => {{
      const tr = document.createElement('tr');
      tr.innerHTML = `<td>#${{s.id}}</td><td>${{s.exercise.toUpperCase()}}</td><td>${{s.mode.toUpperCase()}}</td><td>${{s.valid_reps}}</td><td>${{s.rejected_reps}}</td><td>${{s.fatigue_drift_pct}}%</td><td><button onclick="pywebview.api.open_replay(${{s.id}})">REPLAY</button></td>`;
      tbl.appendChild(tr);
    }});
  }}
  renderHistory({sets_json});
  function showTab(name, el) {{
    ['home','history','settings'].forEach(t => document.getElementById('tab-'+t).style.display = t===name?'block':'none');
    document.querySelectorAll('.nav span').forEach(s => s.classList.remove('active'));
    el.classList.add('active');
  }}
  function pickEx(ex) {{
    state.exercise = ex;
    document.getElementById('card-pushup').classList.toggle('selected', ex==='pushup');
    document.getElementById('card-pullup').classList.toggle('selected', ex==='pullup');
  }}
  function pickMode(m) {{
    state.mode = m;
    document.getElementById('btn-strict').className = m==='strict' ? 'active-orange' : '';
    document.getElementById('btn-var').className = m==='variation' ? 'active-orange' : '';
  }}
  function pickSrc(s) {{
    state.source = s;
    document.getElementById('btn-cam').className = s==='webcam' ? 'active-green' : '';
    document.getElementById('btn-vid').className = s==='video' ? 'active-green' : '';
  }}
  let sessionBusy = false;
  async function startSession() {{
    if (sessionBusy) return;
    sessionBusy = true;
    const btn = document.getElementById('btn-start');
    btn.disabled = true;
    btn.textContent = 'SESSION RUNNING (CLOSE CAMERA WINDOW OR PRESS Q TO STOP)...';
    const banner = document.getElementById('err-banner');
    banner.style.display = 'none';
    try {{
      const res = await pywebview.api.start_session(state.exercise, state.mode, state.source);
      if (res && !res.ok) {{
        banner.textContent = 'Error: ' + res.error;
        banner.style.display = 'block';
      }} else if (res && res.kpis) {{
        document.getElementById('kpi-vol').textContent = `${{res.kpis.weekly_volume}} REPS (${{res.kpis.weekly_delta_pct >= 0 ? '+' : ''}}${{res.kpis.weekly_delta_pct.toFixed(0)}}%)`;
        document.getElementById('kpi-score').textContent = `${{res.kpis.avg_strict_score.toFixed(0)}}%`;
        document.getElementById('kpi-streak').textContent = `${{res.kpis.current_streak_days}} DAYS`;
        renderHistory(res.sets || []);
      }}
    }} finally {{
      sessionBusy = false;
      btn.disabled = false;
      btn.innerHTML = '&#9658; START COACHING SESSION';
    }}
  }}
</script>
</body>
</html>"""


class LaunchpadAPI:
    """JS-to-Python bridge for PyWebView."""

    def __init__(self, db: CoachDB) -> None:
        self.db = db

    def start_session(self, exercise: str, mode: str, source: str) -> dict[str, Any]:
        video_src: str | int = 0
        if source == "video":
            import webview  # type: ignore

            dlg = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
            files = webview.windows[0].create_file_dialog(dlg)
            if not files:
                return {"ok": True}
            video_src = files[0]
        try:
            set_id = run_live_session(exercise=exercise, mode=mode, video_source=video_src, db=self.db)
            sets_list = self.db.list_sets()
            kpis = compute_kpis(sets_list)
            return {"ok": True, "set_id": set_id, "kpis": kpis, "sets": sets_list[:20]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def open_replay(self, set_id: int) -> None:
        data = self.db.get_set(int(set_id))
        if data:
            ReplayInspector(data).run_window(db=self.db)


def launch_dashboard(db: CoachDB) -> None:
    import webview  # type: ignore

    sets_list = db.list_sets()
    kpis = compute_kpis(sets_list)
    html = _build_html(kpis, sets_list, str(db.db_path))
    api = LaunchpadAPI(db)
    webview.create_window("CalisthenicsCoach v1.0.0", html=html, js_api=api, width=1280, height=720)
    webview.start()
