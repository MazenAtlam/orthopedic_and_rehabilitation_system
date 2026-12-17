// Phase 6 clinical record, orders/RIS, results and SNOMED → ICD-10 coding.

export type Severity = 'mild' | 'moderate' | 'severe';
export type OrderStatus =
  'requested' | 'scheduled' | 'arrived' | 'in_progress' | 'completed' | 'reported' | 'cancelled';
export type OrderCategory = 'imaging' | 'lab' | 'rehab';
export type CodingStatus = 'pending_coding' | 'proposed' | 'confirmed';

export interface Allergy {
  allergy_id: number;
  patient_id: number;
  substance: string;
  reaction: string | null;
  severity: Severity;
  status: 'active' | 'inactive';
  patient_reported: boolean;
  recorded_at: string;
}

export interface Problem {
  problem_id: number;
  description: string;
  icd10_code: string | null;
  status: 'active' | 'resolved' | 'historical';
  onset_date: string | null;
  resolved_date: string | null;
  recorded_at: string;
}

export interface ClinicalNote {
  note_id: number;
  subjective: string | null;
  objective: string | null;
  assessment: string | null;
  plan: string | null;
  author_name: string;
  amends_note_id: number | null;
  created_at: string;
}

export interface EncounterEvent {
  event_type: 'admit' | 'transfer' | 'discharge' | 'visit';
  location: string | null;
  occurred_at: string;
}

export interface Encounter {
  encounter_id: number;
  encounter_class: 'outpatient' | 'inpatient' | 'emergency';
  status: 'in_progress' | 'finished';
  location: string | null;
  reason: string | null;
  started_at: string;
  ended_at: string | null;
  discharge_disposition: string | null;
  events?: EncounterEvent[];
}

export interface Observation {
  observation_id: number;
  loinc_code: string;
  display: string;
  value_numeric: number | null;
  value_text: string | null;
  unit: string | null;
  reference_low: number | null;
  reference_high: number | null;
  flag: string | null;
  status: 'preliminary' | 'final' | 'amended';
  source: string | null;
  original_value: string | null;
  original_unit: string | null;
  observed_at: string;
}

export type ConsentScope = 'data_sharing' | 'research' | 'portal_results';
export interface ConsentState {
  current: Record<ConsentScope, { granted: boolean; recorded_at: string } | null>;
}

export interface CatalogueItem {
  category: OrderCategory;
  code: string;
  display: string;
  modality?: string;
  body_part?: string;
  duration?: number;
  price: string;
  unit?: string;
}

export interface OrderHistory {
  from_status: OrderStatus | null;
  to_status: OrderStatus;
  changed_at: string;
  note: string | null;
}

export interface RadiologyReport {
  status: 'preliminary' | 'final' | 'amended';
  indication: string | null;
  technique: string | null;
  findings: string;
  impression: string;
  author_name: string | null;
  signed_by_name: string | null;
  signed_at: string | null;
}

export interface ClinicalOrder {
  order_id: number;
  patient_id: number;
  patient_name?: string;
  mrn?: string | null;
  category: OrderCategory;
  code: string;
  display: string;
  priority: 'routine' | 'urgent' | 'stat';
  status: OrderStatus;
  indication: string | null;
  accession_number: string | null;
  modality: string | null;
  body_part: string | null;
  device: string | null;
  duration_minutes: number | null;
  scheduled_at: string | null;
  scan_id: number | null;
  price: number | null;
  cancel_reason: string | null;
  ordered_at: string;
  ordered_by_name?: string | null;
  radiologist_name?: string | null;
  technologist_name?: string | null;
  history?: OrderHistory[];
  results?: Observation[];
  report?: RadiologyReport | null;
}

export interface PatientSummary {
  patient_id: number;
  mrn: string | null;
  full_name: string;
  birth_date: string;
  gender: string;
  allergies: Allergy[];
  active_problems: Problem[];
  current_encounter: Encounter | null;
  recent_observations: Observation[];
  open_orders: { order_id: number; display: string; status: OrderStatus }[];
  pending_coding: number;
  consents: ConsentState['current'];
}

export interface RisDashboard {
  total: number;
  by_status: Partial<Record<OrderStatus, number>>;
  by_modality: Record<string, number>;
  revenue_by_device: Record<string, number>;
  mean_turnaround_hours: number | null;
  reported_count: number;
}

export interface SnomedConcept {
  concept_id: string;
  term: string;
  semantic_tag: string | null;
}

export interface MapSuggestion {
  group: number;
  target: string | null;
  advice: string | null;
  rule: string | null;
  alternatives: string[];
  needs_information: boolean;
}

export interface Diagnosis {
  diagnosis_id: number;
  patient_id: number;
  patient_name: string | null;
  encounter_id: number | null;
  snomed_concept: string;
  term: string;
  context: string[] | string | null;
  coding_status: CodingStatus;
  map_advice: string | null;
  release: string | null;
  fictional: boolean;
  confirmed_at: string | null;
  recorded_at: string;
  suggestions: MapSuggestion[];
  codes: { map_group: number; icd10_code: string; description: string | null }[];
}

export interface TerminologyRelease {
  release_id: number;
  name: string;
  version: string;
  status: 'draft' | 'active' | 'retired';
  fictional: boolean;
  imported_at: string;
}

export interface DuplicatePair {
  score: number;
  reasons: string[];
  patients: { patient_id: number; mrn: string | null; full_name: string; birth_date: string }[];
}

export interface Reminder {
  kind: string;
  level: 'info' | 'warning' | 'alert';
  message: string;
}

export interface InsuranceCoverage {
  coverage_id: number;
  patient_id: number;
  payer_name: string;
  member_id: string;
  plan_name: string | null;
  coverage_percent: number;
  valid_from: string;
  valid_to: string | null;
  active: boolean;
}

export interface BundleImportResult {
  source: string;
  imported: Record<'AllergyIntolerance' | 'Condition' | 'Observation', number>;
  skipped: string[];
}

export interface AccessLogEntry {
  log_id: number;
  user_id: number | null;
  email: string | null;
  action: string;
  resource: string;
  ip_address: string | null;
  created_at: string;
}

export interface AccessLogPage {
  total: number;
  page: number;
  items: AccessLogEntry[];
}
