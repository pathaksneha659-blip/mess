"""Add student preferences and admin-managed dish tags.

Revision ID: 0003
Revises: 0002
"""
from alembic import op
from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, String, UniqueConstraint

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_preferences",
        Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        Column("dietary_preferences", JSON, nullable=False),
        Column("allergies", JSON, nullable=False),
        Column("dislikes", JSON, nullable=False),
    )
    op.create_table(
        "dishes",
        Column("id", Integer, primary_key=True),
        Column("name", String(120), nullable=False),
        Column("name_key", String(120), nullable=False),
        Column("dietary_tags", JSON, nullable=False),
        Column("allergens", JSON, nullable=False),
        Column("allergens_verified", Boolean, nullable=False),
        UniqueConstraint("name_key"),
    )


def downgrade():
    op.drop_table("dishes")
    op.drop_table("student_preferences")
