import React, { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Camera, Gamepad2, Square } from 'lucide-react';
import { coachApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import type { AttemptInput, CoachLimits, CoachState } from '../../types/operations';
import { Badge, Card, ErrorNote, buttonClass, ghostButtonClass, inputClass } from '../record/ui';
import { RepCounter, feedback, movementAngle, repPoints, type Point } from './poseMath';

// MediaPipe Pose is fetched by the browser from its public CDN only when the
// camera coach starts, so nothing is bundled or downloaded at build time.
const MP_VERSION = '0.10.14';
const MP_BUNDLE = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${MP_VERSION}/vision_bundle.mjs`;
const MP_WASM = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${MP_VERSION}/wasm`;
const MP_MODEL =
  'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task';

interface Landmarker {
  detectForVideo: (video: HTMLVideoElement, time: number) => { landmarks: Point[][] };
  close: () => void;
}

const importUrl = new Function('url', 'return import(url)') as (url: string) => Promise<{
  FilesetResolver: { forVisionTasks: (path: string) => Promise<unknown> };
  PoseLandmarker: {
    createFromOptions: (fileset: unknown, options: unknown) => Promise<Landmarker>;
  };
}>;

async function loadLandmarker(): Promise<Landmarker> {
  const vision = await importUrl(MP_BUNDLE);
  const fileset = await vision.FilesetResolver.forVisionTasks(MP_WASM);
  return vision.PoseLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: MP_MODEL },
    runningMode: 'VIDEO',
    numPoses: 1,
  });
}

const BONES: [number, number][] = [
  [11, 13],
  [12, 14],
  [11, 12],
  [11, 23],
  [12, 24],
  [23, 24],
  [23, 25],
  [25, 27],
  [24, 26],
  [26, 28],
];

type Mode = 'assessment' | 'game';

