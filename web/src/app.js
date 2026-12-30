import { computeFatigueDrift, computeKPIs } from "./core/analytics.js";
import { LM, SKELETON_EDGES, selectPrimarySubject } from "./core/geometry.js";
import { LandmarkSmoother } from "./core/one_euro_filter.js";
import { WebAudioCoach } from "./audio/coach.js";
import { ExerciseMode, SetPhase } from "./exercises/base.js";
import { PullUpEvaluator } from "./exercises/pullup.js";
import { PushUpEvaluator } from "./exercises/pushup.js";
import { LocalCoachStore } from "./storage/db.js";

const MODEL_URL =
  "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task";
const VISION_CDN = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/vision_bundle.mjs";
const WASM_CDN = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm";

const store = new LocalCoachStore();
const coach = new WebAudioCoach(true);
const smoother = new LandmarkSmoother();

const uiState = {
  exercise: "pushup",
  mode: ExerciseMode.STRICT,
  source: "webcam",
  facingMode: "user",
  videoFileUrl: null,
  landmarker: null,
  stream: null,
  rafId: null,
  running: false,
  paused: false,
  evaluator: null,
  keyframes: [],
  prevPhase: null,
  lastTick: -1,
  lastTsMs: 0,
  liveFps: 24,
  prevFrameTs: 0,
  replaySet: null,
  replayIdx: 0,
  replayPlaying: true,
  replaySpeed: 1.0,
  replayLoopRep: false,
  replayTimer: null,
};

const $ = (id) => document.getElementById(id);

function showTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  $(`tab-${tabName}`).classList.add("active");
  if (tabName === "home") refreshHome();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {});
}
  if (tabName === "history") refreshHistory();
}

function refreshHome() {
  const sets = store.listSets();
  const kpis = computeKPIs(sets);
  $("kpi-vol").textContent = `${kpis.weekly_volume} REPS (${kpis.weekly_delta_pct >= 0 ? "+" : ""}${kpis.weekly_delta_pct}%)`;
  $("kpi-score").textContent = `${kpis.avg_strict_score}%`;
  $("kpi-streak").textContent = `${kpis.current_streak_days} DAYS`;
}

