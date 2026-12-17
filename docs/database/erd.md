# Database: ERD and data dictionary

Generated from the SQLAlchemy models (`backend/app/models`), so it matches migrations `0001`–`0013`. PostgreSQL 16/17 with `btree_gist`. Every foreign key is `ON DELETE RESTRICT` (no hard deletes of clinical data); `audit_log` is append-only (trigger).

**41 tables** (plus `alembic_version`).

## Identity & access

```mermaid
erDiagram
    user {
        int user_id PK
        varchar email
        varchar password_hash
        enum role
        bool is_active
        timestamptz created_at
        timestamptz email_verified_at
    }
    patient {
        int patient_id PK
        int user_id FK
        varchar full_name
        date birth_date
        enum gender
        varchar phone
        text address
        varchar national_id
        varchar emergency_contact
        varchar mrn
    }
    staff {
        int staff_id PK
        int user_id FK
        varchar full_name
        enum staff_type
        varchar specialty
        varchar license_no
        varchar phone
    }
    account_token {
        int token_id PK
        int user_id FK
        enum purpose
        varchar token_hash
        varchar email
        timestamptz created_at
        timestamptz expires_at
        timestamptz used_at
    }
    audit_log {
        int log_id PK
        int user_id FK
        varchar action
        varchar resource
        varchar ip_address
        timestamptz created_at
    }
    user ||--o{ account_token : "user_id"
    user ||--o{ audit_log : "user_id"
    user ||--o{ patient : "user_id"
    user ||--o{ staff : "user_id"
```

### `user`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| user_id | int | no | PK, default None |
| email | varchar | no | unique |
| password_hash | varchar | no |  |
| role | enum | no |  |
| is_active | bool | no | default true |
| created_at | timestamptz | no | default now() |
| email_verified_at | timestamptz | yes | default now() |

Checks: `user_role_values`

### `patient`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| patient_id | int | no | PK, default None |
| user_id | int | no | FK → user.user_id, unique |
| full_name | varchar | no |  |
| birth_date | date | no |  |
| gender | enum | no |  |
| phone | varchar | yes |  |
| address | text | yes |  |
| national_id | varchar | yes |  |
| emergency_contact | varchar | yes |  |
| mrn | varchar | yes | unique |

Checks: `patient_gender_values`

### `staff`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| staff_id | int | no | PK, default None |
| user_id | int | no | FK → user.user_id, unique |
| full_name | varchar | no |  |
| staff_type | enum | no |  |
| specialty | varchar | yes |  |
| license_no | varchar | yes |  |
| phone | varchar | yes |  |

Checks: `staff_staff_type_values`

### `account_token`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| token_id | int | no | PK, default None |
| user_id | int | no | FK → user.user_id |
| purpose | enum | no |  |
| token_hash | varchar | no | unique |
| email | varchar | no |  |
| created_at | timestamptz | no | default now() |
| expires_at | timestamptz | no |  |
| used_at | timestamptz | yes |  |

Checks: `account_token_purpose_values`, `account_token_expiry_after_issue`

### `audit_log`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| log_id | int | no | PK, default None |
| user_id | int | no | FK → user.user_id |
| action | varchar | no |  |
| resource | varchar | no |  |
| ip_address | varchar | yes |  |
| created_at | timestamptz | no | default now() |

## Scheduling & rehab

