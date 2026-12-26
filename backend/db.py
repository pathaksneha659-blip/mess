import os, datetime as dt
from sqlalchemy import (
    create_engine, String, JSON, ForeignKey, UniqueConstraint, CheckConstraint,
    Boolean, Integer, Float, Date, DateTime, Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

url = os.getenv("DATABASE_URL", "sqlite:///./mess.db")
for p in ("postgres://", "postgresql://"):
    if url.startswith(p):
        url = "postgresql+psycopg://" + url[len(p):]
engine = create_engine(url, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
now = lambda: dt.datetime.now(dt.timezone.utc)


class Base(DeclarativeBase):
    pass


class Mess(Base):
    __tablename__ = "messes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="Main Hostel Mess")
    hostel_name: Mapped[str] = mapped_column(String(120), default="Hostel Block A")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="student")
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=True)


class Menu(Base):
    __tablename__ = "menus"
    __table_args__ = (UniqueConstraint("date", "meal_type"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    date: Mapped[dt.date] = mapped_column(index=True)
    meal_type: Mapped[str] = mapped_column(String(10))
    menu_items: Mapped[list] = mapped_column(JSON)
    special_notes: Mapped[str] = mapped_column(String(300), default="")
    updated_at: Mapped[dt.datetime] = mapped_column(default=now, onupdate=now)


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (UniqueConstraint("user_id", "menu_id"), CheckConstraint("rating BETWEEN 1 AND 5"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    menu_id: Mapped[int] = mapped_column(ForeignKey("menus.id", ondelete="CASCADE"))
    rating: Mapped[int]
    taste_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quantity_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hygiene_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    comment: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[dt.datetime] = mapped_column(default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(default=now, onupdate=now)


class Notice(Base):
    __tablename__ = "notices"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    title: Mapped[str] = mapped_column(String(120), default="Menu Update")
    category: Mapped[str] = mapped_column(String(30), default="general")
    message: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[dt.datetime] = mapped_column(default=now)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[dt.datetime]


class StudentPreference(Base):
    __tablename__ = "student_preferences"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    dietary_preferences: Mapped[list] = mapped_column(JSON, default=list)
    allergies: Mapped[list] = mapped_column(JSON, default=list)
    dislikes: Mapped[list] = mapped_column(JSON, default=list)
    spicy_preference: Mapped[str] = mapped_column(String(20), default="")
    dietary_restrictions: Mapped[list] = mapped_column(JSON, default=list)


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120), unique=True)
    dietary_tags: Mapped[list] = mapped_column(JSON, default=list)
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    allergens_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    nutrition_calories: Mapped[float | None] = mapped_column(Float, nullable=True)
    nutrition_protein_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    nutrition_carbs_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    nutrition_fat_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    nutrition_is_estimate: Mapped[bool] = mapped_column(Boolean, default=True)
    nutrition_source: Mapped[str] = mapped_column(String(160), default="")


class UploadedMenu(Base):
    __tablename__ = "uploaded_menus"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    title: Mapped[str] = mapped_column(String(160))
    period_type: Mapped[str] = mapped_column(String(20), default="weekly")
    valid_from: Mapped[dt.date] = mapped_column(Date, index=True)
    valid_to: Mapped[dt.date] = mapped_column(Date, index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    file_size: Mapped[int] = mapped_column(Integer)
    mime_type: Mapped[str] = mapped_column(String(100), default="application/pdf")
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    status: Mapped[str] = mapped_column(String(20), default="published")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    extracted_entries: Mapped[list] = mapped_column(JSON, default=list)


class MenuPlan(Base):
    __tablename__ = "menu_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    title: Mapped[str] = mapped_column(String(160))
    week_start: Mapped[dt.date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    entries: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(String(500), default="")
    budget_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FoodRequest(Base):
    __tablename__ = "food_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(1000))
    category: Mapped[str] = mapped_column(String(40), default="add_dish")
    related_meal_type: Mapped[str] = mapped_column(String(20), default="")
    related_dish: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    admin_response: Mapped[str] = mapped_column(String(1000), default="")
    responded_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    responded_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class RequestVote(Base):
    __tablename__ = "request_votes"
    __table_args__ = (UniqueConstraint("request_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("food_requests.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class AIReport(Base):
    __tablename__ = "ai_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    period_start: Mapped[dt.date] = mapped_column(Date)
    period_end: Mapped[dt.date] = mapped_column(Date)
    summary: Mapped[str] = mapped_column(Text)
    positives: Mapped[list] = mapped_column(JSON, default=list)
    complaints: Mapped[list] = mapped_column(JSON, default=list)
    quality_issues: Mapped[list] = mapped_column(JSON, default=list)
    requested_changes: Mapped[list] = mapped_column(JSON, default=list)
    menu_suggestions: Mapped[list] = mapped_column(JSON, default=list)
    sentiment_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    complaint_clusters: Mapped[list] = mapped_column(JSON, default=list)
    source_feedback_ids: Mapped[list] = mapped_column(JSON, default=list)
    insufficient_data: Mapped[bool] = mapped_column(Boolean, default=False)
    stats_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    generated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "event_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(40), default="general")
    event_key: Mapped[str] = mapped_column(String(120))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    menu_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category: Mapped[str] = mapped_column(String(40), default="quality")
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(1000))
    related_meal_type: Mapped[str] = mapped_column(String(20), default="")
    related_dish: Mapped[str] = mapped_column(String(120), default="")
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    admin_response: Mapped[str] = mapped_column(String(1000), default="")
    responded_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    responded_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    ingredient_name: Mapped[str] = mapped_column(String(120))
    available_quantity: Mapped[float] = mapped_column(Float, default=0.0)
    unit: Mapped[str] = mapped_column(String(30), default="kg")
    min_threshold: Mapped[float] = mapped_column(Float, default=0.0)
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    purchase_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    quantity_consumed: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class WastageLog(Base):
    __tablename__ = "wastage_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    meal_type: Mapped[str] = mapped_column(String(20))
    food_prepared: Mapped[float] = mapped_column(Float)
    food_served: Mapped[float] = mapped_column(Float)
    food_wasted: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30), default="kg")
    notes: Mapped[str] = mapped_column(String(300), default="")
    logged_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)


class WeeklyBudget(Base):
    __tablename__ = "weekly_budgets"
    __table_args__ = (UniqueConstraint("mess_id", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    week_start: Mapped[dt.date] = mapped_column(Date, index=True)
    planned_budget: Mapped[float] = mapped_column(Float)
    actual_spent: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class InviteCode(Base):
    __tablename__ = "invite_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    mess_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    role: Mapped[str] = mapped_column(String(20), default="student")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    used_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
