import {
  RepCounter,
  feedback,
  jointAngle,
  movementAngle,
  repPoints,
} from '../features/rehab/poseMath';

it('measures joint angles', () => {
  expect(jointAngle({ x: 0, y: 1 }, { x: 0, y: 0 }, { x: 1, y: 0 })).toBeCloseTo(90);
  expect(jointAngle({ x: -1, y: 0 }, { x: 0, y: 0 }, { x: 1, y: 0 })).toBeCloseTo(180);
});

it('turns the hip-knee-ankle angle into knee bend from the visible side', () => {
  const landmarks = Array.from({ length: 33 }, () => ({ x: 0, y: 0, visibility: 0 }));
  landmarks[23] = { x: 0, y: 0, visibility: 0.9 };
  landmarks[25] = { x: 0, y: 1, visibility: 0.9 };
  landmarks[27] = { x: 1, y: 1, visibility: 0.9 }; // shin at 90 degrees: 90 of bend
  expect(movementAngle(landmarks, 'knee')).toBeCloseTo(90);
  landmarks[27].visibility = 0.1;
  expect(movementAngle(landmarks, 'knee')).toBeNull();
});

it('counts reps with hysteresis and scores form', () => {
  const counter = new RepCounter(60);
  const trace = [0, 20, 40, 58, 30, 10, 0, 30, 45, 20, 5];
  const reps = trace.map((a) => counter.update(a)).filter(Boolean);
  expect(reps).toHaveLength(2);
  expect(counter.fullReps).toBe(1);
  expect(counter.bestAngle).toBe(58);
  expect(counter.formScore).toBe(86);
  expect(repPoints({ peak: 58, reachedTarget: true }, 2)).toBe(140);
  expect(feedback(null, 60)).toMatch(/in view/);
  expect(feedback(70, 60)).toMatch(/Target reached/);
});
