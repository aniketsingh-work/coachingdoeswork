import { LM, computeAngle, detectCameraView, pickVisibleSide, torsoLength } from "../core/geometry.js";
import { BaseExerciseEvaluator, ExerciseMode, RepStage, SetPhase } from "./base.js";

export class PullUpEvaluator extends BaseExerciseEvaluator {
  static MIN_VIS = 0.35;
  static DEAD_HANG_ANGLE = 150.0;
  static PULL_START_ANGLE = 138.0;
  static TOP_ELBOW_STRICT = 95.0;
  static TOP_ELBOW_VARIATION = 110.0;
  static KIPPING_SWAY_VEL = 0.85;

  constructor(mode = ExerciseMode.STRICT, holdConfirmSec = 0.4, countdownSec = 1.5) {
    super(mode, holdConfirmSec, countdownSec);
    this._conStartTs = null;
    this._peakStartTs = null;
    this._eccStartTs = null;
    this._conMs = 0;
    this._pauseMs = 0;
    this._minElbow = 180.0;
    this._prevHipX = null;
    this._prevT = null;
    this._repFlags = new Set();
  }

  _sideIndices(side) {
    return side === "left"
      ? [LM.LEFT_SHOULDER, LM.LEFT_ELBOW, LM.LEFT_WRIST, LM.LEFT_HIP]
      : [LM.RIGHT_SHOULDER, LM.RIGHT_ELBOW, LM.RIGHT_WRIST, LM.RIGHT_HIP];
  }

  evaluate(landmarks, t, aspectRatio = 1.0) {
    if (!landmarks) {
      const cd = this._updateHandsFreeStart(false, false, t);
      return {
        phase: this.phase,
        repStage: this.repStage,
        validReps: this.validReps,
        rejectedReps: this.rejectedReps,
        cameraView: "front_45",
        countdownRemaining: cd,
        primaryAngle: 180.0,
        hipAlignmentAngle: 180.0,
        lrElbowDelta: 0.0,
        activeFlags: [],
        framingHint: "Step into camera view",
        completedRep: null,
      };
    }

    const view = detectCameraView(landmarks);
    const side = pickVisibleSide(landmarks);
    const [sI, eI, wI, hI] = this._sideIndices(side);

    const armFramed = [sI, eI, wI].every(
      (i) => landmarks[i] && (landmarks[i].visibility ?? 1.0) >= PullUpEvaluator.MIN_VIS
    );
    if (!armFramed) {
      const cd = this._updateHandsFreeStart(false, false, t);
      return {
        phase: this.phase,
        repStage: this.repStage,
        validReps: this.validReps,
        rejectedReps: this.rejectedReps,
        cameraView: view,
        countdownRemaining: cd,
        primaryAngle: 180.0,
        hipAlignmentAngle: 180.0,
        lrElbowDelta: 0.0,
        activeFlags: [],
        framingHint: "Tilt camera up to see shoulders, elbows, and wrists",
        completedRep: null,
      };
    }

    const shoulder = landmarks[sI];
    const elbow = landmarks[eI];
    const wrist = landmarks[wI];
    const hip = landmarks[hI];

    const elbowAngle = computeAngle(shoulder, elbow, wrist, aspectRatio);
    const hasHip = hip && (hip.visibility ?? 1.0) >= PullUpEvaluator.MIN_VIS;
    const tLen = hasHip ? torsoLength(shoulder, hip) : 0.25;
    const barCleared = shoulder.y - wrist.y <= 0.25 * tLen || elbowAngle <= 85.0;

    let swayVel = 0.0;
    if (hasHip && this._prevHipX !== null && this._prevT !== null) {
      const dt = Math.max(t - this._prevT, 1e-4);
      swayVel = Math.abs(hip.x - this._prevHipX) / (tLen * dt);
    }
    if (hasHip) {
      this._prevHipX = hip.x;
      this._prevT = t;
    }

    const inStart = elbowAngle >= PullUpEvaluator.DEAD_HANG_ANGLE;
    const cd = this._updateHandsFreeStart(true, inStart, t);

    const activeFlags = [];
    if (hasHip && swayVel > PullUpEvaluator.KIPPING_SWAY_VEL) activeFlags.push("KIPPING_SWAY");

    let completedRep = null;
    if (this.phase === SetPhase.ACTIVE) {
      completedRep = this._step(elbowAngle, barCleared, activeFlags, t);
    }

    let hint = "";
    if (this.phase === SetPhase.FRAMING) {
      hint = `Elbow ${Math.round(elbowAngle)}° — hang straight (≥${PullUpEvaluator.DEAD_HANG_ANGLE}°) or tap START NOW`;
    } else if (this.phase === SetPhase.HOLD_CONFIRM) {
      hint = `Hold dead-hang... (${Math.round(elbowAngle)}°)`;
    }

    return {
      phase: this.phase,
      repStage: this.repStage,
      validReps: this.validReps,
      rejectedReps: this.rejectedReps,
      cameraView: view,
      countdownRemaining: cd,
      primaryAngle: Math.round(elbowAngle * 10) / 10,
      hipAlignmentAngle: 180.0,
      lrElbowDelta: 0.0,
      activeFlags,
      framingHint: hint,
      completedRep,
    };
  }

