/** Pose maths for the home exercise coach (B1.1): joint angles and rep counting. */

export interface Point {
  x: number;
  y: number;
  visibility?: number;
}

/** Interior angle ABC in degrees (B is the joint). */
export function jointAngle(a: Point, b: Point, c: Point): number {
  const ab = Math.atan2(a.y - b.y, a.x - b.x);
  const cb = Math.atan2(c.y - b.y, c.x - b.x);
  let deg = Math.abs(((ab - cb) * 180) / Math.PI);
  if (deg > 180) deg = 360 - deg;
  return deg;
}

/** MediaPipe Pose landmark indices, left and right side. */
const SIDES = {
  knee: [
    [23, 25, 27],
    [24, 26, 28],
  ],
  shoulder: [
    [23, 11, 13],
    [24, 12, 14],
  ],
} as const;

/**
 * Movement angle for the exercise, from the better-seen side.
 * Knee: 0 = straight leg, larger = more bend. Shoulder: angle the arm is raised.
 */
export function movementAngle(landmarks: Point[], joint: 'knee' | 'shoulder'): number | null {
  let best: { angle: number; seen: number } | null = null;
  for (const [i, j, k] of SIDES[joint]) {
    const [a, b, c] = [landmarks[i], landmarks[j], landmarks[k]];
    if (!a || !b || !c) continue;
    const seen = Math.min(a.visibility ?? 1, b.visibility ?? 1, c.visibility ?? 1);
    if (seen < 0.5) continue;
    const interior = jointAngle(a, b, c);
    const angle = joint === 'knee' ? 180 - interior : interior;
    if (!best || seen > best.seen) best = { angle, seen };
  }
  return best ? best.angle : null;
}

export interface RepEvent {
  peak: number;
  reachedTarget: boolean;
}

/**
 * Counts repetitions with hysteresis: a rep starts above 40% of the target
 * and ends when the joint returns below 25%; its peak decides if it counts as full.
 */
export class RepCounter {
  private moving = false;
  private peak = 0;
  readonly reps: RepEvent[] = [];
  constructor(private readonly target: number) {}

  update(angle: number): RepEvent | null {
    if (!this.moving && angle >= this.target * 0.4) {
      this.moving = true;
      this.peak = angle;
    } else if (this.moving) {
      this.peak = Math.max(this.peak, angle);
      if (angle <= this.target * 0.25) {
        this.moving = false;
        const rep = { peak: this.peak, reachedTarget: this.peak >= this.target * 0.9 };
        this.reps.push(rep);
        return rep;
      }
    }
    return null;
  }

  get fullReps(): number {
    return this.reps.filter((r) => r.reachedTarget).length;
  }

  get bestAngle(): number {
    return this.reps.reduce((m, r) => Math.max(m, r.peak), 0);
  }

  /** 0-100: how close each rep came to the target range. */
  get formScore(): number {
    if (this.reps.length === 0) return 0;
    const mean =
      this.reps.reduce((s, r) => s + Math.min(1, r.peak / this.target), 0) / this.reps.length;
    return Math.round(mean * 100);
  }
}

/** Feedback line for the live view. */
export function feedback(angle: number | null, target: number): string {
  if (angle === null) return 'Step back so your whole leg/arm is in view.';
  if (angle < target * 0.4) return 'Ready: start the movement slowly.';
  if (angle < target * 0.9) return `Keep going: ${Math.round(target - angle)}° to the target.`;
  if (angle <= target * 1.2) return 'Target reached: hold, then return slowly.';
  return 'Too far: stay within the range your therapist set.';
}

/** Game points for a rep (B1.2): full reps score, fast combos score more. */
export function repPoints(rep: RepEvent, combo: number): number {
  if (!rep.reachedTarget) return 10;
  return 100 + Math.min(combo, 5) * 20;
}
