import { LM, computeAngle, detectCameraView, pickVisibleSide } from "../core/geometry.js";
import { BaseExerciseEvaluator, ExerciseMode, RepStage, SetPhase } from "./base.js";

export class PushUpEvaluator extends BaseExerciseEvaluator {
  static MIN_VIS = 0.35;
  static LOCKOUT_ANGLE = 150.0;
  static DESCEND_START_ANGLE = 138.0;
  static STRICT_BOTTOM_ANGLE = 95.0;
  static VARIATION_BOTTOM_ANGLE = 110.0;
  static HIP_MIN_ANGLE = 155.0;

  constructor(mode = ExerciseMode.STRICT, holdConfirmSec = 0.4, countdownSec = 1.5) {
    super(mode, holdConfirmSec, countdownSec);
    this._eccStartTs = null;
    this._bottomStartTs = null;
    this._conStartTs = null;
    this._eccMs = 0;
    this._pauseMs = 0;
    this._minElbow = 180.0;
    this._minHip = 180.0;
    this._repFlags = new Set();
  }

  _sideIndices(side) {
    return side === "left"
      ? [LM.LEFT_SHOULDER, LM.LEFT_ELBOW, LM.LEFT_WRIST, LM.LEFT_HIP, LM.LEFT_ANKLE]
      : [LM.RIGHT_SHOULDER, LM.RIGHT_ELBOW, LM.RIGHT_WRIST, LM.RIGHT_HIP, LM.RIGHT_ANKLE];
  }