function refreshHistory() {
  const tbody = $("history-tbody");
  tbody.innerHTML = "";
  for (const s of store.listSets()) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>#${s.id}</td>
      <td>${new Date(s.started_at).toLocaleString()}</td>
      <td>${s.exercise.toUpperCase()}</td>
      <td>${s.mode.toUpperCase()}</td>
      <td>${s.valid_reps}</td>
      <td>${s.rejected_reps}</td>
      <td>${s.fatigue_drift_pct}%</td>
      <td><button class="mini-btn" data-replay="${s.id}">REPLAY</button></td>`;
    tr.querySelector("button").addEventListener("click", () => openReplay(s.id));
    tbody.appendChild(tr);
  }
}

async function ensureLandmarker() {
  if (uiState.landmarker) return uiState.landmarker;
  const vision = await import(VISION_CDN);
  const fileset = await vision.FilesetResolver.forVisionTasks(WASM_CDN);
  uiState.landmarker = await vision.PoseLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: MODEL_URL, delegate: "GPU" },
    runningMode: "VIDEO",
    numPoses: 2,
    minPoseDetectionConfidence: 0.5,
    minTrackingConfidence: 0.5,
  });
  return uiState.landmarker;
}

async function startSession() {
  if (uiState.running) return;
  const errEl = $("home-error");
  errEl.classList.add("hidden");

  try {
    const video = $("webcam-video");
    if (uiState.source === "webcam") {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error(
          "Camera API unavailable. On Mobile Chrome, open this app over HTTPS (or localhost)."
        );
      }
      uiState.stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: uiState.facingMode },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      video.srcObject = uiState.stream;
    } else {
      if (!uiState.videoFileUrl) {
        errEl.textContent = "Please select a video file first.";
        errEl.classList.remove("hidden");
        return;
      }
      video.srcObject = null;
      video.src = uiState.videoFileUrl;
      video.loop = false;
    }
    await video.play();
    await ensureLandmarker();
  } catch (err) {
    stopCameraHardware();
    errEl.textContent = `Startup error: ${err.message || err}`;
    errEl.classList.remove("hidden");
    return;
  }

  smoother.reset();
  uiState.evaluator =
    uiState.exercise === "pushup" ? new PushUpEvaluator(uiState.mode) : new PullUpEvaluator(uiState.mode);
  uiState.keyframes = [];
  uiState.prevPhase = uiState.evaluator.phase;
  uiState.lastTick = -1;
  uiState.lastTsMs = 0;
  uiState.paused = false;
  uiState.running = true;
  uiState.prevFrameTs = performance.now() / 1000;

  $("hud-ex-title").textContent = uiState.exercise === "pushup" ? "PUSH-UPS" : "PULL-UPS";
  $("hud-mode-pill").textContent = `${uiState.mode.toUpperCase()} MODE`;
  $("hud-rep-ribbon").innerHTML = "";

  coach.start();
  showTab("live");
  uiState.rafId = requestAnimationFrame(loopFrame);
}

function stopCameraHardware() {
  if (uiState.rafId) {
    cancelAnimationFrame(uiState.rafId);
    uiState.rafId = null;
  }
  if (uiState.stream) {
    for (const track of uiState.stream.getTracks()) track.stop();
    uiState.stream = null;
  }
  const video = $("webcam-video");
  video.pause();
  video.srcObject = null;
}

function stopAndSaveSession() {
  if (!uiState.running) return;
  uiState.running = false;
  stopCameraHardware();

  const ev = uiState.evaluator;
  if (ev && (ev.reps.length > 0 || ev.validReps > 0)) {
    const setId = store.saveSet({
      exercise: uiState.exercise,
      mode: ev.mode,
      reps: ev.reps,
      skeletonKeyframes: uiState.keyframes.filter((_, i) => i % 2 === 0),
      transcript: coach.transcriptLog,
    });
    openReplay(setId);
  } else {
    showTab("home");
  }
}

function loopFrame() {
  if (!uiState.running) return;
  const video = $("webcam-video");
  const canvas = $("hud-canvas");
  const ctx = canvas.getContext("2d");

  if (video.readyState >= 2 && !uiState.paused) {
    if (canvas.width !== video.videoWidth || canvas.height !== video.videoHeight) {
      canvas.width = video.videoWidth || 1280;
      canvas.height = video.videoHeight || 720;
    }

    const nowSec = performance.now() / 1000;
    const dt = Math.max(nowSec - uiState.prevFrameTs, 1e-4);
    uiState.prevFrameTs = nowSec;
    uiState.liveFps = 0.85 * uiState.liveFps + 0.15 * Math.min(60, 1 / dt);

    const tsMs = Math.max(uiState.lastTsMs + 1, Math.round(performance.now()));
    uiState.lastTsMs = tsMs;
    const res = uiState.landmarker.detectForVideo(video, tsMs);

    let primary = null;
    const aspectRatio = canvas.height > 0 ? canvas.width / canvas.height : 1.0;
    if (res.landmarks && res.landmarks.length > 0) {
      const worldList = res.worldLandmarks || [];
      const dets = res.landmarks.map((lmList, pIdx) => {
        const wList = worldList[pIdx] || [];
        const d = {};
        lmList.forEach((lm, idx) => {
          const [sx, sy] = smoother.smooth(idx, lm.x, lm.y, nowSec);
          const wl = wList[idx];
          d[idx] = {
            x: sx,
            y: sy,
            visibility: lm.visibility ?? 1.0,
            ...(wl ? { wx: wl.x, wy: wl.y, wz: wl.z } : {}),
          };
        });
        return d;
      });
      primary = selectPrimarySubject(dets);
    }

    const evalOut = uiState.evaluator.evaluate(primary, nowSec, aspectRatio);
    handleCoachAudio(evalOut, nowSec);
    drawHudOverlay(ctx, canvas.width, canvas.height, primary, evalOut);
    updateTelemetryUI(evalOut);

    if (primary && evalOut.phase === SetPhase.ACTIVE) {
      uiState.keyframes.push({
        t: Math.round(nowSec * 100) / 100,
        rep_index: uiState.evaluator.reps.length + 1,
        flags: evalOut.activeFlags,
        landmarks: Object.fromEntries(
          Object.entries(primary).map(([k, v]) => [k, [Math.round(v.x * 10000) / 10000, Math.round(v.y * 10000) / 10000]])
        ),
      });
    }
  }
  if (uiState.running) uiState.rafId = requestAnimationFrame(loopFrame);
}

function handleCoachAudio(ev, nowSec) {
  if (ev.phase !== uiState.prevPhase) {
    if (ev.phase === SetPhase.HOLD_CONFIRM) coach.playChime("lock");
    else if (ev.phase === SetPhase.ACTIVE) coach.speak("Begin");
    uiState.prevPhase = ev.phase;
  }
  if (ev.phase === SetPhase.COUNTDOWN && ev.countdownRemaining > 0) {
    const tick = Math.floor(ev.countdownRemaining) + 1;
    if (tick !== uiState.lastTick) {
      uiState.lastTick = tick;
      coach.playChime("tick");
    }
  }
  if (ev.completedRep) {
    if (ev.completedRep.is_valid) {
      coach.playChime("valid");
      coach.speak(String(ev.validReps));
    } else {
      coach.playChime("reject");
      if (ev.completedRep.form_flags.length) coach.warnFlag(ev.completedRep.form_flags[0], nowSec);
    }
  } else if (ev.activeFlags.length && ev.phase === SetPhase.ACTIVE) {
    coach.warnFlag(ev.activeFlags[0], nowSec);
  }
}

function drawHudOverlay(ctx, w, h, landmarks, ev) {
  ctx.clearRect(0, 0, w, h);
  if (!landmarks) return;
  const hipWarn = ev.activeFlags.some((f) => f === "HIP_SAG" || f === "KIPPING_SWAY");

  ctx.lineWidth = 2;
  ctx.strokeStyle = "rgba(34, 197, 94, 0.7)";
  for (const [a, b] of SKELETON_EDGES) {
    const pa = landmarks[a];
    const pb = landmarks[b];
    if (pa && pb && pa.visibility >= 0.4 && pb.visibility >= 0.4) {
      ctx.beginPath();
      ctx.moveTo(pa.x * w, pa.y * h);
      ctx.lineTo(pb.x * w, pb.y * h);
      ctx.stroke();
    }
  }

  for (const idx of Object.values(LM)) {
    const lm = landmarks[idx];
    if (!lm || lm.visibility < 0.35) continue;
    const isHip = idx === LM.LEFT_HIP || idx === LM.RIGHT_HIP;
    ctx.strokeStyle = hipWarn && isHip ? "#F59E0B" : "#22C55E";
    ctx.beginPath();
    ctx.arc(lm.x * w, lm.y * h, 5, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Draw live angle annotation next to the more visible elbow
  const le = landmarks[LM.LEFT_ELBOW];
  const re = landmarks[LM.RIGHT_ELBOW];
  const elbow = (le?.visibility ?? 0) >= (re?.visibility ?? 0) ? le : re;
  if (elbow && elbow.visibility >= 0.35) {
    ctx.font = "bold 16px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#111315";
    ctx.fillRect(elbow.x * w + 10, elbow.y * h - 22, 62, 22);
    ctx.fillStyle = "#38BDF8";
    ctx.fillText(`${Math.round(ev.primaryAngle)}°`, elbow.x * w + 16, elbow.y * h - 6);
  }
}

function updateTelemetryUI(ev) {
  $("hud-phase-pill").textContent = `PHASE: ${ev.phase}`;
  $("hud-fps").textContent = `${Math.round(uiState.liveFps)} FPS • ${ev.cameraView.toUpperCase()}`;
  $("hud-rep-count").textContent = String(ev.validReps).padStart(2, "0");
  $("hud-sub-counts").textContent = `TARGET: 20 • REJECTED: ${ev.rejectedReps}`;
  $("hud-stage-pill").textContent = `STAGE: ${ev.repStage}`;

  const badge = $("hud-form-badge");
  if (ev.activeFlags.length) {
    badge.textContent = `FLAG: ${ev.activeFlags[0]}`;
    badge.className = "form-badge warn";
  } else {
    badge.textContent = "VALID FORM";
    badge.className = "form-badge valid";
  }

  const cdEl = $("hud-countdown");
  if (ev.phase === SetPhase.COUNTDOWN && ev.countdownRemaining > 0) {
    cdEl.textContent = String(Math.floor(ev.countdownRemaining) + 1);
    cdEl.classList.remove("hidden");
  } else {
    cdEl.classList.add("hidden");
  }

  const hintEl = $("hud-framing-hint");
  if (ev.framingHint) {
    hintEl.textContent = ev.framingHint;
    hintEl.classList.remove("hidden");
  } else {
    hintEl.classList.add("hidden");
  }

  $("m-rom").textContent = `${ev.primaryAngle}°`;
  const pct = Math.max(0, Math.min(100, ((180 - ev.primaryAngle) / 100) * 100));
  $("m-rom-bar").style.width = `${pct}%`;
  $("m-hip").textContent = `${ev.hipAlignmentAngle}° (${ev.hipAlignmentAngle >= 165 ? "PASS" : "SAG"})`;
  $("m-lr").textContent = `${ev.lrElbowDelta}°`;

  const reps = uiState.evaluator.reps;
  if (reps.length) {
    const r = reps[reps.length - 1];
    $("m-tempo").textContent = `${(r.eccentric_ms / 1000).toFixed(1)}s / ${(r.pause_ms / 1000).toFixed(1)}s / ${(r.concentric_ms / 1000).toFixed(1)}s`;
    $("m-drift").textContent = `${computeFatigueDrift(reps.map((x) => x.rom_peak_angle))}%`;
  }

  if (ev.completedRep) {
    const chip = document.createElement("span");
    const cls = ev.completedRep.is_valid ? "valid" : uiState.evaluator.mode === ExerciseMode.VARIATION ? "warn" : "reject";
    chip.className = `rep-chip ${cls}`;
    chip.textContent = ev.completedRep.rep_index;
    $("hud-rep-ribbon").appendChild(chip);
  }
}

function openReplay(setId) {
  const s = store.getSet(setId);
  if (!s) return;
  uiState.replaySet = s;
  uiState.replayIdx = 0;
  uiState.replayPlaying = true;
  showTab("replay");

  $("rep-header").innerHTML = `<span>SET #${s.id} • ${s.exercise.toUpperCase()}</span><span class="mono">${s.valid_reps} VALID</span>`;
  $("r-transcript").innerHTML = (s.transcript || []).map((t) => `<div>[${t.timestamp_sec}s] ${t.text}</div>`).join("") || "<div>No audio cues logged.</div>";

  const tl = $("replay-timeline");
  tl.innerHTML = "";
  s.reps.forEach((r) => {
    const c = document.createElement("span");
    c.className = `rep-chip ${r.is_valid ? "valid" : "warn"}`;
    c.textContent = r.rep_index;
    c.addEventListener("click", () => {
      const idx = s.skeleton_keyframes.findIndex((k) => k.rep_index === r.rep_index);
      if (idx >= 0) uiState.replayIdx = idx;
      drawReplayFrame();
    });
    tl.appendChild(c);
  });

  drawSparkline(s.reps);
  if (uiState.replayTimer) clearInterval(uiState.replayTimer);
  uiState.replayTimer = setInterval(() => {
    if (!uiState.replayPlaying || !s.skeleton_keyframes.length) return;
    drawReplayFrame();
    uiState.replayIdx = (uiState.replayIdx + 1) % s.skeleton_keyframes.length;
  }, 60);
}