```mermaid
erDiagram
    appointment {
        int appointment_id PK
        int patient_id FK
        int staff_id FK
        enum type
        timestamptz start_time
        timestamptz end_time
        enum status
        text notes
    }
    treatment_plan {
        int plan_id PK
        int patient_id FK
        int staff_id FK
        varchar title
        text goal
        date start_date
        date end_date
        enum status
    }
    rehab_session {
        int session_id PK
        int plan_id FK
        int appointment_id FK
        date session_date
        text exercises
        smallint pain_score
        numeric range_of_motion
        text notes
    }
    exercise_limit {
        int plan_id PK
        varchar exercise
        smallint min_level
        smallint max_level
        smallint max_pain
        smallint sessions_per_week
        int set_by FK
    }
    exercise_attempt {
        int attempt_id PK
        int plan_id FK
        varchar exercise
        varchar mode
        smallint level
        smallint reps_target
        smallint reps_done
        numeric target_angle
        numeric best_angle
        smallint form_score
        int game_score
        smallint pain_after
        int recorded_by FK
        timestamptz recorded_at
    }
    appointment ||--o{ rehab_session : "appointment_id"
    patient ||--o{ appointment : "patient_id"
    patient ||--o{ treatment_plan : "patient_id"
    staff ||--o{ appointment : "staff_id"
    staff ||--o{ exercise_limit : "set_by"
    staff ||--o{ treatment_plan : "staff_id"
    treatment_plan ||--o{ exercise_attempt : "plan_id"
    treatment_plan ||--o{ exercise_limit : "plan_id"
    treatment_plan ||--o{ rehab_session : "plan_id"
    user ||--o{ exercise_attempt : "recorded_by"
```

### `appointment`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| appointment_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| staff_id | int | no | FK → staff.staff_id |
| type | enum | no |  |
| start_time | timestamptz | no |  |
| end_time | timestamptz | no |  |
| status | enum | no | default booked |
| notes | text | yes |  |

Checks: `appointment_status_values`, `appointment_end_after_start`, `appointment_type_values`

### `treatment_plan`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| plan_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| staff_id | int | no | FK → staff.staff_id |
| title | varchar | no |  |
| goal | text | yes |  |
| start_date | date | no |  |
| end_date | date | yes |  |
| status | enum | no | default active |

Checks: `plan_dates_in_order`, `treatment_plan_status_values`

### `rehab_session`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| session_id | int | no | PK, default None |
| plan_id | int | no | FK → treatment_plan.plan_id |
| appointment_id | int | yes | FK → appointment.appointment_id, unique |
| session_date | date | no |  |
| exercises | text | yes |  |
| pain_score | smallint | yes |  |
| range_of_motion | numeric | yes |  |
| notes | text | yes |  |

Checks: `rehab_session_motion_nonnegative`, `rehab_session_pain_0_to_10`

### `exercise_limit`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| plan_id | int | no | PK, FK → treatment_plan.plan_id |
| exercise | varchar | no | default knee_flexion |
| min_level | smallint | no | default 1 |
| max_level | smallint | no | default 3 |
| max_pain | smallint | no | default 5 |
| sessions_per_week | smallint | no | default 5 |
| set_by | int | yes | FK → staff.staff_id |

Checks: `exercise_limit_pain`, `exercise_limit_levels`

### `exercise_attempt`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| attempt_id | int | no | PK, default None |
| plan_id | int | no | FK → treatment_plan.plan_id |
| exercise | varchar | no |  |
| mode | varchar | no |  |
| level | smallint | no |  |
| reps_target | smallint | no |  |
| reps_done | smallint | no |  |
| target_angle | numeric | no |  |
| best_angle | numeric | yes |  |
| form_score | smallint | yes |  |
| game_score | int | yes |  |
| pain_after | smallint | yes |  |
| recorded_by | int | no | FK → user.user_id |
| recorded_at | timestamptz | no | default now() |

Checks: `exercise_attempt_reps`, `exercise_attempt_level`, `exercise_attempt_mode`, `exercise_attempt_pain`

## Clinical record