/** Live camera session: pose tracking, rep counting, feedback and the game. */
const LiveSession: React.FC<{
  state: CoachState;
  mode: Mode;
  onFinish: (result: Omit<AttemptInput, 'pain_after' | 'level'>) => void;
}> = ({ state, mode, onFinish }) => {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const counter = useRef(new RepCounter(state.next.target_angle));
  const [angle, setAngle] = useState<number | null>(null);
  const [reps, setReps] = useState(0);
  const [fullReps, setFullReps] = useState(0);
  const [score, setScore] = useState(0);
  const [status, setStatus] = useState('Loading the pose model...');
  const comboRef = useRef(0);
  const scoreRef = useRef(0);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let landmarker: Landmarker | null = null;
    let frame = 0;
    let stopped = false;
    (async () => {
      try {
        landmarker = await loadLandmarker();
        stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
        const video = videoRef.current!;
        video.srcObject = stream;
        await video.play();
        setStatus('');
        const loop = () => {
          if (stopped || !landmarker) return;
          const result = landmarker.detectForVideo(video, performance.now());
          const points = result.landmarks[0];
          const ctx = canvasRef.current?.getContext('2d');
          if (ctx) {
            ctx.clearRect(0, 0, 640, 480);
            if (points) {
              ctx.strokeStyle = '#22d3ee';
              ctx.lineWidth = 4;
              for (const [a, b] of BONES) {
                ctx.beginPath();
                ctx.moveTo(points[a].x * 640, points[a].y * 480);
                ctx.lineTo(points[b].x * 640, points[b].y * 480);
                ctx.stroke();
              }
            }
          }
          const value = points ? movementAngle(points, state.next.joint) : null;
          setAngle(value);
          if (value !== null) {
            const rep = counter.current.update(value);
            if (rep) {
              comboRef.current = rep.reachedTarget ? comboRef.current + 1 : 0;
              scoreRef.current += repPoints(rep, comboRef.current);
              setScore(scoreRef.current);
              setReps(counter.current.reps.length);
              setFullReps(counter.current.fullReps);
            }
          }
          frame = requestAnimationFrame(loop);
        };
        loop();
      } catch {
        setStatus('Camera or pose model unavailable. Use manual entry below instead.');
      }
    })();
    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((t) => t.stop());
      landmarker?.close();
    };
  }, [state.next.joint]);

  const target = state.next.target_angle;
  const progress = angle === null ? 0 : Math.min(angle / target, 1.2);
  return (
    <div className="space-y-2">
      <div className="relative w-full max-w-xl aspect-[4/3] bg-slate-900 rounded-lg overflow-hidden">
        <video ref={videoRef} className="absolute inset-0 h-full w-full -scale-x-100" muted />
        <canvas
          ref={canvasRef}
          width={640}
          height={480}
          className="absolute inset-0 h-full w-full -scale-x-100"
        />
        {mode === 'game' && (
          <div
            aria-hidden
            className="absolute right-3 w-8 h-8 text-3xl transition-all"
            style={{ bottom: `${Math.min(progress, 1) * 80 + 5}%` }}
          >
            {progress >= 0.9 ? '🌟' : '⭐'}
          </div>
        )}
        {status && (
          <p className="absolute inset-x-0 top-1/2 text-center text-sm text-white">{status}</p>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm" aria-live="polite">
        <Badge tone="blue">angle {angle === null ? '—' : `${Math.round(angle)}°`}</Badge>
        <Badge>target {target}°</Badge>
        <Badge tone="green">
          reps {reps}/{state.next.reps_target} (full {fullReps})
        </Badge>
        {mode === 'game' && <Badge tone="amber">score {score}</Badge>}
        <span className="text-slate-600">{feedback(angle, target)}</span>
      </div>
      <button
        type="button"
        className={buttonClass}
        onClick={() =>
          onFinish({
            mode,
            reps_done: counter.current.fullReps,
            best_angle: Math.round(counter.current.bestAngle * 10) / 10,
            form_score: counter.current.formScore,
            game_score: mode === 'game' ? scoreRef.current : undefined,
          })
        }
      >
        <Square className="inline h-4 w-4 mr-1" aria-hidden /> Finish set
      </button>
    </div>
  );
};

const LimitsEditor: React.FC<{ planId: number; limits: CoachLimits }> = ({ planId, limits }) => {
  const qc = useQueryClient();
  const [form, setForm] = useState(limits);
  const save = useMutation({
    mutationFn: async () => (await coachApi.setLimits(planId, form)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['coach', planId] }),
  });
  const num = (key: keyof CoachLimits, label: string, min: number, max: number) => (
    <label className="text-xs text-slate-600">
      {label}
      <input
        className={inputClass}
        type="number"
        min={min}
        max={max}
        value={form[key] as number}
        onChange={(e) => setForm({ ...form, [key]: Number(e.target.value) })}
      />
    </label>
  );
  return (
    <form
      className="grid gap-2 sm:grid-cols-6 items-end"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label className="text-xs text-slate-600 sm:col-span-2">
        Exercise
        <select
          className={inputClass}
          value={form.exercise}
          onChange={(e) =>
            setForm({ ...form, exercise: e.target.value as CoachLimits['exercise'] })
          }
        >
          <option value="knee_flexion">Seated knee bend</option>
          <option value="shoulder_flexion">Arm raise</option>
        </select>
      </label>
      {num('min_level', 'Min level', 1, 5)}
      {num('max_level', 'Max level', 1, 5)}
      {num('max_pain', 'Max pain', 0, 10)}
      {num('sessions_per_week', 'Days/week', 1, 7)}
      <button type="submit" className={ghostButtonClass}>
        Save limits
      </button>
      <ErrorNote error={save.error} />
    </form>
  );
};

/**
 * Home exercise coach for a rehab plan: camera assessment (B1.1), game (B1.2),
 * adaptive difficulty inside therapist limits (B1.3) and adherence (B1.6).
 */
