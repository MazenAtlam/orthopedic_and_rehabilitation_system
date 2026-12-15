"""Image-lab measurement types: area, rectangle, ellipse, freehand (SB2.1-SB2.6)."""

import sqlalchemy as sa
from alembic import op

revision = "0006_lab_measurements"
down_revision = "0005_scan_archive"

NEW = "('arrow', 'length', 'angle', 'note', 'bbox', 'area', 'rectangle', 'ellipse', 'freehand')"
OLD = "('arrow', 'length', 'angle', 'note', 'bbox')"


def upgrade():
    op.drop_constraint("annotation_type_values", "annotation", type_="check")
    # The ORM enum column is VARCHAR sized to the longest value ("rectangle"/"freehand").
    op.alter_column("annotation", "type", type_=sa.String(length=9))
    op.create_check_constraint("annotation_type_values", "annotation", f"type IN {NEW}")


def downgrade():
    bind = op.get_bind()
    count = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM annotation WHERE type IN "
            "('area', 'rectangle', 'ellipse', 'freehand')"
        )
    ).scalar_one()
    if count:
        raise RuntimeError("Cannot downgrade while image-lab measurements exist.")
    op.drop_constraint("annotation_type_values", "annotation", type_="check")
    op.create_check_constraint("annotation_type_values", "annotation", f"type IN {OLD}")
