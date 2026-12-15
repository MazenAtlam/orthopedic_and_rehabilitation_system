export interface WaitingItem {
  rank: number;
  order_id: number;
  patient_id: number;
  patient_name: string | null;
  mrn: string | null;
  category: string;
  display: string;
  priority: 'routine' | 'urgent' | 'stat';
  waited_days: number;
  target_days: number;
  overdue: boolean;
  pain: number | null;
  score: number;
  reasons: string[];
}

export interface SimulationInputs {
  rooms: number;
  slot_minutes: number;
  hours_per_day: number;
  days: number;
  daily_demand: number;
  backlog: number;
  no_show_rate: number;
}

export interface SimulationResult {
  capacity_per_day: number;
  effective_capacity_per_day: number;
  final_backlog: number;
  mean_wait_days: number | null;
  mean_utilisation: number;
  days_to_clear_backlog: number | null;
  stable: boolean;
  timeline: { day: number; queue: number; served: number; utilisation: number }[];
}

export interface ModelEvaluation {
  model_version: string;
  threshold: number;
  dataset: string;
  val: { sensitivity: number; specificity: number };
  test: {
    n_images: number;
    n_fractured: number;
    n_normal: number;
    box_precision: number;
    box_recall: number;
    map50_ultralytics: number;
    image_sensitivity: number;
    image_sensitivity_wilson95: [number, number];
    image_specificity: number;
    image_specificity_wilson95: [number, number];
    image_confusion: { tp: number; fp: number; tn: number; fn: number };
    per_region: Record<
      string,
      { n_pos: number; n_neg: number; sens: number | null; spec: number | null }
    >;
  };
}

export interface StorageReport {
  checked_at: string;
  database_studies: number;
  pacs_studies: number;
  consistent: boolean;
  missing_in_pacs: { scan_id: number; patient_id: number; study_uid: string }[];
  uid_mismatch: { scan_id: number; study_uid: string; pacs_study_uid: string }[];
  empty_in_pacs: { scan_id: number; study_uid: string }[];
  orphans_in_pacs: { orthanc_id: string; study_uid: string | null; instances: number }[];
}

export interface BoneSegmentation {
  threshold: number;
  threshold_rule: string;
  bone_voxels: number;
  bone_fraction: number;
  bone_volume_ml: number;
  noise_voxels_removed: number;
  slices_with_bone: number;
}

export interface CoachLimits {
  exercise: 'knee_flexion' | 'shoulder_flexion';
  min_level: number;
  max_level: number;
  max_pain: number;
  sessions_per_week: number;
}

export interface CoachAttempt {
  attempt_id: number;
  mode: 'assessment' | 'game' | 'manual';
  level: number;
  reps_target: number;
  reps_done: number;
  target_angle: number;
  best_angle: number | null;
  form_score: number | null;
  game_score: number | null;
  pain_after: number | null;
  recorded_at: string;
}

export interface CoachState {
  plan_id: number;
  limits: CoachLimits;
  next: {
    exercise: string;
    label: string;
    joint: 'knee' | 'shoulder';
    level: number;
    reps_target: number;
    target_angle: number;
    reason: string;
  };
  adherence: {
    score: number;
    band: 'good' | 'fair' | 'low';
    practice_days: number;
    expected_days: number;
    current_streak: number;
    last_14_days: { date: string; done: boolean }[];
  };
  attempts: CoachAttempt[];
}

export interface AttemptInput {
  mode: 'assessment' | 'game' | 'manual';
  level: number;
  reps_done: number;
  best_angle?: number;
  form_score?: number;
  game_score?: number;
  pain_after?: number;
}