```mermaid
erDiagram
    medical_record {
        int record_id PK
        int patient_id FK
        int staff_id FK
        date visit_date
        text chief_complaint
        varchar affected_area
        text diagnosis
        varchar icd10_code FK
        text notes
        int version
    }
    medical_record_version {
        int version_id PK
        int record_id FK
        int version
        json snapshot
        varchar change_kind
        int changed_by FK
        timestamptz changed_at
    }
    prescription {
        int prescription_id PK
        int record_id FK
        varchar medication
        varchar dose
        varchar frequency
        varchar duration
        text instructions
    }
    allergy {
        int allergy_id PK
        int patient_id FK
        varchar substance
        varchar reaction
        enum severity
        enum status
        bool patient_reported
        varchar source
        int recorded_by FK
        timestamptz recorded_at
    }
    problem {
        int problem_id PK
        int patient_id FK
        varchar description
        varchar icd10_code FK
        enum status
        date onset_date
        date resolved_date
        varchar source
        int recorded_by FK
        timestamptz recorded_at
    }
    consent {
        int consent_id PK
        int patient_id FK
        enum scope
        bool granted
        int recorded_by FK
        timestamptz recorded_at
    }
    encounter {
        int encounter_id PK
        int patient_id FK
        enum encounter_class
        enum status
        varchar reason
        varchar location
        int attending_id FK
        timestamptz started_at
        timestamptz ended_at
        varchar discharge_disposition
    }
    observation {
        int observation_id PK
        int patient_id FK
        int order_id FK
        varchar loinc_code
        varchar display
        numeric value_numeric
        text value_text
        varchar unit
        numeric reference_low
        numeric reference_high
        varchar flag
        enum status
        varchar source
        varchar original_value
        varchar original_unit
        timestamptz observed_at
        int recorded_by FK
    }
    clinical_order ||--o{ observation : "order_id"
    icd10_code ||--o{ medical_record : "icd10_code"
    icd10_code ||--o{ problem : "icd10_code"
    medical_record ||--o{ medical_record_version : "record_id"
    medical_record ||--o{ prescription : "record_id"
    patient ||--o{ allergy : "patient_id"
    patient ||--o{ consent : "patient_id"
    patient ||--o{ encounter : "patient_id"
    patient ||--o{ medical_record : "patient_id"
    patient ||--o{ observation : "patient_id"
    patient ||--o{ problem : "patient_id"
    staff ||--o{ encounter : "attending_id"
    staff ||--o{ medical_record : "staff_id"
    staff ||--o{ problem : "recorded_by"
    user ||--o{ allergy : "recorded_by"
    user ||--o{ consent : "recorded_by"
    user ||--o{ medical_record_version : "changed_by"
    user ||--o{ observation : "recorded_by"
```

### `medical_record`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| record_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| staff_id | int | no | FK → staff.staff_id |
| visit_date | date | no |  |
| chief_complaint | text | yes |  |
| affected_area | varchar | yes |  |
| diagnosis | text | yes |  |
| icd10_code | varchar | no | FK → icd10_code.code |
| notes | text | yes |  |
| version | int | no | default 1 |

### `medical_record_version`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| version_id | int | no | PK, default None |
| record_id | int | no | FK → medical_record.record_id |
| version | int | no |  |
| snapshot | json | no |  |
| change_kind | varchar | no |  |
| changed_by | int | no | FK → user.user_id |
| changed_at | timestamptz | no | default now() |

### `prescription`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| prescription_id | int | no | PK, default None |
| record_id | int | no | FK → medical_record.record_id |
| medication | varchar | no |  |
| dose | varchar | yes |  |
| frequency | varchar | yes |  |
| duration | varchar | yes |  |
| instructions | text | yes |  |

### `allergy`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| allergy_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| substance | varchar | no |  |
| reaction | varchar | yes |  |
| severity | enum | no |  |
| status | enum | no | default active |
| patient_reported | bool | no | default false |
| source | varchar | yes |  |
| recorded_by | int | no | FK → user.user_id |
| recorded_at | timestamptz | no | default now() |

Checks: `allergy_severity_values`, `allergy_status_values`

### `problem`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| problem_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| description | varchar | no |  |
| icd10_code | varchar | yes | FK → icd10_code.code |
| status | enum | no | default active |
| onset_date | date | yes |  |
| resolved_date | date | yes |  |
| source | varchar | yes |  |
| recorded_by | int | no | FK → staff.staff_id |
| recorded_at | timestamptz | no | default now() |

Checks: `problem_status_values`, `problem_resolved_after_onset`

