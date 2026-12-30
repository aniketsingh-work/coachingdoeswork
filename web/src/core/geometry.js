/**
 * 2D/3D pose geometry helpers, camera-view detection, and subject locking.
 */
export const LM = {
  NOSE: 0,
  LEFT_SHOULDER: 11,
  RIGHT_SHOULDER: 12,
  LEFT_ELBOW: 13,
  RIGHT_ELBOW: 14,
  LEFT_WRIST: 15,
  RIGHT_WRIST: 16,
  LEFT_HIP: 23,
  RIGHT_HIP: 24,
  LEFT_KNEE: 25,
  RIGHT_KNEE: 26,
  LEFT_ANKLE: 27,
  RIGHT_ANKLE: 28,
};

export const SKELETON_EDGES = [
  [LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER],
  [LM.LEFT_SHOULDER, LM.LEFT_ELBOW],
  [LM.LEFT_ELBOW, LM.LEFT_WRIST],
  [LM.RIGHT_SHOULDER, LM.RIGHT_ELBOW],
  [LM.RIGHT_ELBOW, LM.RIGHT_WRIST],
  [LM.LEFT_SHOULDER, LM.LEFT_HIP],
  [LM.RIGHT_SHOULDER, LM.RIGHT_HIP],
  [LM.LEFT_HIP, LM.RIGHT_HIP],
  [LM.LEFT_HIP, LM.LEFT_KNEE],
  [LM.LEFT_KNEE, LM.LEFT_ANKLE],
  [LM.RIGHT_HIP, LM.RIGHT_KNEE],
  [LM.RIGHT_KNEE, LM.RIGHT_ANKLE],
];

export function computeAngle(a, b, c, aspectRatio = 1.0) {
  // Prefer MediaPipe 3D world coordinates (meters) when available to avoid 2D perspective/aspect skew
  if (a.wx !== undefined && b.wx !== undefined && c.wx !== undefined) {
    const bax = a.wx - b.wx;
    const bay = a.wy - b.wy;
    const baz = a.wz - b.wz;
    const bcx = c.wx - b.wx;
    const bcy = c.wy - b.wy;
    const bcz = c.wz - b.wz;
    const magBa = Math.hypot(bax, bay, baz);
    const magBc = Math.hypot(bcx, bcy, bcz);
    if (magBa >= 1e-6 && magBc >= 1e-6) {
      const dot = bax * bcx + bay * bcy + baz * bcz;
      const cosVal = Math.max(-1.0, Math.min(1.0, dot / (magBa * magBc)));
      return (Math.acos(cosVal) * 180.0) / Math.PI;
    }
  }
  const bax = (a.x - b.x) * aspectRatio;
  const bay = a.y - b.y;
  const bcx = (c.x - b.x) * aspectRatio;
  const bcy = c.y - b.y;
  const magBa = Math.hypot(bax, bay);
  const magBc = Math.hypot(bcx, bcy);
  if (magBa < 1e-6 || magBc < 1e-6) return 0.0;
  const cosVal = Math.max(-1.0, Math.min(1.0, (bax * bcx + bay * bcy) / (magBa * magBc)));
  return (Math.acos(cosVal) * 180.0) / Math.PI;
}

export function torsoLength(shoulder, hip) {
  return Math.max(Math.hypot(shoulder.x - hip.x, shoulder.y - hip.y), 1e-4);
}

export function detectCameraView(landmarks) {
  const ls = landmarks[LM.LEFT_SHOULDER];
  const rs = landmarks[LM.RIGHT_SHOULDER];
  const lh = landmarks[LM.LEFT_HIP];
  const rh = landmarks[LM.RIGHT_HIP];
  if (!ls || !rs || !lh || !rh) return "side";

  const span = Math.abs(ls.x - rs.x);
  const midS = { x: (ls.x + rs.x) * 0.5, y: (ls.y + rs.y) * 0.5 };
  const midH = { x: (lh.x + rh.x) * 0.5, y: (lh.y + rh.y) * 0.5 };
  return span / torsoLength(midS, midH) >= 0.35 ? "front_45" : "side";
}

export function pickVisibleSide(landmarks) {
  const leftIds = [LM.LEFT_SHOULDER, LM.LEFT_ELBOW, LM.LEFT_WRIST, LM.LEFT_HIP];
  const rightIds = [LM.RIGHT_SHOULDER, LM.RIGHT_ELBOW, LM.RIGHT_WRIST, LM.RIGHT_HIP];
  const vis = (ids) => ids.reduce((acc, i) => acc + (landmarks[i]?.visibility ?? 0), 0);
  return vis(leftIds) >= vis(rightIds) ? "left" : "right";
}

export function selectPrimarySubject(detections) {
  if (!detections || detections.length === 0) return null;
  if (detections.length === 1) return detections[0];

  let bestScore = -1;
  let best = detections[0];
  for (const det of detections) {
    const pts = Object.values(det);
    if (!pts.length) continue;
    const xs = pts.map((p) => p.x);
    const ys = pts.map((p) => p.y);
    const area = Math.max(Math.max(...xs) - Math.min(...xs), 0.01) * Math.max(Math.max(...ys) - Math.min(...ys), 0.01);
    const cx = xs.reduce((a, b) => a + b, 0) / xs.length;
    const cy = ys.reduce((a, b) => a + b, 0) / ys.length;
    const score = area / (1.0 + Math.hypot(cx - 0.5, cy - 0.5));
    if (score > bestScore) {
      bestScore = score;
      best = det;
    }
  }
  return best;
}
