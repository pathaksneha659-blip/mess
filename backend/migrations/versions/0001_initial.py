"""Create the original application tables.

Revision ID: 0001
"""
from alembic import op
from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, inspect

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    existing = set(inspect(op.get_bind()).get_table_names())
    if "users" not in existing:
        op.create_table(
            "users",
            Column("id", Integer, primary_key=True),
            Column("name", String(80), nullable=False),
            Column("email", String(200), nullable=False),
            Column("password_hash", String(100), nullable=False),
            Column("role", String(10), nullable=False),
            UniqueConstraint("email"),
        )
    if "menus" not in existing:
        op.create_table(
            "menus",
            Column("id", Integer, primary_key=True),
            Column("date", Date, nullable=False),
            Column("meal_type", String(10), nullable=False),
            Column("menu_items", JSON, nullable=False),
            Column("special_notes", String(300), nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
            UniqueConstraint("date", "meal_type"),
        )
        op.create_index("ix_menus_date", "menus", ["date"])
    if "feedback" not in existing:
        op.create_table(
            "feedback",
            Column("id", Integer, primary_key=True),
            Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
            Column("menu_id", Integer, ForeignKey("menus.id", ondelete="CASCADE"), nullable=False),
            Column("rating", Integer, nullable=False),
            Column("comment", String(500), nullable=False),
            Column("created_at", DateTime(timezone=True), nullable=False),
            UniqueConstraint("user_id", "menu_id"),
            CheckConstraint("rating BETWEEN 1 AND 5"),
        )
        op.create_index("ix_feedback_user_id", "feedback", ["user_id"])
    if "notices" not in existing:
        op.create_table(
            "notices",
            Column("id", Integer, primary_key=True),
            Column("message", String(300), nullable=False),
            Column("created_at", DateTime(timezone=True), nullable=False),
        )


def downgrade():
    op.drop_table("notices")
    op.drop_index("ix_feedback_user_id", table_name="feedback")
    op.drop_table("feedback")
    op.drop_index("ix_menus_date", table_name="menus")
    op.drop_table("menus")
    op.drop_table("users")