### `consent`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| consent_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| scope | enum | no |  |
| granted | bool | no |  |
| recorded_by | int | no | FK → user.user_id |
| recorded_at | timestamptz | no | default now() |

Checks: `consent_scope_values`

### `encounter`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| encounter_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| encounter_class | enum | no |  |
| status | enum | no | default in_progress |
| reason | varchar | yes |  |
| location | varchar | yes |  |
| attending_id | int | yes | FK → staff.staff_id |
| started_at | timestamptz | no | default now() |
| ended_at | timestamptz | yes |  |
| discharge_disposition | varchar | yes |  |

Checks: `encounter_class_values`, `encounter_status_values`, `encounter_end_after_start`

### `observation`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| observation_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| order_id | int | yes | FK → clinical_order.order_id |
| loinc_code | varchar | no |  |
| display | varchar | no |  |
| value_numeric | numeric | yes |  |
| value_text | text | yes |  |
| unit | varchar | yes |  |
| reference_low | numeric | yes |  |
| reference_high | numeric | yes |  |
| flag | varchar | yes |  |
| status | enum | no | default final |
| source | varchar | no | default HCIS_EMR |
| original_value | varchar | yes |  |
| original_unit | varchar | yes |  |
| observed_at | timestamptz | no | default now() |
| recorded_by | int | yes | FK → user.user_id |

Checks: `observation_status_values`

## Orders, RIS & labs

```mermaid
erDiagram
    clinical_order {
        int order_id PK
        int patient_id FK
        int encounter_id FK
        enum category
        varchar code
        varchar code_system
        varchar display
        enum priority
        enum status
        text indication
        int ordered_by FK
        timestamptz ordered_at
        varchar accession_number
        varchar modality
        varchar body_part
        varchar device
        int duration_minutes
        timestamptz scheduled_at
        int technologist_id FK
        int radiologist_id FK
        int scan_id FK
        numeric price
        varchar cancel_reason
    }
    order_status_event {
        int event_id PK
        int order_id FK
        varchar from_status
        varchar to_status
        int changed_by FK
        timestamptz changed_at
        varchar note
    }
    radiology_report {
        int report_id PK
        int order_id FK
        text indication
        text technique
        text findings
        text impression
        enum status
        int author_id FK
        int signed_by FK
        timestamptz signed_at
        timestamptz created_at
        timestamptz updated_at
    }
    clinical_order ||--o{ order_status_event : "order_id"
    clinical_order ||--o{ radiology_report : "order_id"
    encounter ||--o{ clinical_order : "encounter_id"
    patient ||--o{ clinical_order : "patient_id"
    scan ||--o{ clinical_order : "scan_id"
    staff ||--o{ clinical_order : "ordered_by"
    staff ||--o{ clinical_order : "radiologist_id"
    staff ||--o{ clinical_order : "technologist_id"
    staff ||--o{ radiology_report : "author_id"
    staff ||--o{ radiology_report : "signed_by"
    user ||--o{ order_status_event : "changed_by"
```

### `clinical_order`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| order_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| encounter_id | int | yes | FK → encounter.encounter_id |
| category | enum | no |  |
| code | varchar | no |  |
| code_system | varchar | no | default LOINC |
| display | varchar | no |  |
| priority | enum | no | default routine |
| status | enum | no | default requested |
| indication | text | yes |  |
| ordered_by | int | no | FK → staff.staff_id |
| ordered_at | timestamptz | no | default now() |
| accession_number | varchar | yes |  |
| modality | varchar | yes |  |
| body_part | varchar | yes |  |
| device | varchar | yes |  |
| duration_minutes | int | yes |  |
| scheduled_at | timestamptz | yes |  |
| technologist_id | int | yes | FK → staff.staff_id |
| radiologist_id | int | yes | FK → staff.staff_id |
| scan_id | int | yes | FK → scan.scan_id |
| price | numeric | yes |  |
| cancel_reason | varchar | yes |  |

Checks: `clinical_order_priority_values`, `clinical_order_status_values`, `clinical_order_category_values`, `clinical_order_duration_range`

