"""Add CDSS detection boxes, image dimensions, and bbox annotation type."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_cdss_detections"
down_revision = "0002_imaging_integrity"


def upgrade():
    op.add_column(
        "cdss_result",
        sa.Column(
            "detections",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "cdss_result",
        sa.Column("image_width", sa.Integer(), nullable=True),
    )
    op.add_column(
        "cdss_result",
        sa.Column("image_height", sa.Integer(), nullable=True),
    )
    op.create_check_constraint(
        "cdss_detections_is_array",
        "cdss_result",
        "jsonb_typeof(detections) = 'array'",
    )
    op.create_check_constraint(
        "cdss_image_dimensions_positive",
        "cdss_result",
        "(image_width IS NULL AND image_height IS NULL) OR "
        "(image_width > 0 AND image_height > 0)",
    )

    op.drop_constraint("annotation_type_values", "annotation", type_="check")
    op.create_check_constraint(
        "annotation_type_values",
        "annotation",
        "type IN ('arrow', 'length', 'angle', 'note', 'bbox')",
    )


def downgrade():
    bind = op.get_bind()
    bbox_count = bind.execute(
        sa.text("SELECT COUNT(*) FROM annotation WHERE type = 'bbox'")
    ).scalar_one()
    if bbox_count:
        raise RuntimeError(
            "Cannot downgrade 0003_cdss_detections while bbox annotations exist."
        )

    op.drop_constraint("annotation_type_values", "annotation", type_="check")
    op.create_check_constraint(
        "annotation_type_values",
        "annotation",
        "type IN ('arrow', 'length', 'angle', 'note')",
    )

    op.drop_constraint("cdss_image_dimensions_positive", "cdss_result", type_="check")
    op.drop_constraint("cdss_detections_is_array", "cdss_result", type_="check")
    op.drop_column("cdss_result", "image_height")
    op.drop_column("cdss_result", "image_width")
    op.drop_column("cdss_result", "detections")