function drawReplayFrame() {
  const s = uiState.replaySet;
  const canvas = $("replay-canvas");
  const ctx = canvas.getContext("2d");
  canvas.width = canvas.clientWidth || 800;
  canvas.height = canvas.clientHeight || 420;
  const w = canvas.width;
  const h = canvas.height;

  ctx.fillStyle = "#111315";
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = "#24282D";
  ctx.lineWidth = 1;
  for (let x = 0; x < w; x += 48) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
  }
  for (let y = 0; y < h; y += 48) {
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
  }

  const kf = s?.skeleton_keyframes?.[uiState.replayIdx];
  if (!kf) return;
  const pts = kf.landmarks || {};
  ctx.strokeStyle = kf.flags?.length ? "#F59E0B" : "#22C55E";
  ctx.lineWidth = 3;
  for (const [a, b] of SKELETON_EDGES) {
    if (pts[a] && pts[b]) {
      ctx.beginPath();
      ctx.moveTo(pts[a][0] * w, pts[a][1] * h);
      ctx.lineTo(pts[b][0] * w, pts[b][1] * h);
      ctx.stroke();
    }
  }
  const rep = s.reps.find((r) => r.rep_index === kf.rep_index) || s.reps[0];
  if (rep) {
    $("r-rom").textContent = `${rep.rom_peak_angle}°`;
    $("r-hip").textContent = `${rep.hip_alignment_angle}°`;
    $("r-tempo").textContent = `${(rep.eccentric_ms / 1000).toFixed(1)}s / ${(rep.concentric_ms / 1000).toFixed(1)}s`;
    $("r-flags").textContent = rep.form_flags?.length ? rep.form_flags.join(", ") : "NONE";
  }
}

