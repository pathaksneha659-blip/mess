"""Add hygiene rating, nutrition, smart preferences, notifications, complaints, inventory, wastage, budget, and invites.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, JSON, String, UniqueConstraint

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", Column("is_approved", Boolean, nullable=False, server_default="1"))
    op.add_column("feedback", Column("hygiene_rating", Integer, nullable=True))
    op.add_column("student_preferences", Column("spicy_preference", String(20), nullable=False, server_default=""))
    op.add_column("student_preferences", Column("dietary_restrictions", JSON, nullable=False, server_default="[]"))

    op.add_column("dishes", Column("nutrition_calories", Float, nullable=True))
    op.add_column("dishes", Column("nutrition_protein_g", Float, nullable=True))
    op.add_column("dishes", Column("nutrition_carbs_g", Float, nullable=True))
    op.add_column("dishes", Column("nutrition_fat_g", Float, nullable=True))
    op.add_column("dishes", Column("nutrition_is_estimate", Boolean, nullable=False, server_default="1"))
    op.add_column("dishes", Column("nutrition_source", String(160), nullable=False, server_default=""))

    op.add_column("menu_plans", Column("budget_limit", Float, nullable=True))

    op.add_column("ai_reports", Column("sentiment_breakdown", JSON, nullable=False, server_default="{}"))
    op.add_column("ai_reports", Column("complaint_clusters", JSON, nullable=False, server_default="[]"))
    op.add_column("ai_reports", Column("source_feedback_ids", JSON, nullable=False, server_default="[]"))
    op.add_column("ai_reports", Column("insufficient_data", Boolean, nullable=False, server_default="0"))

    op.create_table(
        "notifications",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        Column("title", String(160), nullable=False),
        Column("message", String(500), nullable=False),
        Column("category", String(40), nullable=False),
        Column("event_key", String(120), nullable=False),
        Column("is_read", Boolean, nullable=False, server_default="0"),
        Column("created_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("user_id", "event_key"),
    )
    op.create_index("ix_notifications_mess_id", "notifications", ["mess_id"])
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])

    op.create_table(
        "complaints",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        Column("menu_id", Integer, nullable=True),
        Column("category", String(40), nullable=False),
        Column("title", String(160), nullable=False),
        Column("description", String(1000), nullable=False),
        Column("related_meal_type", String(20), nullable=False),
        Column("related_dish", String(120), nullable=False),
        Column("is_shared", Boolean, nullable=False, server_default="0"),
        Column("status", String(20), nullable=False),
        Column("admin_response", String(1000), nullable=False),
        Column("responded_by", Integer, nullable=True),
        Column("responded_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_complaints_mess_id", "complaints", ["mess_id"])
    op.create_index("ix_complaints_user_id", "complaints", ["user_id"])
    op.create_index("ix_complaints_status", "complaints", ["status"])

    op.create_table(
        "inventory_items",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("ingredient_name", String(120), nullable=False),
        Column("available_quantity", Float, nullable=False),
        Column("unit", String(30), nullable=False),
        Column("min_threshold", Float, nullable=False, server_default="0"),
        Column("unit_price", Float, nullable=True),
        Column("purchase_date", Date, nullable=True),
        Column("expiry_date", Date, nullable=True),
        Column("quantity_consumed", Float, nullable=False, server_default="0"),
        Column("updated_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_inventory_items_mess_id", "inventory_items", ["mess_id"])

    op.create_table(
        "wastage_logs",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("date", Date, nullable=False),
        Column("meal_type", String(20), nullable=False),
        Column("food_prepared", Float, nullable=False),
        Column("food_served", Float, nullable=False),
        Column("food_wasted", Float, nullable=False),
        Column("unit", String(30), nullable=False),
        Column("notes", String(300), nullable=False),
        Column("logged_by", Integer, ForeignKey("users.id"), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_wastage_logs_mess_id", "wastage_logs", ["mess_id"])
    op.create_index("ix_wastage_logs_date", "wastage_logs", ["date"])

    op.create_table(
        "weekly_budgets",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("week_start", Date, nullable=False),
        Column("planned_budget", Float, nullable=False),
        Column("actual_spent", Float, nullable=False, server_default="0"),
        Column("notes", String(500), nullable=False),
        Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("mess_id", "week_start"),
    )
    op.create_index("ix_weekly_budgets_mess_id", "weekly_budgets", ["mess_id"])
    op.create_index("ix_weekly_budgets_week_start", "weekly_budgets", ["week_start"])

    op.create_table(
        "invite_codes",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("code", String(32), nullable=False),
        Column("role", String(20), nullable=False),
        Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
        Column("used_by", Integer, nullable=True),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("code"),
    )
    op.create_index("ix_invite_codes_mess_id", "invite_codes", ["mess_id"])


def downgrade():
    op.drop_index("ix_invite_codes_mess_id", table_name="invite_codes")
    op.drop_table("invite_codes")
    op.drop_index("ix_weekly_budgets_week_start", table_name="weekly_budgets")
    op.drop_index("ix_weekly_budgets_mess_id", table_name="weekly_budgets")
    op.drop_table("weekly_budgets")
    op.drop_index("ix_wastage_logs_date", table_name="wastage_logs")
    op.drop_index("ix_wastage_logs_mess_id", table_name="wastage_logs")
    op.drop_table("wastage_logs")
    op.drop_index("ix_inventory_items_mess_id", table_name="inventory_items")
    op.drop_table("inventory_items")
    op.drop_index("ix_complaints_status", table_name="complaints")
    op.drop_index("ix_complaints_user_id", table_name="complaints")
    op.drop_index("ix_complaints_mess_id", table_name="complaints")
    op.drop_table("complaints")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_index("ix_notifications_mess_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_column("ai_reports", "insufficient_data")
    op.drop_column("ai_reports", "source_feedback_ids")
    op.drop_column("ai_reports", "complaint_clusters")
    op.drop_column("ai_reports", "sentiment_breakdown")
    op.drop_column("menu_plans", "budget_limit")
    op.drop_column("dishes", "nutrition_source")
    op.drop_column("dishes", "nutrition_is_estimate")
    op.drop_column("dishes", "nutrition_fat_g")
    op.drop_column("dishes", "nutrition_carbs_g")
    op.drop_column("dishes", "nutrition_protein_g")
    op.drop_column("dishes", "nutrition_calories")
    op.drop_column("student_preferences", "dietary_restrictions")
    op.drop_column("student_preferences", "spicy_preference")
    op.drop_column("feedback", "hygiene_rating")
    op.drop_column("users", "is_approved")