  _step(elbowAngle, barCleared, activeFlags, t) {
    const topElbow =
      this.mode === ExerciseMode.STRICT ? PullUpEvaluator.TOP_ELBOW_STRICT : PullUpEvaluator.TOP_ELBOW_VARIATION;

    if (this.repStage === RepStage.TOP_READY) {
      if (elbowAngle < PullUpEvaluator.PULL_START_ANGLE) {
        this.repStage = RepStage.ASCENDING;
        this._conStartTs = t;
        this._minElbow = elbowAngle;
        this._repFlags = new Set(activeFlags);
      }
      return null;
    }

    this._minElbow = Math.min(this._minElbow, elbowAngle);
    for (const f of activeFlags) this._repFlags.add(f);

    if (this.repStage === RepStage.ASCENDING) {
      if (elbowAngle <= topElbow && barCleared) {
        this.repStage = RepStage.BOTTOM_HOLD;
        this._peakStartTs = t;
        this._conMs = Math.round((t - (this._conStartTs ?? t)) * 1000);
      } else if (elbowAngle >= PullUpEvaluator.DEAD_HANG_ANGLE) {
        this._repFlags.add("INCOMPLETE_PULL");
        return this._finalize(t);
      }
      return null;
    }

    if (this.repStage === RepStage.BOTTOM_HOLD) {
      if (elbowAngle > topElbow + 10.0) {
        this.repStage = RepStage.DESCENDING;
        this._eccStartTs = t;
        this._pauseMs = Math.round((t - (this._peakStartTs ?? t)) * 1000);
      }
      return null;
    }

    if (this.repStage === RepStage.DESCENDING && elbowAngle >= PullUpEvaluator.DEAD_HANG_ANGLE) {
      return this._finalize(t);
    }
    return null;
  }

  _finalize(t) {
    const eccMs = this._eccStartTs ? Math.round((t - this._eccStartTs) * 1000) : 0;
    const flags = Array.from(this._repFlags).sort();
    const isValid = this.mode === ExerciseMode.STRICT ? flags.length === 0 : !flags.includes("INCOMPLETE_PULL");

    if (isValid) this.validReps += 1;
    else this.rejectedReps += 1;

    const event = {
      rep_index: this.reps.length + 1,
      is_valid: isValid,
      rom_peak_angle: Math.round(this._minElbow * 10) / 10,
      eccentric_ms: Math.max(0, eccMs),
      pause_ms: Math.max(0, this._pauseMs),
      concentric_ms: Math.max(0, this._conMs),
      form_flags: flags,
      hip_alignment_angle: 180.0,
      lr_elbow_delta: 0.0,
      timestamp: t,
    };
    this.reps.push(event);
    this.repStage = RepStage.TOP_READY;
    this._conStartTs = null;
    this._peakStartTs = null;
    this._eccStartTs = null;
    this._conMs = 0;
    this._pauseMs = 0;
    this._repFlags.clear();
    return event;
  }
}