function drawSparkline(reps) {
  const c = $("sparkline-canvas");
  const ctx = c.getContext("2d");
  c.width = c.clientWidth || 800;
  const w = c.width;
  const h = c.height;
  ctx.clearRect(0, 0, w, h);
  if (reps.length < 2) return;
  ctx.strokeStyle = "#38BDF8";
  ctx.lineWidth = 2;
  ctx.beginPath();
  reps.forEach((r, i) => {
    const x = 12 + (i / (reps.length - 1)) * (w - 24);
    const ang = Math.max(140, Math.min(185, r.hip_alignment_angle ?? 180));
    const y = h - 8 - ((ang - 140) / 45) * (h - 16);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function downloadText(filename, content) {
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
}

// Bind UI events
document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
document.querySelectorAll(".ex-card").forEach((c) =>
  c.addEventListener("click", () => {
    uiState.exercise = c.dataset.ex;
    document.querySelectorAll(".ex-card").forEach((x) => x.classList.toggle("selected", x === c));
  })
);
$("mode-strict").addEventListener("click", () => {
  uiState.mode = ExerciseMode.STRICT;
  $("mode-strict").className = "seg-btn active-orange";
  $("mode-variation").className = "seg-btn";
});
$("mode-variation").addEventListener("click", () => {
  uiState.mode = ExerciseMode.VARIATION;
  $("mode-variation").className = "seg-btn active-orange";
  $("mode-strict").className = "seg-btn";
});
$("src-webcam").addEventListener("click", () => {
  uiState.source = "webcam";
  $("src-webcam").className = "seg-btn active-green";
  $("src-video").className = "seg-btn";
});
$("src-video").addEventListener("click", () => {
  uiState.source = "video";
  $("src-video").className = "seg-btn active-green";
  $("src-webcam").className = "seg-btn";
  $("video-file-input").click();
});
$("cam-front").addEventListener("click", () => {
  uiState.facingMode = "user";
  $("cam-front").className = "seg-btn active-green";
  $("cam-rear").className = "seg-btn";
});
$("cam-rear").addEventListener("click", () => {
  uiState.facingMode = "environment";
  $("cam-rear").className = "seg-btn active-green";
  $("cam-front").className = "seg-btn";
});
$("video-file-input").addEventListener("change", (e) => {
  const file = e.target.files?.[0];
  if (file) uiState.videoFileUrl = URL.createObjectURL(file);
});

$("btn-start-session").addEventListener("click", startSession);
$("btn-stop-save").addEventListener("click", stopAndSaveSession);
$("btn-force-start").addEventListener("click", () => {
  if (!uiState.evaluator) return;
  uiState.evaluator.forceStart();
  coach.speak("Begin");
});
$("btn-toggle-mode").addEventListener("click", () => {
  if (!uiState.evaluator) return;
  const m = uiState.evaluator.toggleMode();
  $("hud-mode-pill").textContent = `${m.toUpperCase()} MODE`;
});
$("btn-add-rep").addEventListener("click", () => uiState.evaluator?.adjustReps(1));
$("btn-pause").addEventListener("click", () => { uiState.paused = !uiState.paused; });

$("rep-play").addEventListener("click", () => { uiState.replayPlaying = !uiState.replayPlaying; });
$("rep-speed").addEventListener("click", (e) => {
  uiState.replaySpeed = uiState.replaySpeed === 1.0 ? 0.5 : 1.0;
  e.target.textContent = `${uiState.replaySpeed.toFixed(1)}x`;
});
$("btn-export-csv").addEventListener("click", () => {
  if (uiState.replaySet) downloadText(`set_${uiState.replaySet.id}.csv`, store.toCSV(uiState.replaySet.id));
});
$("btn-export-json").addEventListener("click", () => {
  if (uiState.replaySet) downloadText(`set_${uiState.replaySet.id}.json`, JSON.stringify(uiState.replaySet, null, 2));
});

window.addEventListener("keydown", (e) => {
  if (!uiState.running) return;
  if (e.key === "q" || e.key === "Q" || e.key === "Escape") stopAndSaveSession();
  if (e.key === "f" || e.key === "F") $("btn-force-start").click();
  if (e.key === "m" || e.key === "M") $("btn-toggle-mode").click();
  if (e.key === "r" || e.key === "R") $("btn-add-rep").click();
  if (e.code === "Space") { e.preventDefault(); $("btn-pause").click(); }
});

refreshHome();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {});
}
