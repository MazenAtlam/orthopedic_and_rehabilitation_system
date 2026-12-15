"""Clinical record, orders/RIS, observations and SNOMED → ICD-10 coding (phase 6)."""

import sqlalchemy as sa
from alembic import op

revision = "0008_clinical"
down_revision = "0007_hl7_messages"


def upgrade():
    op.create_table(
        "terminology_release",
        sa.Column(
            "release_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "active",
                "retired",
                name="terminology_release_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="draft",
            nullable=False,
        ),
        sa.Column("fictional", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("release_id"),
        sa.UniqueConstraint("name", "version", name="terminology_release_once"),
    )
    op.create_table(
        "icd10_map_rule",
        sa.Column("rule_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("snomed_concept", sa.String(length=20), nullable=False),
        sa.Column("map_group", sa.Integer(), nullable=False),
        sa.Column("map_priority", sa.Integer(), nullable=False),
        sa.Column("map_rule", sa.String(length=255), nullable=False),
        sa.Column("map_advice", sa.String(length=255), nullable=True),
        sa.Column("map_target", sa.String(length=10), nullable=True),
        sa.ForeignKeyConstraint(
            ["release_id"], ["terminology_release.release_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("rule_id"),
        sa.UniqueConstraint(
            "release_id",
            "snomed_concept",
            "map_group",
            "map_priority",
            name="icd10_map_rule_once",
        ),
    )
    op.create_index(
        op.f("ix_icd10_map_rule_snomed_concept"),
        "icd10_map_rule",
        ["snomed_concept"],
        unique=False,
    )
    op.create_table(
        "snomed_concept",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("concept_id", sa.String(length=20), nullable=False),
        sa.Column("term", sa.String(length=255), nullable=False),
        sa.Column("semantic_tag", sa.String(length=40), nullable=True),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        sa.ForeignKeyConstraint(
            ["release_id"], ["terminology_release.release_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("release_id", "concept_id", name="snomed_concept_once"),
    )
    op.create_table(
        "allergy",
        sa.Column(
            "allergy_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("substance", sa.String(length=150), nullable=False),
        sa.Column("reaction", sa.String(length=255), nullable=True),
        sa.Column(
            "severity",
            sa.Enum(
                "mild",
                "moderate",
                "severe",
                name="allergy_severity_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "inactive",
                "entered_in_error",
                name="allergy_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "patient_reported", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["recorded_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("allergy_id"),
    )
    op.create_index(
        op.f("ix_allergy_patient_id"), "allergy", ["patient_id"], unique=False
    )
    op.create_table(
        "consent",
        sa.Column(
            "consent_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column(
            "scope",
            sa.Enum(
                "data_sharing",
                "research",
                "portal_results",
                name="consent_scope_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["recorded_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("consent_id"),
    )
    op.create_index(
        op.f("ix_consent_patient_id"), "consent", ["patient_id"], unique=False
    )
    op.create_table(
        "encounter",
        sa.Column(
            "encounter_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column(
            "encounter_class",
            sa.Enum(
                "outpatient",
                "inpatient",
                "emergency",
                name="encounter_class_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "in_progress",
                "finished",
                "cancelled",
                name="encounter_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="in_progress",
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("location", sa.String(length=60), nullable=True),
        sa.Column("attending_id", sa.Integer(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discharge_disposition", sa.String(length=60), nullable=True),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="encounter_end_after_start",
        ),
        sa.ForeignKeyConstraint(
            ["attending_id"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("encounter_id"),
    )
    op.create_index(
        op.f("ix_encounter_patient_id"), "encounter", ["patient_id"], unique=False
    )
    op.create_table(
        "problem",
        sa.Column(
            "problem_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("icd10_code", sa.String(length=10), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "resolved",
                "historical",
                name="problem_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="active",
            nullable=False,
        ),
        sa.Column("onset_date", sa.Date(), nullable=True),
        sa.Column("resolved_date", sa.Date(), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "resolved_date IS NULL OR onset_date IS NULL OR resolved_date >= onset_date",
            name="problem_resolved_after_onset",
        ),
        sa.ForeignKeyConstraint(
            ["icd10_code"], ["icd10_code.code"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("problem_id"),
    )
    op.create_index(
        op.f("ix_problem_patient_id"), "problem", ["patient_id"], unique=False
    )
    op.create_table(
        "clinical_note",
        sa.Column("note_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("encounter_id", sa.Integer(), nullable=True),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("subjective", sa.Text(), nullable=True),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("assessment", sa.Text(), nullable=True),
        sa.Column("plan", sa.Text(), nullable=True),
        sa.Column("amends_note_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["amends_note_id"], ["clinical_note.note_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["author_id"], ["staff.staff_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["encounter_id"], ["encounter.encounter_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("note_id"),
    )
    op.create_index(
        op.f("ix_clinical_note_patient_id"),
        "clinical_note",
        ["patient_id"],
        unique=False,
    )
    op.create_table(
        "encounter_diagnosis",
        sa.Column(
            "diagnosis_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("encounter_id", sa.Integer(), nullable=True),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("snomed_concept", sa.String(length=20), nullable=False),
        sa.Column("term", sa.String(length=255), nullable=False),
        sa.Column("context", sa.String(length=255), nullable=True),
        sa.Column(
            "coding_status",
            sa.Enum(
                "pending_coding",
                "proposed",
                "confirmed",
                name="encounter_diagnosis_coding_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("map_advice", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("confirmed_by", sa.Integer(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("corrected", sa.Boolean(), server_default="false", nullable=False),
        sa.ForeignKeyConstraint(
            ["confirmed_by"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"], ["encounter.encounter_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["release_id"], ["terminology_release.release_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("diagnosis_id"),
    )
    op.create_index(
        op.f("ix_encounter_diagnosis_patient_id"),
        "encounter_diagnosis",
        ["patient_id"],
        unique=False,
    )
    op.create_table(
        "encounter_event",
        sa.Column("event_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("encounter_id", sa.Integer(), nullable=False),
        sa.Column(
            "event_type",
            sa.Enum(
                "admit",
                "transfer",
                "discharge",
                "visit",
                name="encounter_event_type_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("location", sa.String(length=60), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["encounter_id"], ["encounter.encounter_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["recorded_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        op.f("ix_encounter_event_encounter_id"),
        "encounter_event",
        ["encounter_id"],
        unique=False,
    )
    op.create_table(
        "clinical_order",
        sa.Column("order_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("encounter_id", sa.Integer(), nullable=True),
        sa.Column(
            "category",
            sa.Enum(
                "imaging",
                "lab",
                "rehab",
                name="clinical_order_category_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column(
            "code_system", sa.String(length=20), server_default="LOINC", nullable=False
        ),
        sa.Column("display", sa.String(length=150), nullable=False),
        sa.Column(
            "priority",
            sa.Enum(
                "routine",
                "urgent",
                "stat",
                name="clinical_order_priority_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="routine",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "requested",
                "scheduled",
                "arrived",
                "in_progress",
                "completed",
                "reported",
                "cancelled",
                name="clinical_order_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="requested",
            nullable=False,
        ),
        sa.Column("indication", sa.Text(), nullable=True),
        sa.Column("ordered_by", sa.Integer(), nullable=False),
        sa.Column(
            "ordered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("accession_number", sa.String(length=20), nullable=True),
        sa.Column("modality", sa.String(length=10), nullable=True),
        sa.Column("body_part", sa.String(length=50), nullable=True),
        sa.Column("device", sa.String(length=60), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("technologist_id", sa.Integer(), nullable=True),
        sa.Column("radiologist_id", sa.Integer(), nullable=True),
        sa.Column("scan_id", sa.Integer(), nullable=True),
        sa.Column("price", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("cancel_reason", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes BETWEEN 5 AND 480",
            name="clinical_order_duration_range",
        ),
        sa.ForeignKeyConstraint(
            ["encounter_id"], ["encounter.encounter_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["ordered_by"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["radiologist_id"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["scan_id"], ["scan.scan_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["technologist_id"], ["staff.staff_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("order_id"),
        sa.UniqueConstraint("accession_number", name="clinical_order_accession_once"),
    )
    op.create_index(
        op.f("ix_clinical_order_patient_id"),
        "clinical_order",
        ["patient_id"],
        unique=False,
    )
    op.create_index(
        "ix_clinical_order_status",
        "clinical_order",
        ["status", "category"],
        unique=False,
    )
    op.create_table(
        "diagnosis_icd10",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("diagnosis_id", sa.Integer(), nullable=False),
        sa.Column("map_group", sa.Integer(), nullable=False),
        sa.Column("icd10_code", sa.String(length=10), nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["diagnosis_id"], ["encounter_diagnosis.diagnosis_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["icd10_code"], ["icd10_code.code"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"], ["icd10_map_rule.rule_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "diagnosis_id", "map_group", name="diagnosis_icd10_group_once"
        ),
    )
    op.create_index(
        op.f("ix_diagnosis_icd10_diagnosis_id"),
        "diagnosis_icd10",
        ["diagnosis_id"],
        unique=False,
    )
    op.create_table(
        "observation",
        sa.Column(
            "observation_id", sa.Integer(), sa.Identity(always=False), nullable=False
        ),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("loinc_code", sa.String(length=20), nullable=False),
        sa.Column("display", sa.String(length=150), nullable=False),
        sa.Column("value_numeric", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(length=30), nullable=True),
        sa.Column("reference_low", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("reference_high", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("flag", sa.String(length=2), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "preliminary",
                "final",
                "corrected",
                name="observation_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="final",
            nullable=False,
        ),
        sa.Column(
            "source", sa.String(length=60), server_default="HCIS_EMR", nullable=False
        ),
        sa.Column("original_value", sa.String(length=60), nullable=True),
        sa.Column("original_unit", sa.String(length=30), nullable=True),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("recorded_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["order_id"], ["clinical_order.order_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.patient_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["recorded_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("observation_id"),
    )
    op.create_index(
        op.f("ix_observation_order_id"), "observation", ["order_id"], unique=False
    )
    op.create_index(
        op.f("ix_observation_patient_id"), "observation", ["patient_id"], unique=False
    )
    op.create_table(
        "order_status_event",
        sa.Column("event_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["changed_by"], ["user.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["order_id"], ["clinical_order.order_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        op.f("ix_order_status_event_order_id"),
        "order_status_event",
        ["order_id"],
        unique=False,
    )
    op.create_table(
        "radiology_report",
        sa.Column("report_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("indication", sa.Text(), nullable=True),
        sa.Column("technique", sa.Text(), nullable=True),
        sa.Column("findings", sa.Text(), nullable=False),
        sa.Column("impression", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "preliminary",
                "final",
                "amended",
                name="radiology_report_status_values",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="preliminary",
            nullable=False,
        ),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("signed_by", sa.Integer(), nullable=True),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status = 'preliminary' OR (signed_by IS NOT NULL AND signed_at IS NOT NULL)",
            name="radiology_report_final_is_signed",
        ),
        sa.ForeignKeyConstraint(["author_id"], ["staff.staff_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["order_id"], ["clinical_order.order_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["signed_by"], ["staff.staff_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("report_id"),
        sa.UniqueConstraint("order_id", name="radiology_report_one_per_order"),
    )
    op.add_column("invoice", sa.Column("diagnosis_id", sa.Integer(), nullable=True))
    op.create_index(
        op.f("ix_invoice_diagnosis_id"), "invoice", ["diagnosis_id"], unique=False
    )
    op.create_foreign_key(
        "invoice_diagnosis_id_fkey",
        "invoice",
        "encounter_diagnosis",
        ["diagnosis_id"],
        ["diagnosis_id"],
        ondelete="RESTRICT",
    )
    op.add_column("patient", sa.Column("mrn", sa.String(length=20), nullable=True))
    op.create_unique_constraint("patient_mrn_key", "patient", ["mrn"])
    # Existing patients get their permanent MRN now; new ones on insert.
    op.execute(
        "UPDATE patient SET mrn = 'MRN' || lpad(patient_id::text, 7, '0') WHERE mrn IS NULL"
    )


def downgrade():
    op.drop_constraint("patient_mrn_key", "patient", type_="unique")
    op.drop_column("patient", "mrn")
    op.drop_constraint("invoice_diagnosis_id_fkey", "invoice", type_="foreignkey")
    op.drop_index(op.f("ix_invoice_diagnosis_id"), table_name="invoice")
    op.drop_column("invoice", "diagnosis_id")
    op.drop_table("radiology_report")
    op.drop_index(
        op.f("ix_order_status_event_order_id"), table_name="order_status_event"
    )
    op.drop_table("order_status_event")
    op.drop_index(op.f("ix_observation_patient_id"), table_name="observation")
    op.drop_index(op.f("ix_observation_order_id"), table_name="observation")
    op.drop_table("observation")
    op.drop_index(op.f("ix_diagnosis_icd10_diagnosis_id"), table_name="diagnosis_icd10")
    op.drop_table("diagnosis_icd10")
    op.drop_index("ix_clinical_order_status", table_name="clinical_order")
    op.drop_index(op.f("ix_clinical_order_patient_id"), table_name="clinical_order")
    op.drop_table("clinical_order")
    op.drop_index(op.f("ix_encounter_event_encounter_id"), table_name="encounter_event")
    op.drop_table("encounter_event")
    op.drop_index(
        op.f("ix_encounter_diagnosis_patient_id"), table_name="encounter_diagnosis"
    )
    op.drop_table("encounter_diagnosis")
    op.drop_index(op.f("ix_clinical_note_patient_id"), table_name="clinical_note")
    op.drop_table("clinical_note")
    op.drop_index(op.f("ix_problem_patient_id"), table_name="problem")
    op.drop_table("problem")
    op.drop_index(op.f("ix_encounter_patient_id"), table_name="encounter")
    op.drop_table("encounter")
    op.drop_index(op.f("ix_consent_patient_id"), table_name="consent")
    op.drop_table("consent")
    op.drop_index(op.f("ix_allergy_patient_id"), table_name="allergy")
    op.drop_table("allergy")
    op.drop_table("snomed_concept")
    op.drop_index(op.f("ix_icd10_map_rule_snomed_concept"), table_name="icd10_map_rule")
    op.drop_table("icd10_map_rule")
    op.drop_table("terminology_release")