### `order_status_event`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| event_id | int | no | PK, default None |
| order_id | int | no | FK → clinical_order.order_id |
| from_status | varchar | yes |  |
| to_status | varchar | no |  |
| changed_by | int | no | FK → user.user_id |
| changed_at | timestamptz | no | default now() |
| note | varchar | yes |  |

### `radiology_report`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| report_id | int | no | PK, default None |
| order_id | int | no | FK → clinical_order.order_id |
| indication | text | yes |  |
| technique | text | yes |  |
| findings | text | no |  |
| impression | text | no |  |
| status | enum | no | default preliminary |
| author_id | int | no | FK → staff.staff_id |
| signed_by | int | yes | FK → staff.staff_id |
| signed_at | timestamptz | yes |  |
| created_at | timestamptz | no | default now() |
| updated_at | timestamptz | no | default now() |

Checks: `radiology_report_final_is_signed`, `radiology_report_status_values`

## Imaging & CDSS

```mermaid
erDiagram
    scan {
        int scan_id PK
        int patient_id FK
        int record_id FK
        varchar study_uid
        varchar orthanc_id
        varchar modality
        varchar body_part
        date study_date
        int uploaded_by FK
        timestamptz uploaded_at
        timestamptz archived_at
        int archived_by FK
    }
    annotation {
        int annotation_id PK
        int scan_id FK
        int created_by FK
        enum type
        json data
        text note
        timestamptz created_at
    }
    key_image {
        int key_image_id PK
        int scan_id FK
        int record_id FK
        int created_by FK
        varchar title
        text note
        bytea image_png
        timestamptz created_at
    }
    cdss_result {
        int result_id PK
        int scan_id FK
        varchar model_version
        varchar finding
        float confidence
        json detections
        int image_width
        int image_height
        text report_text
        enum review_status
        int reviewed_by FK
        timestamptz created_at
    }
    medical_record ||--o{ scan : "patient_id"
    medical_record ||--o{ scan : "record_id"
    patient ||--o{ scan : "patient_id"
    scan ||--o{ annotation : "scan_id"
    scan ||--o{ cdss_result : "scan_id"
    scan ||--o{ key_image : "scan_id"
    medical_record ||--o{ key_image : "record_id"
    staff ||--o{ key_image : "created_by"
    staff ||--o{ annotation : "created_by"
    staff ||--o{ cdss_result : "reviewed_by"
    staff ||--o{ scan : "archived_by"
    staff ||--o{ scan : "uploaded_by"
```

### `scan`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| scan_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id, FK → medical_record.patient_id |
| record_id | int | yes | FK → medical_record.record_id, FK → medical_record.record_id |
| study_uid | varchar | no | unique |
| orthanc_id | varchar | no |  |
| modality | varchar | yes |  |
| body_part | varchar | yes |  |
| study_date | date | yes |  |
| uploaded_by | int | no | FK → staff.staff_id |
| uploaded_at | timestamptz | no | default now() |
| archived_at | timestamptz | yes |  |
| archived_by | int | yes | FK → staff.staff_id |

Checks: `scan_archive_has_actor`

### `annotation`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| annotation_id | int | no | PK, default None |
| scan_id | int | no | FK → scan.scan_id |
| created_by | int | no | FK → staff.staff_id |
| type | enum | no |  |
| data | json | no |  |
| note | text | yes |  |
| created_at | timestamptz | no | default now() |

Checks: `annotation_type_values`

### `cdss_result`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| result_id | int | no | PK, default None |
| scan_id | int | no | FK → scan.scan_id |
| model_version | varchar | no |  |
| finding | varchar | yes |  |
| confidence | float | yes |  |
| detections | json | no | default '[]' |
| image_width | int | yes |  |
| image_height | int | yes |  |
| report_text | text | yes |  |
| review_status | enum | no | default pending |
| reviewed_by | int | yes | FK → staff.staff_id |
| created_at | timestamptz | no | default now() |

Checks: `cdss_confidence_0_to_1`, `cdss_result_review_status_values`, `cdss_image_dimensions_positive`, `cdss_review_has_reviewer`

