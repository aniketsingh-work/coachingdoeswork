/**
 * Browser Web Audio API chimes + Web Speech API offline TTS with 3.0s cooldown.
 */
const FLAG_MESSAGES = {
  HIP_SAG: "Keep your core tight, don't let your hips sag",
  HIP_PIKE: "Lower your hips into a straight plank",
  ASYMMETRY: "Push evenly with both arms",
  SHALLOW_DEPTH: "Go lower, bend elbows to ninety degrees",
  NO_LOCKOUT: "Lock out fully at the top",
  KIPPING_SWAY: "Control the swing, keep your legs still",
  INCOMPLETE_PULL: "Pull higher until your shoulders clear the bar",
};

export class WebAudioCoach {
  constructor(enabled = true, flagCooldownSec = 3.0) {
    this.enabled = enabled;
    this.flagCooldownSec = flagCooldownSec;
    this._ctx = null;
    this._lastFlagTs = new Map();
    this._sessionStart = performance.now() / 1000;
    this.transcriptLog = [];
  }

  start() {
    this._sessionStart = performance.now() / 1000;
    this.transcriptLog = [];
    this._lastFlagTs.clear();
    if (this.enabled && typeof window !== "undefined" && !this._ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) this._ctx = new AudioCtx();
    }
  }

  playChime(kind) {
    if (!this.enabled || !this._ctx) return;
    const tones = { valid: [880, 0.09], reject: [260, 0.18], lock: [660, 0.12], tick: [520, 0.07], warn: [440, 0.14] };
    const [freq, dur] = tones[kind] || [600, 0.08];
    try {
      const osc = this._ctx.createOscillator();
      const gain = this._ctx.createGain();
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.15, this._ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, this._ctx.currentTime + dur);
      osc.connect(gain);
      gain.connect(this._ctx.destination);
      osc.start();
      osc.stop(this._ctx.currentTime + dur);
    } catch {
      // Ignore audio autoplay block
    }
  }

  speak(text, elapsedSec = null) {
    const ts = elapsedSec !== null ? elapsedSec : performance.now() / 1000 - this._sessionStart;
    this.transcriptLog.push({ timestamp_sec: Math.round(ts * 10) / 10, text });
    if (this.enabled && typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        const utter = new SpeechSynthesisUtterance(text);
        utter.rate = 1.1;
        window.speechSynthesis.speak(utter);
      } catch {
        // Ignore TTS failure
      }
    }
  }

  warnFlag(flag, nowSec = null) {
    const ts = nowSec !== null ? nowSec : performance.now() / 1000;
    const last = this._lastFlagTs.get(flag) ?? -1e9;
    if (ts - last < this.flagCooldownSec) return false;
    this._lastFlagTs.set(flag, ts);
    this.playChime("warn");
    const msg = FLAG_MESSAGES[flag] || flag.replaceAll("_", " ").toLowerCase();
    this.speak(msg, ts - this._sessionStart);
    return true;
  }
}