  evaluate(landmarks, t, aspectRatio = 1.0) {
    if (!landmarks) {
      const cd = this._updateHandsFreeStart(false, false, t);
      return {
        phase: this.phase,
        repStage: this.repStage,
        validReps: this.validReps,
        rejectedReps: this.rejectedReps,
        cameraView: "side",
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
    const [sI, eI, wI, hI, aI] = this._sideIndices(side);
    // Only require shoulder, elbow, and wrist to count push-up reps; hip/ankle optional for alignment check
    const armFramed = [sI, eI, wI].every(
      (i) => landmarks[i] && (landmarks[i].visibility ?? 1.0) >= PushUpEvaluator.MIN_VIS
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
        framingHint: "Keep shoulder, elbow, and wrist visible",
        completedRep: null,
      };
    }

    const elbowAngle = computeAngle(landmarks[sI], landmarks[eI], landmarks[wI], aspectRatio);
    const hasHipAndAnkle =
      landmarks[hI] &&
      landmarks[aI] &&
      (landmarks[hI].visibility ?? 1.0) >= PushUpEvaluator.MIN_VIS &&
      (landmarks[aI].visibility ?? 1.0) >= PushUpEvaluator.MIN_VIS;
    const hipAngle = hasHipAndAnkle
      ? computeAngle(landmarks[sI], landmarks[hI], landmarks[aI], aspectRatio)
      : 180.0;

    let lrDelta = 0.0;
    if (view === "front_45") {
      const opp = this._sideIndices(side === "left" ? "right" : "left");
      if (opp.slice(0, 3).every((i) => landmarks[i] && (landmarks[i].visibility ?? 1.0) >= PushUpEvaluator.MIN_VIS)) {
        lrDelta = Math.abs(
          elbowAngle - computeAngle(landmarks[opp[0]], landmarks[opp[1]], landmarks[opp[2]], aspectRatio)
        );
      }
    }

    const inStart = elbowAngle >= PushUpEvaluator.LOCKOUT_ANGLE;
    const cd = this._updateHandsFreeStart(true, inStart, t);

    const activeFlags = [];
    if (hasHipAndAnkle && hipAngle < PushUpEvaluator.HIP_MIN_ANGLE) activeFlags.push("HIP_SAG");
    if (view === "front_45" && lrDelta > 15.0) activeFlags.push("ASYMMETRY");

    let completedRep = null;
    if (this.phase === SetPhase.ACTIVE) {
      completedRep = this._step(elbowAngle, hipAngle, lrDelta, activeFlags, t);
    }

    let hint = "";
    if (this.phase === SetPhase.FRAMING) {
      hint = `Elbow ${Math.round(elbowAngle)}° — straighten to ≥${PushUpEvaluator.LOCKOUT_ANGLE}° or tap START NOW`;
    } else if (this.phase === SetPhase.HOLD_CONFIRM) {
      hint = `Hold plank... (${Math.round(elbowAngle)}°)`;
    } else if (!hasHipAndAnkle) {
      hint = "Counting active (step back to also check hip alignment)";
    }

    return {
      phase: this.phase,
      repStage: this.repStage,
      validReps: this.validReps,
      rejectedReps: this.rejectedReps,
      cameraView: view,
      countdownRemaining: cd,
      primaryAngle: Math.round(elbowAngle * 10) / 10,
      hipAlignmentAngle: Math.round(hipAngle * 10) / 10,
      lrElbowDelta: Math.round(lrDelta * 10) / 10,
      activeFlags,
      framingHint: hint,
      completedRep,
    };
  }

  _step(elbowAngle, hipAngle, lrDelta, activeFlags, t) {
    const bottomThresh =
      this.mode === ExerciseMode.STRICT ? PushUpEvaluator.STRICT_BOTTOM_ANGLE : PushUpEvaluator.VARIATION_BOTTOM_ANGLE;

    if (this.repStage === RepStage.TOP_READY) {
      if (elbowAngle < PushUpEvaluator.DESCEND_START_ANGLE) {
        this.repStage = RepStage.DESCENDING;
        this._eccStartTs = t;
        this._minElbow = elbowAngle;
        this._minHip = hipAngle;
        this._repFlags = new Set(activeFlags);
      }
      return null;
    }

    this._minElbow = Math.min(this._minElbow, elbowAngle);
    this._minHip = Math.min(this._minHip, hipAngle);
    for (const f of activeFlags) this._repFlags.add(f);

    if (this.repStage === RepStage.DESCENDING) {
      if (elbowAngle <= bottomThresh) {
        this.repStage = RepStage.BOTTOM_HOLD;
        this._bottomStartTs = t;
        this._eccMs = Math.round((t - (this._eccStartTs ?? t)) * 1000);
      } else if (elbowAngle >= PushUpEvaluator.LOCKOUT_ANGLE) {
        this._repFlags.add("SHALLOW_DEPTH");
        return this._finalize(t, lrDelta);
      }
      return null;
    }

    if (this.repStage === RepStage.BOTTOM_HOLD) {
      if (elbowAngle > bottomThresh + 8.0) {
        this.repStage = RepStage.ASCENDING;
        this._conStartTs = t;
        this._pauseMs = Math.round((t - (this._bottomStartTs ?? t)) * 1000);
      }
      return null;
    }

    if (this.repStage === RepStage.ASCENDING && elbowAngle >= PushUpEvaluator.LOCKOUT_ANGLE) {
      return this._finalize(t, lrDelta);
    }
    return null;
  }

  _finalize(t, lrDelta) {
    const conMs = this._conStartTs ? Math.round((t - this._conStartTs) * 1000) : 0;
    const flags = Array.from(this._repFlags).sort();
    const isValid = this.mode === ExerciseMode.STRICT ? flags.length === 0 : !flags.includes("SHALLOW_DEPTH");

    if (isValid) this.validReps += 1;
    else this.rejectedReps += 1;

    const event = {
      rep_index: this.reps.length + 1,
      is_valid: isValid,
      rom_peak_angle: Math.round(this._minElbow * 10) / 10,
      eccentric_ms: Math.max(0, this._eccMs),
      pause_ms: Math.max(0, this._pauseMs),
      concentric_ms: Math.max(0, conMs),
      form_flags: flags,
      hip_alignment_angle: Math.round(this._minHip * 10) / 10,
      lr_elbow_delta: Math.round(lrDelta * 10) / 10,
      timestamp: t,
    };
    this.reps.push(event);
    this.repStage = RepStage.TOP_READY;
    this._eccStartTs = null;
    this._bottomStartTs = null;
    this._conStartTs = null;
    this._eccMs = 0;
    this._pauseMs = 0;
    this._repFlags.clear();
    return event;
  }
}