### `key_image`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| key_image_id | int | no | PK, default None |
| scan_id | int | no | FK → scan.scan_id |
| record_id | int | yes | FK → medical_record.record_id |
| created_by | int | no | FK → staff.staff_id |
| title | varchar | no |  |
| note | text | yes |  |
| image_png | bytea | no |  |
| created_at | timestamptz | no | default now() |

Checks: `key_image_not_empty`

`image_png` holds an annotated image (PNG) that a clinician saved from the Image Lab into the patient's record.

## Coding

```mermaid
erDiagram
    icd10_code {
        varchar code PK
        varchar description
        varchar category
    }
    terminology_release {
        int release_id PK
        varchar name
        varchar version
        enum status
        bool fictional
        text notes
        timestamptz imported_at
        timestamptz activated_at
    }
    snomed_concept {
        int id PK
        int release_id FK
        varchar concept_id
        varchar term
        varchar semantic_tag
        bool active
    }
    icd10_map_rule {
        int rule_id PK
        int release_id FK
        varchar snomed_concept
        int map_group
        int map_priority
        varchar map_rule
        varchar map_advice
        varchar map_target
    }
    encounter_diagnosis {
        int diagnosis_id PK
        int patient_id FK
        int encounter_id FK
        int release_id FK
        varchar snomed_concept
        varchar term
        varchar context
        enum coding_status
        text map_advice
        int recorded_by FK
        timestamptz recorded_at
        int confirmed_by FK
        timestamptz confirmed_at
        bool corrected
    }
    diagnosis_icd10 {
        int id PK
        int diagnosis_id FK
        int map_group
        varchar icd10_code FK
        int rule_id FK
    }
    encounter ||--o{ encounter_diagnosis : "encounter_id"
    encounter_diagnosis ||--o{ diagnosis_icd10 : "diagnosis_id"
    icd10_code ||--o{ diagnosis_icd10 : "icd10_code"
    icd10_map_rule ||--o{ diagnosis_icd10 : "rule_id"
    patient ||--o{ encounter_diagnosis : "patient_id"
    staff ||--o{ encounter_diagnosis : "confirmed_by"
    staff ||--o{ encounter_diagnosis : "recorded_by"
    terminology_release ||--o{ encounter_diagnosis : "release_id"
    terminology_release ||--o{ icd10_map_rule : "release_id"
    terminology_release ||--o{ snomed_concept : "release_id"
```

### `icd10_code`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| code | varchar | no | PK |
| description | varchar | no |  |
| category | varchar | no |  |

### `terminology_release`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| release_id | int | no | PK, default None |
| name | varchar | no |  |
| version | varchar | no |  |
| status | enum | no | default draft |
| fictional | bool | no | default true |
| notes | text | yes |  |
| imported_at | timestamptz | no | default now() |
| activated_at | timestamptz | yes |  |

Checks: `terminology_release_status_values`

### `snomed_concept`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| id | int | no | PK, default None |
| release_id | int | no | FK → terminology_release.release_id |
| concept_id | varchar | no |  |
| term | varchar | no |  |
| semantic_tag | varchar | yes |  |
| active | bool | no | default true |

### `icd10_map_rule`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| rule_id | int | no | PK, default None |
| release_id | int | no | FK → terminology_release.release_id |
| snomed_concept | varchar | no |  |
| map_group | int | no |  |
| map_priority | int | no |  |
| map_rule | varchar | no |  |
| map_advice | varchar | yes |  |
| map_target | varchar | yes |  |

### `encounter_diagnosis`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| diagnosis_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| encounter_id | int | yes | FK → encounter.encounter_id |
| release_id | int | no | FK → terminology_release.release_id |
| snomed_concept | varchar | no |  |
| term | varchar | no |  |
| context | varchar | yes |  |
| coding_status | enum | no |  |
| map_advice | text | yes |  |
| recorded_by | int | no | FK → staff.staff_id |
| recorded_at | timestamptz | no | default now() |
| confirmed_by | int | yes | FK → staff.staff_id |
| confirmed_at | timestamptz | yes |  |
| corrected | bool | no | default false |

