/**
 * One Euro Filter for low-latency landmark smoothing in the browser.
 */
export class OneEuroFilter {
  constructor(minCutoff = 1.5, beta = 0.5, dCutoff = 1.0) {
    this.minCutoff = minCutoff;
    this.beta = beta;
    this.dCutoff = dCutoff;
    this._xPrev = null;
    this._dxPrev = 0.0;
    this._tPrev = null;
  }

  static _alpha(dt, cutoff) {
    const tau = 1.0 / (2.0 * Math.PI * cutoff);
    return 1.0 / (1.0 + tau / dt);
  }

  static _expSmooth(x, xPrev, alpha) {
    return alpha * x + (1.0 - alpha) * xPrev;
  }

  reset() {
    this._xPrev = null;
    this._dxPrev = 0.0;
    this._tPrev = null;
  }

  filter(x, t) {
    if (this._tPrev === null || this._xPrev === null) {
      this._xPrev = x;
      this._tPrev = t;
      return x;
    }
    const dt = Math.max(t - this._tPrev, 1e-4);
    const dx = (x - this._xPrev) / dt;
    const edx = OneEuroFilter._expSmooth(dx, this._dxPrev, OneEuroFilter._alpha(dt, this.dCutoff));
    const cutoff = this.minCutoff + this.beta * Math.abs(edx);
    const xHat = OneEuroFilter._expSmooth(x, this._xPrev, OneEuroFilter._alpha(dt, cutoff));
    this._xPrev = xHat;
    this._dxPrev = edx;
    this._tPrev = t;
    return xHat;
  }
}

export class LandmarkSmoother {
  constructor(minCutoff = 1.2, beta = 0.08, dCutoff = 1.0) {
    this.minCutoff = minCutoff;
    this.beta = beta;
    this.dCutoff = dCutoff;
    this._filters = new Map();
  }

  reset() {
    this._filters.clear();
  }

  smooth(idx, x, y, t) {
    let pair = this._filters.get(idx);
    if (!pair) {
      pair = {
        x: new OneEuroFilter(this.minCutoff, this.beta, this.dCutoff),
        y: new OneEuroFilter(this.minCutoff, this.beta, this.dCutoff),
      };
      this._filters.set(idx, pair);
    }
    return [pair.x.filter(x, t), pair.y.filter(y, t)];
  }
}