export const ExerciseCoach: React.FC<{ planId: number }> = ({ planId }) => {
  const qc = useQueryClient();
  const isStaff = useAuthStore((s) => s.user?.role === 'staff');
  const [mode, setMode] = useState<Mode | null>(null);
  const [pending, setPending] = useState<Omit<AttemptInput, 'pain_after' | 'level'> | null>(null);
  const [pain, setPain] = useState(0);
  const [manualReps, setManualReps] = useState(0);
  const coach = useQuery({
    queryKey: ['coach', planId],
    queryFn: async () => (await coachApi.coach(planId)).data,
  });
  const save = useMutation({
    mutationFn: async (body: AttemptInput) => coachApi.recordAttempt(planId, body),
    onSuccess: () => {
      setPending(null);
      qc.invalidateQueries({ queryKey: ['coach', planId] });
    },
  });
  const state = coach.data;
  if (!state) return <ErrorNote error={coach.error} />;
  const a = state.adherence;

  return (
    <Card title={`Home exercise coach: ${state.next.label}`}>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone="blue">level {state.next.level}</Badge>
        <Badge>
          {state.next.reps_target} reps to {state.next.target_angle}°
        </Badge>
        <span className="text-xs text-slate-600">{state.next.reason}</span>
      </div>
      <div className="space-y-1">
        <p className="text-xs font-medium text-slate-700">
          Adherence {a.score}% ({a.practice_days}/{a.expected_days} days, streak {a.current_streak})
          <Badge tone={a.band === 'good' ? 'green' : a.band === 'fair' ? 'amber' : 'red'}>
            {a.band}
          </Badge>
        </p>
        <div className="flex gap-1" aria-label="Last 14 days">
          {a.last_14_days.map((d) => (
            <span
              key={d.date}
              title={`${d.date}: ${d.done ? 'practised' : 'missed'}`}
              className={`h-4 w-4 rounded ${d.done ? 'bg-emerald-500' : 'bg-slate-200'}`}
            />
          ))}
        </div>
      </div>

      {isStaff && <LimitsEditor planId={planId} limits={state.limits} />}

      {!mode && !pending && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className={buttonClass} onClick={() => setMode('assessment')}>
            <Camera className="inline h-4 w-4 mr-1" aria-hidden /> Start camera coach
          </button>
          <button type="button" className={ghostButtonClass} onClick={() => setMode('game')}>
            <Gamepad2 className="inline h-4 w-4 mr-1" aria-hidden /> Play star game
          </button>
        </div>
      )}
      {mode && (
        <LiveSession
          state={state}
          mode={mode}
          onFinish={(result) => {
            setMode(null);
            setPending(result);
          }}
        />
      )}
      {!mode && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate({
              ...(pending ?? { mode: 'manual', reps_done: manualReps }),
              level: state.next.level,
              pain_after: pain,
            });
          }}
        >
          {pending ? (
            <p className="text-sm text-slate-700">
              Set done: {pending.reps_done} full reps, best {pending.best_angle}°, form{' '}
              {pending.form_score}%{pending.game_score != null && `, score ${pending.game_score}`}.
            </p>
          ) : (
            <label className="text-xs text-slate-600">
              Reps done (manual entry)
              <input
                className={inputClass}
                type="number"
                min={0}
                value={manualReps}
                onChange={(e) => setManualReps(Number(e.target.value))}
              />
            </label>
          )}
          <label className="text-xs text-slate-600">
            Pain after (0–10)
            <input
              className={inputClass}
              type="number"
              min={0}
              max={10}
              value={pain}
              onChange={(e) => setPain(Number(e.target.value))}
            />
          </label>
          <button type="submit" className={buttonClass} disabled={save.isPending}>
            Save set
          </button>
          <ErrorNote error={save.error} />
        </form>
      )}

      {state.attempts.length > 0 && (
        <ul className="text-xs text-slate-600 space-y-0.5">
          {state.attempts.slice(0, 5).map((t) => (
            <li key={t.attempt_id}>
              {new Date(t.recorded_at).toLocaleString()} · {t.mode} · level {t.level} ·{' '}
              {t.reps_done}/{t.reps_target} reps
              {t.form_score != null && ` · form ${t.form_score}%`}
              {t.game_score != null && ` · score ${t.game_score}`}
              {t.pain_after != null && ` · pain ${t.pain_after}/10`}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
};
