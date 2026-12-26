"""Add mess management, PDF menus, extended feedback, food requests, menu plans, and AI reports.

Revision ID: 0004
Revises: 0003
"""
import datetime as dt
from alembic import op
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, table, column

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "messes",
        Column("id", Integer, primary_key=True),
        Column("name", String(120), nullable=False),
        Column("hostel_name", String(120), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
    )
    messes_table = table(
        "messes",
        column("id", Integer),
        column("name", String),
        column("hostel_name", String),
        column("created_at", DateTime),
    )
    op.bulk_insert(
        messes_table,
        [{"id": 1, "name": "Main Hostel Mess", "hostel_name": "Hostel Block A", "created_at": dt.datetime.now(dt.timezone.utc)}],
    )

    op.add_column("users", Column("mess_id", Integer, nullable=False, server_default="1"))
    op.create_index("ix_users_mess_id", "users", ["mess_id"])

    op.add_column("menus", Column("mess_id", Integer, nullable=False, server_default="1"))
    op.create_index("ix_menus_mess_id", "menus", ["mess_id"])

    op.add_column("feedback", Column("taste_rating", Integer, nullable=True))
    op.add_column("feedback", Column("quality_rating", Integer, nullable=True))
    op.add_column("feedback", Column("quantity_rating", Integer, nullable=True))
    op.add_column("feedback", Column("tags", JSON, nullable=False, server_default="[]"))
    op.add_column("feedback", Column("updated_at", DateTime(timezone=True), nullable=True))

    op.add_column("notices", Column("mess_id", Integer, nullable=False, server_default="1"))
    op.add_column("notices", Column("title", String(120), nullable=False, server_default="Menu Update"))
    op.add_column("notices", Column("category", String(30), nullable=False, server_default="general"))
    op.create_index("ix_notices_mess_id", "notices", ["mess_id"])

    op.add_column("dishes", Column("mess_id", Integer, nullable=False, server_default="1"))
    op.create_index("ix_dishes_mess_id", "dishes", ["mess_id"])

    op.create_table(
        "uploaded_menus",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("title", String(160), nullable=False),
        Column("period_type", String(20), nullable=False),
        Column("valid_from", Date, nullable=False),
        Column("valid_to", Date, nullable=False),
        Column("file_name", String(255), nullable=False),
        Column("stored_path", String(500), nullable=False),
        Column("file_size", Integer, nullable=False),
        Column("mime_type", String(100), nullable=False),
        Column("uploaded_by", Integer, ForeignKey("users.id"), nullable=False),
        Column("uploaded_at", DateTime(timezone=True), nullable=False),
        Column("status", String(20), nullable=False),
        Column("is_active", Boolean, nullable=False, server_default="1"),
        Column("extracted_entries", JSON, nullable=False),
    )
    op.create_index("ix_uploaded_menus_mess_id", "uploaded_menus", ["mess_id"])
    op.create_index("ix_uploaded_menus_valid_from", "uploaded_menus", ["valid_from"])
    op.create_index("ix_uploaded_menus_valid_to", "uploaded_menus", ["valid_to"])

    op.create_table(
        "menu_plans",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("title", String(160), nullable=False),
        Column("week_start", Date, nullable=False),
        Column("status", String(20), nullable=False),
        Column("entries", JSON, nullable=False),
        Column("notes", String(500), nullable=False),
        Column("created_by", Integer, ForeignKey("users.id"), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        Column("published_at", DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_menu_plans_mess_id", "menu_plans", ["mess_id"])
    op.create_index("ix_menu_plans_week_start", "menu_plans", ["week_start"])

    op.create_table(
        "food_requests",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        Column("title", String(160), nullable=False),
        Column("description", String(1000), nullable=False),
        Column("category", String(40), nullable=False),
        Column("related_meal_type", String(20), nullable=False),
        Column("related_dish", String(120), nullable=False),
        Column("status", String(20), nullable=False),
        Column("admin_response", String(1000), nullable=False),
        Column("responded_by", Integer, nullable=True),
        Column("responded_at", DateTime(timezone=True), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_food_requests_mess_id", "food_requests", ["mess_id"])
    op.create_index("ix_food_requests_user_id", "food_requests", ["user_id"])
    op.create_index("ix_food_requests_status", "food_requests", ["status"])

    op.create_table(
        "request_votes",
        Column("id", Integer, primary_key=True),
        Column("request_id", Integer, ForeignKey("food_requests.id", ondelete="CASCADE"), nullable=False),
        Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("request_id", "user_id"),
    )
    op.create_index("ix_request_votes_request_id", "request_votes", ["request_id"])
    op.create_index("ix_request_votes_user_id", "request_votes", ["user_id"])

    op.create_table(
        "ai_reports",
        Column("id", Integer, primary_key=True),
        Column("mess_id", Integer, nullable=False, server_default="1"),
        Column("period_start", Date, nullable=False),
        Column("period_end", Date, nullable=False),
        Column("summary", Text, nullable=False),
        Column("positives", JSON, nullable=False),
        Column("complaints", JSON, nullable=False),
        Column("quality_issues", JSON, nullable=False),
        Column("requested_changes", JSON, nullable=False),
        Column("menu_suggestions", JSON, nullable=False),
        Column("stats_snapshot", JSON, nullable=False),
        Column("generated_by", Integer, ForeignKey("users.id"), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_reports_mess_id", "ai_reports", ["mess_id"])


def downgrade():
    op.drop_index("ix_ai_reports_mess_id", table_name="ai_reports")
    op.drop_table("ai_reports")
    op.drop_index("ix_request_votes_user_id", table_name="request_votes")
    op.drop_index("ix_request_votes_request_id", table_name="request_votes")
    op.drop_table("request_votes")
    op.drop_index("ix_food_requests_status", table_name="food_requests")
    op.drop_index("ix_food_requests_user_id", table_name="food_requests")
    op.drop_index("ix_food_requests_mess_id", table_name="food_requests")
    op.drop_table("food_requests")
    op.drop_index("ix_menu_plans_week_start", table_name="menu_plans")
    op.drop_index("ix_menu_plans_mess_id", table_name="menu_plans")
    op.drop_table("menu_plans")
    op.drop_index("ix_uploaded_menus_valid_to", table_name="uploaded_menus")
    op.drop_index("ix_uploaded_menus_valid_from", table_name="uploaded_menus")
    op.drop_index("ix_uploaded_menus_mess_id", table_name="uploaded_menus")
    op.drop_table("uploaded_menus")
    op.drop_index("ix_dishes_mess_id", table_name="dishes")
    op.drop_column("dishes", "mess_id")
    op.drop_index("ix_notices_mess_id", table_name="notices")
    op.drop_column("notices", "category")
    op.drop_column("notices", "title")
    op.drop_column("notices", "mess_id")
    op.drop_column("feedback", "updated_at")
    op.drop_column("feedback", "tags")
    op.drop_column("feedback", "quantity_rating")
    op.drop_column("feedback", "quality_rating")
    op.drop_column("feedback", "taste_rating")
    op.drop_index("ix_menus_mess_id", table_name="menus")
    op.drop_column("menus", "mess_id")
    op.drop_index("ix_users_mess_id", table_name="users")
    op.drop_column("users", "mess_id")
    op.drop_table("messes")
