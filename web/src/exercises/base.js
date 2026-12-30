export const ExerciseMode = {
  STRICT: "strict",
  VARIATION: "variation",
};

export const SetPhase = {
  FRAMING: "FRAMING",
  HOLD_CONFIRM: "HOLD_CONFIRM",
  COUNTDOWN: "COUNTDOWN",
  ACTIVE: "ACTIVE",
  PAUSED: "PAUSED",
};

export const RepStage = {
  TOP_READY: "TOP_READY",
  DESCENDING: "DESCENDING",
  BOTTOM_HOLD: "BOTTOM_HOLD",
  ASCENDING: "ASCENDING",
};

export class BaseExerciseEvaluator {
  constructor(mode = ExerciseMode.STRICT, holdConfirmSec = 0.4, countdownSec = 1.5) {
    this.mode = mode;
    this.holdConfirmSec = holdConfirmSec;
    this.countdownSec = countdownSec;

    this.phase = SetPhase.FRAMING;
    this.repStage = RepStage.TOP_READY;
    this.validReps = 0;
    this.rejectedReps = 0;
    this.reps = [];

    this._holdStartTs = null;
    this._countdownStartTs = null;
    this._missingFrames = 0;
  }

  forceStart() {
    this.phase = SetPhase.ACTIVE;
    this.repStage = RepStage.TOP_READY;
    this._holdStartTs = null;
    this._countdownStartTs = null;
    this._missingFrames = 0;
  }

  toggleMode() {
    this.mode = this.mode === ExerciseMode.STRICT ? ExerciseMode.VARIATION : ExerciseMode.STRICT;
    return this.mode;
  }

  adjustReps(delta) {
    this.validReps = Math.max(0, this.validReps + delta);
  }

  _updateHandsFreeStart(isFramed, inStartPosture, t) {
    if (this.phase === SetPhase.ACTIVE || this.phase === SetPhase.PAUSED) return 0.0;

    if (!isFramed) {
      this._missingFrames += 1;
      if (this._missingFrames > 10) {
        this.phase = SetPhase.FRAMING;
        this._holdStartTs = null;
        this._countdownStartTs = null;
      }
      return 0.0;
    }
    this._missingFrames = 0;

    if (this.phase === SetPhase.FRAMING) {
      if (inStartPosture) {
        this.phase = SetPhase.HOLD_CONFIRM;
        this._holdStartTs = t;
      }
      return 0.0;
    }

    if (this.phase === SetPhase.HOLD_CONFIRM) {
      if (!inStartPosture) {
        this.phase = SetPhase.FRAMING;
        this._holdStartTs = null;
        return 0.0;
      }
      if (this._holdStartTs !== null && t - this._holdStartTs >= this.holdConfirmSec) {
        this.phase = SetPhase.COUNTDOWN;
        this._countdownStartTs = t;
        return this.countdownSec;
      }
      return 0.0;
    }

    if (this.phase === SetPhase.COUNTDOWN) {
      const elapsed = t - this._countdownStartTs;
      const remaining = Math.max(0.0, this.countdownSec - elapsed);
      if (remaining <= 0.0) {
        this.phase = SetPhase.ACTIVE;
        this.repStage = RepStage.TOP_READY;
        return 0.0;
      }
      return remaining;
    }
    return 0.0;
  }
}