Checks: `encounter_diagnosis_coding_status_values`

### `diagnosis_icd10`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| id | int | no | PK, default None |
| diagnosis_id | int | no | FK → encounter_diagnosis.diagnosis_id |
| map_group | int | no |  |
| icd10_code | varchar | no | FK → icd10_code.code |
| rule_id | int | yes | FK → icd10_map_rule.rule_id |

## Billing

```mermaid
erDiagram
    service {
        int service_id PK
        varchar name
        text description
        numeric price
        bool is_active
    }
    invoice {
        int invoice_id PK
        int patient_id FK
        int appointment_id FK
        varchar icd10_code FK
        int diagnosis_id FK
        int coverage_id FK
        date issue_date
        date due_date
        numeric total_amount
        enum status
    }
    invoice_item {
        int item_id PK
        int invoice_id FK
        int service_id FK
        int quantity
        numeric unit_price
    }
    payment {
        int payment_id PK
        int invoice_id FK
        numeric amount
        enum method
        enum status
        timestamptz paid_at
        varchar idempotency_key
    }
    insurance_coverage {
        int coverage_id PK
        int patient_id FK
        varchar payer_name
        varchar member_id
        varchar plan_name
        numeric coverage_percent
        date valid_from
        date valid_to
        bool active
    }
    appointment ||--o{ invoice : "appointment_id"
    encounter_diagnosis ||--o{ invoice : "diagnosis_id"
    icd10_code ||--o{ invoice : "icd10_code"
    insurance_coverage ||--o{ invoice : "coverage_id"
    invoice ||--o{ invoice_item : "invoice_id"
    invoice ||--o{ payment : "invoice_id"
    patient ||--o{ insurance_coverage : "patient_id"
    patient ||--o{ invoice : "patient_id"
    service ||--o{ invoice_item : "service_id"
```

### `service`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| service_id | int | no | PK, default None |
| name | varchar | no |  |
| description | text | yes |  |
| price | numeric | no |  |
| is_active | bool | no | default true |

Checks: `service_price_nonnegative`

### `invoice`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| invoice_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| appointment_id | int | yes | FK → appointment.appointment_id |
| icd10_code | varchar | yes | FK → icd10_code.code |
| diagnosis_id | int | yes | FK → encounter_diagnosis.diagnosis_id |
| coverage_id | int | yes | FK → insurance_coverage.coverage_id |
| issue_date | date | no |  |
| due_date | date | no |  |
| total_amount | numeric | no |  |
| status | enum | no | default unpaid |

Checks: `invoice_status_values`, `invoice_total_nonnegative`, `invoice_dates_in_order`

### `invoice_item`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| item_id | int | no | PK, default None |
| invoice_id | int | no | FK → invoice.invoice_id |
| service_id | int | no | FK → service.service_id |
| quantity | int | no |  |
| unit_price | numeric | no |  |

Checks: `invoice_item_price_nonnegative`, `invoice_item_positive_quantity`

### `payment`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| payment_id | int | no | PK, default None |
| invoice_id | int | no | FK → invoice.invoice_id |
| amount | numeric | no |  |
| method | enum | no |  |
| status | enum | no |  |
| paid_at | timestamptz | yes |  |
| idempotency_key | varchar | yes |  |

Checks: `payment_method_values`, `payment_amount_positive`, `payment_success_date`, `payment_status_values`

### `insurance_coverage`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| coverage_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| payer_name | varchar | no |  |
| member_id | varchar | no |  |
| plan_name | varchar | yes |  |
| coverage_percent | numeric | no |  |
| valid_from | date | no |  |
| valid_to | date | yes |  |
| active | bool | no | default true |

Checks: `insurance_coverage_dates`, `insurance_coverage_percent_range`

## Messaging

