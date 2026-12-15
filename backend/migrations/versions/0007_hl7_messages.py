"""HL7 v2 message outbox/inbox (M4, B3.4)."""

import sqlalchemy as sa
from alembic import op

revision = "0007_hl7_messages"
down_revision = "0006_lab_measurements"


def upgrade():
    op.create_table(
        "hl7_message",
        sa.Column("message_id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("message_type", sa.String(length=20), nullable=False),
        sa.Column("control_id", sa.String(length=64), nullable=False),
        sa.Column("sender", sa.String(length=64), nullable=False, server_default="HCIS_EMR"),
        sa.Column("receiver", sa.String(length=64), nullable=True),
        sa.Column("raw", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=9), nullable=False),
        sa.Column("ack_code", sa.String(length=2), nullable=True),
        sa.Column("ack_raw", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "patient_id",
            sa.Integer(),
            sa.ForeignKey("patient.patient_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("trigger", sa.String(length=80), nullable=True),
        sa.Column(
            "replay_of",
            sa.Integer(),
            sa.ForeignKey("hl7_message.message_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("direction IN ('outbound', 'inbound')", name="hl7_message_direction_values"),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'error', 'retrying', 'failed', 'processed', 'rejected')",
            name="hl7_message_status_values",
        ),
        sa.UniqueConstraint("direction", "sender", "control_id", name="hl7_message_control_id_once"),
    )
    op.create_index("ix_hl7_message_message_type", "hl7_message", ["message_type"])
    op.create_index("ix_hl7_message_patient_id", "hl7_message", ["patient_id"])
    op.create_index("ix_hl7_message_status_next", "hl7_message", ["status", "next_attempt_at"])


def downgrade():
    op.drop_index("ix_hl7_message_status_next", table_name="hl7_message")
    op.drop_index("ix_hl7_message_patient_id", table_name="hl7_message")
    op.drop_index("ix_hl7_message_message_type", table_name="hl7_message")
    op.drop_table("hl7_message")
