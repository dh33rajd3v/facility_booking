"""Final release: Govt./PSU proof documents and their review.

Revision ID: 0005_verification
Revises: 0004_costing_notifications_admin
Create Date: 2026-11-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_verification"
down_revision = "0004_costing_notifications_admin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "category_verifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("requested_category", sa.String(10), server_default=sa.text("'GOVT'"), nullable=False),
        sa.Column("status", sa.String(10), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("stored_name", sa.String(64), nullable=False),
        sa.Column("content_type", sa.String(50), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("review_remark", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_category_verifications_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name="fk_category_verifications_reviewed_by"),
        sa.UniqueConstraint("stored_name", name="uq_category_verifications_stored_name"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')", name="ck_category_verifications_status_valid"
        ),
        sa.CheckConstraint("requested_category IN ('GOVT')", name="ck_category_verifications_category_valid"),
        sa.CheckConstraint("size_bytes > 0", name="ck_category_verifications_size_positive"),
        sa.CheckConstraint(
            "status <> 'REJECTED' OR review_remark IS NOT NULL",
            name="ck_category_verifications_reject_needs_remark",
        ),
    )
    op.create_index(
        "ix_category_verifications_status_uploaded", "category_verifications", ["status", "uploaded_at"]
    )
    op.create_index("ix_category_verifications_user_uploaded", "category_verifications", ["user_id", "uploaded_at"])
    op.create_index(
        "uq_category_verifications_one_pending",
        "category_verifications",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_index("uq_category_verifications_one_pending", table_name="category_verifications")
    op.drop_index("ix_category_verifications_user_uploaded", table_name="category_verifications")
    op.drop_index("ix_category_verifications_status_uploaded", table_name="category_verifications")
    op.drop_table("category_verifications")