```mermaid
erDiagram
    hl7_message {
        int message_id PK
        enum direction
        varchar message_type
        varchar control_id
        varchar sender
        varchar receiver
        text raw
        enum status
        varchar ack_code
        text ack_raw
        int attempts
        timestamptz next_attempt_at
        text last_error
        int patient_id FK
        varchar trigger
        int replay_of FK
        timestamptz created_at
        timestamptz sent_at
    }
    hl7_message ||--o{ hl7_message : "replay_of"
    patient ||--o{ hl7_message : "patient_id"
```

### `hl7_message`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| message_id | int | no | PK, default None |
| direction | enum | no |  |
| message_type | varchar | no |  |
| control_id | varchar | no |  |
| sender | varchar | no | default HCIS_EMR |
| receiver | varchar | yes |  |
| raw | text | no |  |
| status | enum | no |  |
| ack_code | varchar | yes |  |
| ack_raw | text | yes |  |
| attempts | int | no | default 0 |
| next_attempt_at | timestamptz | yes |  |
| last_error | text | yes |  |
| patient_id | int | yes | FK → patient.patient_id |
| trigger | varchar | yes |  |
| replay_of | int | yes | FK → hl7_message.message_id |
| created_at | timestamptz | no | default now() |
| sent_at | timestamptz | yes |  |

Checks: `hl7_message_status_values`, `hl7_message_direction_values`

## Clinical notes and encounter events

```mermaid
erDiagram
    encounter_event {
        int event_id PK
        int encounter_id FK
        enum event_type
        varchar location
        timestamptz occurred_at
        int recorded_by FK
    }
    clinical_note {
        int note_id PK
        int patient_id FK
        int encounter_id FK
        int author_id FK
        text subjective
        text objective
        text assessment
        text plan
        int amends_note_id FK
        timestamptz created_at
    }
    clinical_note ||--o{ clinical_note : "amends_note_id"
    encounter ||--o{ clinical_note : "encounter_id"
    encounter ||--o{ encounter_event : "encounter_id"
    patient ||--o{ clinical_note : "patient_id"
    staff ||--o{ clinical_note : "author_id"
    user ||--o{ encounter_event : "recorded_by"
```

### `encounter_event`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| event_id | int | no | PK, default None |
| encounter_id | int | no | FK → encounter.encounter_id |
| event_type | enum | no |  |
| location | varchar | yes |  |
| occurred_at | timestamptz | no | default now() |
| recorded_by | int | no | FK → user.user_id |

Checks: `encounter_event_type_values`

### `clinical_note`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| note_id | int | no | PK, default None |
| patient_id | int | no | FK → patient.patient_id |
| encounter_id | int | yes | FK → encounter.encounter_id |
| author_id | int | no | FK → staff.staff_id |
| subjective | text | yes |  |
| objective | text | yes |  |
| assessment | text | yes |  |
| plan | text | yes |  |
| amends_note_id | int | yes | FK → clinical_note.note_id |
| created_at | timestamptz | no | default now() |

## Operations & inventory

```mermaid
erDiagram
    stock_item {
        int item_id PK
        varchar sku
        varchar name
        int quantity
        int reorder_at
    }
    stock_movement {
        int movement_id PK
        int item_id FK
        int user_id FK
        int change
        int balance
        varchar reason
        timestamptz created_at
    }
    stock_item ||--o{ stock_movement : "item_id"
    user ||--o{ stock_movement : "user_id"
```

### `stock_item`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| item_id | int | no | PK, default None |
| sku | varchar | no | unique |
| name | varchar | no |  |
| quantity | int | no | default 0 |
| reorder_at | int | no |  |

Checks: `stock_item_threshold_nonnegative`, `stock_item_quantity_nonnegative`

### `stock_movement`

| Column | Type | Null | Key / rule |
| --- | --- | :-: | --- |
| movement_id | int | no | PK, default None |
| item_id | int | no | FK → stock_item.item_id |
| user_id | int | no | FK → user.user_id |
| change | int | no |  |
| balance | int | no |  |
| reason | varchar | no |  |
| created_at | timestamptz | no | default now() |

Checks: `stock_movement_change_nonzero`
