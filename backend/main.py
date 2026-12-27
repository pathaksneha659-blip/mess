import os, secrets, datetime as dt, hashlib, smtplib
import logging
import hmac
from contextlib import asynccontextmanager
from email.message import EmailMessage
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
import json
import jwt, bcrypt
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Depends, HTTPException, Request, UploadFile, File, Form, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import StreamingResponse, Response, FileResponse
from pydantic import BaseModel, EmailStr, Field, ValidationError, field_validator
from sqlalchemy import select, delete, func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
import services as sv, agent, pdf_utils, analytics
from db import (
    Session, Mess, User, Menu, Feedback, Notice, PasswordResetToken, Dish,
    UploadedMenu, MenuPlan, FoodRequest, RequestVote, AIReport,
)


def configured_jwt_secret():
    secret = os.getenv("JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("JWT_SECRET must be configured with at least 32 bytes")
    return secret


SECRET = configured_jwt_secret()
logger = logging.getLogger(__name__)
DietaryTag = Literal["veg", "egg", "non-veg"]
RoleType = Literal["student", "editor", "admin", "owner"]
RequestCategory = Literal[
    "add_dish", "replace_dish", "preparation_taste", "quantity",
    "variety", "breakfast_snacks", "special_healthy",
]
RequestStatus = Literal["pending", "under_review", "accepted", "rejected", "implemented"]
TagText = Annotated[str, Field(min_length=1, max_length=60)]


def hash_pw(p): return bcrypt.hashpw(p.encode()[:72], bcrypt.gensalt()).decode()


@asynccontextmanager
async def lifespan(app):
    migration_config = Config(str(Path(__file__).resolve().parent / "alembic.ini"))
    command.upgrade(migration_config, "head")

    email, pw = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
    checkpointer, close_checkpointer = agent.create_checkpointer()
    app.state.checkpointer = checkpointer
    try:
        with Session() as s:
            if not s.get(Mess, 1):
                s.add(Mess(id=1, name="Main Hostel Mess", hostel_name="Hostel Block A"))
                s.commit()
            if email and pw and not s.scalar(select(User).where(User.email == email.lower())):
                s.add(User(name="Admin", email=email.lower(), password_hash=hash_pw(pw), role="admin", mess_id=1))
                s.commit()
        yield
    finally:
        close_checkpointer()


app = FastAPI(title="Hostel Mess Management & AI System", lifespan=lifespan)
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    try:
        with Session() as session:
            session.execute(select(1))
    except SQLAlchemyError as error:
        logger.error("Health check database query failed (%s)", type(error).__name__)
        raise HTTPException(503, "Database unavailable")
    return {"status": "ok"}


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)


class Register(Login):
    name: str = Field(min_length=1, max_length=80)


class MenuIn(BaseModel):
    date: dt.date
    meal_type: Literal["breakfast", "lunch", "snacks", "dinner"]
    menu_items: list[str] = Field(min_length=1, max_length=20)
    special_notes: str = Field("", max_length=300)


class WeeklyMenuPaste(BaseModel):
    text: str = Field(min_length=1, max_length=16000)


class WeeklyMenuCommit(WeeklyMenuPaste):
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved: Literal[True]


class FeedbackSummaryRequest(BaseModel):
    week_start: dt.date


class FeedbackIn(BaseModel):
    menu_id: int
    rating: int = Field(ge=1, le=5)
    taste_rating: int | None = Field(default=None, ge=1, le=5)
    quality_rating: int | None = Field(default=None, ge=1, le=5)
    quantity_rating: int | None = Field(default=None, ge=1, le=5)
    hygiene_rating: int | None = Field(default=None, ge=1, le=5)
    tags: list[TagText] = Field(default_factory=list, max_length=10)
    comment: str = Field("", max_length=500)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, entries):
        return list(dict.fromkeys(e.strip().lower() for e in entries if e.strip()))


class FeedbackUpdateIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    taste_rating: int | None = Field(default=None, ge=1, le=5)
    quality_rating: int | None = Field(default=None, ge=1, le=5)
    quantity_rating: int | None = Field(default=None, ge=1, le=5)
    hygiene_rating: int | None = Field(default=None, ge=1, le=5)
    tags: list[TagText] = Field(default_factory=list, max_length=10)
    comment: str = Field("", max_length=500)


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class PreferencesIn(BaseModel):
    dietary_preferences: list[DietaryTag] = Field(default_factory=list, max_length=3)
    allergies: list[TagText] = Field(default_factory=list, max_length=20)
    dislikes: list[TagText] = Field(default_factory=list, max_length=20)

    @field_validator("allergies", "dislikes")
    @classmethod
    def clean_entries(cls, entries):
        cleaned = [entry.strip() for entry in entries]
        if any(not entry for entry in cleaned):
            raise ValueError("Entries cannot be blank")
        return list(dict.fromkeys(cleaned))

    @field_validator("dietary_preferences")
    @classmethod
    def unique_preferences(cls, entries):
        return list(dict.fromkeys(entries))


class DishIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    dietary_tags: list[DietaryTag] = Field(default_factory=list, max_length=1)
    allergens: list[TagText] = Field(default_factory=list, max_length=20)
    allergens_verified: bool = False

    @field_validator("name")
    @classmethod
    def clean_name(cls, name):
        name = " ".join(name.split())
        if not name:
            raise ValueError("Dish name cannot be blank")
        return name

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, entries):
        cleaned = [" ".join(entry.casefold().split()) for entry in entries]
        if any(not entry for entry in cleaned):
            raise ValueError("Allergen entries cannot be blank")
        return list(dict.fromkeys(cleaned))


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=8, max_length=72)


class NoticeIn(BaseModel):
    title: str = Field("Menu Update", min_length=1, max_length=120)
    category: str = Field("general", min_length=1, max_length=30)
    message: str = Field(min_length=1, max_length=300)


class FoodRequestIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=1000)
    category: RequestCategory = "add_dish"
    related_meal_type: Literal["", "breakfast", "lunch", "snacks", "dinner"] = ""
    related_dish: str = Field("", max_length=120)

    @field_validator("title")
    @classmethod
    def clean_title(cls, title):
        title = " ".join(title.split())
        if len(title) < 3:
            raise ValueError("Title must contain at least 3 non-space characters")
        return title


class FoodRequestAdminUpdate(BaseModel):
    status: RequestStatus
    admin_response: str = Field("", max_length=1000)


class PdfEntriesUpdateIn(BaseModel):
    entries: list[MenuIn] = Field(max_length=140)


class PdfPublishIn(BaseModel):
    overwrite_existing: bool = False


class MenuPlanIn(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    week_start: dt.date
    entries: list[MenuIn] = Field(default_factory=list, max_length=40)
    notes: str = Field("", max_length=500)


class MenuPlanGenerateIn(BaseModel):
    week_start: dt.date


class MenuPlanPublishIn(BaseModel):
    approved: Literal[True]
    overwrite_future: bool = False


class AIAnalyzeIn(BaseModel):
    period_start: dt.date
    period_end: dt.date


class RoleAssignIn(BaseModel):
    role: RoleType


class MessUpdateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    hostel_name: str = Field(min_length=2, max_length=120)


def current_user(c: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    try:
        uid = int(jwt.decode(c.credentials, SECRET, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Please log in again")
    with Session() as s:
        user = s.get(User, uid)
    if not user:
        raise HTTPException(401, "Please log in again")
    return user


def editor_or_above(u: User = Depends(current_user)):
    if u.role not in ("editor", "admin", "owner"):
        raise HTTPException(403, "Editors or admins only")
    return u


def admin(u: User = Depends(current_user)):
    if u.role not in ("admin", "owner"):
        raise HTTPException(403, "Admins only")
    return u


def owner_only(u: User = Depends(current_user)):
    if u.role != "owner":
        raise HTTPException(403, "Mess owners only")
    return u


def token(u):
    t = jwt.encode({"sub": str(u.id), "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=12)}, SECRET, "HS256")
    return {"token": t, "id": u.id, "name": u.name, "role": u.role, "mess_id": u.mess_id}


@app.post("/auth/register", status_code=201)
@limiter.limit("10/hour")
def register(request: Request, d: Register):
    with Session() as s:
        u = User(name=d.name, email=d.email.lower(), password_hash=hash_pw(d.password), role="student", mess_id=1)
        s.add(u)
        try:
            s.commit()
        except IntegrityError:
            raise HTTPException(409, "Email already registered")
    return token(u)


@app.post("/auth/login")
@limiter.limit("5/minute")
def login(request: Request, d: Login):
    with Session() as s:
        u = s.scalar(select(User).where(User.email == d.email.lower()))
    if not u or not bcrypt.checkpw(d.password.encode()[:72], u.password_hash.encode()):
        raise HTTPException(401, "Wrong email or password")
    return token(u)


@app.get("/auth/me")
def me(u: User = Depends(current_user)):
    with Session() as s:
        mess = s.get(Mess, u.mess_id)
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "mess_id": u.mess_id,
        "mess": {"id": mess.id, "name": mess.name, "hostel_name": mess.hostel_name} if mess else None,
    }


def send_password_reset_email(email, reset_token):
    host = os.getenv("SMTP_HOST")
    if not host:
        raise RuntimeError("SMTP_HOST must be configured to send password reset emails")
    port = int(os.getenv("SMTP_PORT", "587"))
    link = f"{os.getenv('FRONTEND_URL', 'http://localhost:5173').rstrip('/')}/?reset_token={quote(reset_token)}"
    message = EmailMessage()
    message["Subject"] = "Reset your Hostel Mess Agent password"
    message["From"] = os.getenv("SMTP_FROM", "no-reply@localhost")
    message["To"] = email
    message.set_content(f"Use this link within 30 minutes to reset your password:\n\n{link}\n")
    username, password = os.getenv("SMTP_USERNAME"), os.getenv("SMTP_PASSWORD")
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=10) as server:
            if username:
                server.login(username, password or "")
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            if username:
                server.login(username, password or "")
            server.send_message(message)


@app.post("/auth/password-reset/request")
@limiter.limit("3/hour")
def request_password_reset(request: Request, d: PasswordResetRequest):
    with Session() as s:
        user = s.scalar(select(User).where(User.email == d.email.lower()))
        if not user:
            return {"message": "If the account exists, a reset link will be sent."}
        reset_token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(reset_token.encode()).hexdigest()
        s.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
        s.add(PasswordResetToken(
            user_id=user.id,
            token_hash=digest,
            expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=30),
        ))
        s.commit()
        email = user.email
    try:
        send_password_reset_email(email, reset_token)
    except (OSError, smtplib.SMTPException, RuntimeError):
        with Session() as s:
            s.execute(delete(PasswordResetToken).where(PasswordResetToken.token_hash == digest))
            s.commit()
        logger.exception("Password reset email delivery failed")
    return {"message": "If the account exists, a reset link will be sent."}


@app.post("/auth/password-reset/confirm")
def confirm_password_reset(d: PasswordResetConfirm):
    digest = hashlib.sha256(d.token.encode()).hexdigest()
    with Session() as s:
        reset = s.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == digest))
        if not reset:
            raise HTTPException(400, "Reset link is invalid or expired")
        expires_at = reset.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=dt.timezone.utc)
        if expires_at <= dt.datetime.now(dt.timezone.utc):
            s.delete(reset)
            s.commit()
            raise HTTPException(400, "Reset link is invalid or expired")
        user = s.get(User, reset.user_id)
        if not user:
            raise HTTPException(400, "Reset link is invalid or expired")
        user.password_hash = hash_pw(d.password)
        s.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
        s.commit()
    return {"message": "Password updated. You can now log in."}


@app.get("/menu/today")
def today_menu(): return sv.by_date(sv.today())


@app.get("/menu/week")
def week(): return sv.weekly()


@app.get("/menu/upcoming")
def upcoming_menus(days: int = Query(default=7, ge=1, le=31)):
    return sv.upcoming(days=days)


@app.get("/menu/history")
def menu_history(days: int = Query(default=30, ge=1, le=180)):
    return sv.history(days=days)


@app.get("/menu/next")
def upcoming(): return sv.next_meal()


@app.get("/menu/search")
def search(q: str): return sv.search(q)


@app.get("/menu/date/{day}")
def on_date(day: dt.date): return sv.by_date(day)


@app.get("/preferences")
def get_preferences(u: User = Depends(current_user)):
    return sv.preferences(u.id)


@app.put("/preferences")
def update_preferences(d: PreferencesIn, u: User = Depends(current_user)):
    return sv.save_preferences(u.id, d.model_dump())


@app.get("/notices")
def notices():
    with Session() as s:
        rows = s.scalars(select(Notice).order_by(Notice.id.desc()).limit(15)).all()
        return [
            {
                "id": n.id,
                "title": n.title,
                "category": n.category,
                "message": n.message,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in rows
        ]


@app.post("/admin/notices", status_code=201)
def create_notice(d: NoticeIn, u: User = Depends(editor_or_above)):
    with Session() as s:
        n = Notice(mess_id=u.mess_id, title=d.title, category=d.category, message=d.message)
        s.add(n)
        s.commit()
        return {
            "id": n.id,
            "title": n.title,
            "category": n.category,
            "message": n.message,
            "created_at": n.created_at.isoformat() if n.created_at else None,
        }


def save(d: MenuIn, menu_id=None, mess_id: int = 1):
    with Session() as s:
        m = s.get(Menu, menu_id) if menu_id else Menu(mess_id=mess_id)
        if not m or (menu_id and m.mess_id != mess_id):
            raise HTTPException(404, "Meal not found")
        if menu_id and m.date < sv.today():
            raise HTTPException(400, "Historical menus cannot be overwritten")
        for k, v in d.model_dump().items():
            setattr(m, k, v)
        s.add(m)
        s.add(Notice(
            mess_id=mess_id,
            title="Menu Update",
            category="menu",
            message=f"{d.meal_type.title()} on {d.date:%d %b} was {'updated' if menu_id else 'added'}",
        ))
        try:
            s.commit()
        except IntegrityError:
            raise HTTPException(409, "That meal already exists. Edit it instead.")
        return sv.view(m)


def parse_weekly_menu(text: str):
    entries, errors, seen = [], [], set()
    week_start = None
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = [field.strip() for field in line.split("|")]
        if len(fields) not in (3, 4):
            errors.append(f"Line {line_number}: use date | meal_type | dishes | optional notes.")
            continue
        dishes = [dish.strip() for dish in fields[2].split(",")]
        if any(not dish for dish in dishes):
            errors.append(f"Line {line_number}: dish names cannot be blank.")
            continue
        try:
            entry = MenuIn(
                date=fields[0],
                meal_type=fields[1].casefold(),
                menu_items=dishes,
                special_notes=fields[3] if len(fields) == 4 else "",
            )
        except ValidationError as error:
            errors.append(f"Line {line_number}: {error.errors()[0]['msg']}.")
            continue
        entry_week_start = entry.date - dt.timedelta(days=entry.date.weekday())
        if week_start is not None and entry_week_start != week_start:
            errors.append(f"Line {line_number}: all entries must be in the same Monday-to-Sunday week.")
            continue
        week_start = entry_week_start
        key = (entry.date, entry.meal_type)
        if key in seen:
            errors.append(f"Line {line_number}: this date and meal already appear in the paste.")
            continue
        seen.add(key)
        entries.append(entry)
    if not entries and not errors:
        errors.append("Paste at least one menu row.")
    return entries, errors


def weekly_menu_preview_hash(entries: list[MenuIn]):
    normalized = [entry.model_dump(mode="json") for entry in entries]
    content = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


@app.post("/admin/menu", status_code=201)
def create(d: MenuIn, u: User = Depends(editor_or_above)):
    return save(d, mess_id=u.mess_id)


@app.put("/admin/menu/{menu_id}")
def update(menu_id: int, d: MenuIn, u: User = Depends(editor_or_above)):
    return save(d, menu_id, mess_id=u.mess_id)


@app.post("/admin/menu/import/preview", dependencies=[Depends(editor_or_above)])
def preview_weekly_menu(d: WeeklyMenuPaste):
    entries, errors = parse_weekly_menu(d.text)
    preview_hash = weekly_menu_preview_hash(entries) if entries and not errors else None
    return {
        "entries": [entry.model_dump(mode="json") for entry in entries],
        "errors": errors,
        "preview_hash": preview_hash,
    }


@app.post("/admin/menu/import/commit")
def commit_weekly_menu(d: WeeklyMenuCommit, u: User = Depends(editor_or_above)):
    entries, errors = parse_weekly_menu(d.text)
    if errors or not entries:
        raise HTTPException(422, "; ".join(errors) or "No menu rows found.")
    expected_hash = weekly_menu_preview_hash(entries)
    if not hmac.compare_digest(expected_hash, d.preview_hash):
        raise HTTPException(409, "The pasted menu changed after preview. Preview it again before saving.")
    try:
        with Session.begin() as session:
            conflicts = [
                f"{entry.date} {entry.meal_type}"
                for entry in entries
                if session.scalar(select(Menu.id).where(
                    Menu.mess_id == u.mess_id, Menu.date == entry.date, Menu.meal_type == entry.meal_type
                ))
            ]
            if conflicts:
                raise HTTPException(409, f"These meals already exist: {', '.join(conflicts)}")
            menus = []
            for entry in entries:
                menu = Menu(mess_id=u.mess_id, **entry.model_dump())
                session.add(menu)
                session.add(Notice(
                    mess_id=u.mess_id,
                    title="Menu Added",
                    category="menu",
                    message=f"{entry.meal_type.title()} on {entry.date:%d %b} was added",
                ))
                menus.append(menu)
            session.flush()
            saved = [sv.view(menu) for menu in menus]
    except IntegrityError as error:
        raise HTTPException(409, "A meal already exists. Preview and resolve the conflict before saving.") from error
    return {"saved": saved}


@app.delete("/admin/menu/{menu_id}")
def remove(menu_id: int, u: User = Depends(admin)):
    with Session() as s:
        m = s.get(Menu, menu_id)
        if not m or m.mess_id != u.mess_id:
            raise HTTPException(404, "Meal not found")
        if m.date < sv.today():
            raise HTTPException(400, "Historical menus cannot be deleted")
        s.add(Notice(mess_id=u.mess_id, title="Menu Removed", category="menu", message=f"{m.meal_type.title()} on {m.date:%d %b} was removed"))
        s.execute(delete(Feedback).where(Feedback.menu_id == menu_id))
        s.delete(m)
        s.commit()
    return {"ok": True}


# --- PDF Menu Management ---

def _pdf_view(row: UploadedMenu, uploader_name: str = "Admin") -> dict:
    return {
        "id": row.id,
        "mess_id": row.mess_id,
        "title": row.title,
        "period_type": row.period_type,
        "valid_from": str(row.valid_from),
        "valid_to": str(row.valid_to),
        "file_name": row.file_name,
        "file_size": row.file_size,
        "uploaded_by": row.uploaded_by,
        "uploaded_by_name": uploader_name,
        "uploaded_at": row.uploaded_at.isoformat() if row.uploaded_at else None,
        "status": row.status,
        "is_active": row.is_active,
        "extracted_entries": row.extracted_entries or [],
    }


@app.post("/admin/menus/pdf", status_code=201)
async def upload_menu_pdf(
    title: str = Form(..., min_length=2, max_length=160),
    period_type: Literal["weekly", "monthly"] = Form("weekly"),
    valid_from: dt.date = Form(...),
    valid_to: dt.date = Form(...),
    file: UploadFile = File(...),
    u: User = Depends(editor_or_above),
):
    if valid_to < valid_from:
        raise HTTPException(422, "valid_to must be on or after valid_from")
    raw_bytes = await file.read()
    try:
        clean_name, stored_path, size, text = pdf_utils.validate_and_store_pdf(
            raw_bytes, file.filename or "menu.pdf", file.content_type
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    extracted = pdf_utils.extract_menu_entries(text, valid_from)
    with Session() as s:
        rec = UploadedMenu(
            mess_id=u.mess_id,
            title=title.strip(),
            period_type=period_type,
            valid_from=valid_from,
            valid_to=valid_to,
            file_name=clean_name,
            stored_path=stored_path,
            file_size=size,
            mime_type="application/pdf",
            uploaded_by=u.id,
            status="draft" if extracted else "published",
            is_active=True,
            extracted_entries=extracted,
        )
        s.add(rec)
        s.add(Notice(
            mess_id=u.mess_id,
            title="New Menu PDF",
            category="pdf",
            message=f"Uploaded {period_type} menu PDF '{rec.title}' ({valid_from} to {valid_to}).",
        ))
        s.commit()
        return _pdf_view(rec, u.name)


@app.put("/admin/menus/pdf/{pdf_id}")
async def replace_menu_pdf(
    pdf_id: int,
    file: UploadFile = File(...),
    title: str | None = Form(None),
    u: User = Depends(editor_or_above),
):
    raw_bytes = await file.read()
    try:
        clean_name, stored_path, size, text = pdf_utils.validate_and_store_pdf(
            raw_bytes, file.filename or "menu.pdf", file.content_type
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with Session() as s:
        rec = s.get(UploadedMenu, pdf_id)
        if not rec or rec.mess_id != u.mess_id:
            raise HTTPException(404, "Uploaded menu PDF not found")
        rec.file_name = clean_name
        rec.stored_path = stored_path
        rec.file_size = size
        rec.uploaded_by = u.id
        rec.uploaded_at = dt.datetime.now(dt.timezone.utc)
        if title and title.strip():
            rec.title = title.strip()[:160]
        rec.extracted_entries = pdf_utils.extract_menu_entries(text, rec.valid_from)
        s.add(Notice(
            mess_id=u.mess_id,
            title="Menu PDF Updated",
            category="pdf",
            message=f"Replaced menu PDF '{rec.title}'.",
        ))
        s.commit()
        return _pdf_view(rec, u.name)


@app.put("/admin/menus/pdf/{pdf_id}/entries")
def update_pdf_extracted_entries(pdf_id: int, d: PdfEntriesUpdateIn, u: User = Depends(editor_or_above)):
    with Session() as s:
        rec = s.get(UploadedMenu, pdf_id)
        if not rec or rec.mess_id != u.mess_id:
            raise HTTPException(404, "Uploaded menu PDF not found")
        rec.extracted_entries = [e.model_dump(mode="json") for e in d.entries]
        s.commit()
        uploader = s.get(User, rec.uploaded_by)
        return _pdf_view(rec, uploader.name if uploader else "Admin")


@app.post("/admin/menus/pdf/{pdf_id}/publish")
def publish_pdf_entries(pdf_id: int, d: PdfPublishIn, u: User = Depends(editor_or_above)):
    today_date = sv.today()
    with Session() as s:
        rec = s.get(UploadedMenu, pdf_id)
        if not rec or rec.mess_id != u.mess_id:
            raise HTTPException(404, "Uploaded menu PDF not found")
        entries = rec.extracted_entries or []
        saved_count = 0
        skipped_historical = 0
        skipped_existing = 0
        for raw in entries:
            entry_date = dt.date.fromisoformat(raw["date"])
            if entry_date < today_date:
                skipped_historical += 1
                continue
            existing = s.scalar(select(Menu).where(
                Menu.mess_id == u.mess_id, Menu.date == entry_date, Menu.meal_type == raw["meal_type"]
            ))
            if existing:
                if d.overwrite_existing:
                    existing.menu_items = raw["menu_items"]
                    existing.special_notes = raw.get("special_notes", "")
                    saved_count += 1
                else:
                    skipped_existing += 1
            else:
                s.add(Menu(
                    mess_id=u.mess_id,
                    date=entry_date,
                    meal_type=raw["meal_type"],
                    menu_items=raw["menu_items"],
                    special_notes=raw.get("special_notes", ""),
                ))
                saved_count += 1
        rec.status = "published"
        s.add(Notice(
            mess_id=u.mess_id,
            title="Menu Published",
            category="menu",
            message=f"Published {saved_count} meals from '{rec.title}'.",
        ))
        s.commit()
        return {
            "saved_count": saved_count,
            "skipped_historical": skipped_historical,
            "skipped_existing": skipped_existing,
            "pdf": _pdf_view(rec, u.name),
        }


@app.get("/menus/pdfs")
def list_menu_pdfs(u: User = Depends(current_user)):
    with Session() as s:
        rows = s.execute(
            select(UploadedMenu, User.name)
            .join(User, UploadedMenu.uploaded_by == User.id)
            .where(UploadedMenu.mess_id == u.mess_id)
            .order_by(UploadedMenu.valid_from.desc(), UploadedMenu.uploaded_at.desc())
        ).all()
    return [_pdf_view(rec, uname) for rec, uname in rows]


@app.get("/menus/pdfs/{pdf_id}/download")
def download_menu_pdf(pdf_id: int, inline: bool = False, u: User = Depends(current_user)):
    with Session() as s:
        rec = s.get(UploadedMenu, pdf_id)
        if not rec or rec.mess_id != u.mess_id:
            raise HTTPException(404, "Menu PDF not found")
    try:
        path = pdf_utils.safe_pdf_path(rec.stored_path)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(404, str(exc))
    disposition = "inline" if inline else "attachment"
    ascii_name = rec.file_name.encode("ascii", "ignore").decode("ascii").strip() or "mess-menu.pdf"
    if not ascii_name.lower().endswith(".pdf"):
        ascii_name = "mess-menu.pdf"
    utf8_name = quote(rec.file_name)
    return FileResponse(
        path=str(path),
        media_type="application/pdf",
        headers={"Content-Disposition": f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}"},
    )


# --- Feedback ---

@app.get("/feedback/tags")
def feedback_tags():
    return sv.FEEDBACK_TAGS


@app.post("/feedback", status_code=201)
def feedback(d: FeedbackIn, u: User = Depends(current_user)):
    try:
        msg = sv.add_feedback(
            u.id,
            d.menu_id,
            d.rating,
            d.comment,
            taste_rating=d.taste_rating,
            quality_rating=d.quality_rating,
            quantity_rating=d.quantity_rating,
            hygiene_rating=d.hygiene_rating,
            tags=d.tags,
            mess_id=u.mess_id,
        )
        return {"message": msg}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/feedback/{feedback_id}")
def edit_feedback(feedback_id: int, d: FeedbackUpdateIn, u: User = Depends(current_user)):
    try:
        return sv.update_feedback(
            u.id,
            feedback_id,
            d.rating,
            d.comment,
            taste_rating=d.taste_rating,
            quality_rating=d.quality_rating,
            quantity_rating=d.quantity_rating,
            hygiene_rating=d.hygiene_rating,
            tags=d.tags,
        )
    except LookupError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/feedback/my")
def my_feedback(u: User = Depends(current_user)):
    return sv.my_feedback(u.id)


@app.get("/admin/feedback")
def all_feedback(u: User = Depends(admin)):
    with Session() as s:
        rows = s.execute(
            select(Feedback, User, Menu)
            .join(User)
            .join(Menu)
            .where(Menu.mess_id == u.mess_id)
            .order_by(Feedback.created_at.desc())
            .limit(100)
        )
        return [
            {
                "id": f.id,
                "student": u_row.name,
                "meal": f"{m.meal_type}, {m.date}",
                "rating": f.rating,
                "taste_rating": f.taste_rating,
                "quality_rating": f.quality_rating,
                "quantity_rating": f.quantity_rating,
                "hygiene_rating": f.hygiene_rating,
                "tags": f.tags or [],
                "comment": f.comment,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f, u_row, m in rows
        ]


def monday_of(day: dt.date):
    return day - dt.timedelta(days=day.weekday())


@app.get("/admin/feedback/summary")
def feedback_summary(week_start: dt.date | None = None, u: User = Depends(admin)):
    start = monday_of(week_start or sv.today())
    if week_start is not None and start != week_start:
        raise HTTPException(422, "week_start must be a Monday")
    return {
        "week_start": str(start),
        "week_end": str(start + dt.timedelta(days=6)),
        "rows": sv.feedback_summary(start, mess_id=u.mess_id),
    }


@app.post("/admin/feedback/summary/explanation")
def explain_feedback_summary(d: FeedbackSummaryRequest, u: User = Depends(admin)):
    if monday_of(d.week_start) != d.week_start:
        raise HTTPException(422, "week_start must be a Monday")
    rows = sv.feedback_summary(d.week_start, mess_id=u.mess_id)
    return {
        "week_start": str(d.week_start),
        "explanation": agent.explain_feedback_summary(rows),
    }


# --- Food Requests & Suggestions ---

def _request_view(req: FoodRequest, author_name: str, votes: int, voted_by_me: bool, viewer_id: int) -> dict:
    return {
        "id": req.id,
        "title": req.title,
        "description": req.description,
        "category": req.category,
        "related_meal_type": req.related_meal_type,
        "related_dish": req.related_dish,
        "status": req.status,
        "admin_response": req.admin_response,
        "responded_at": req.responded_at.isoformat() if req.responded_at else None,
        "created_at": req.created_at.isoformat() if req.created_at else None,
        "author_name": author_name,
        "is_mine": req.user_id == viewer_id,
        "votes_count": votes,
        "voted_by_me": voted_by_me,
    }


@app.get("/requests")
def list_food_requests(
    status: RequestStatus | None = None,
    category: RequestCategory | None = None,
    mine: bool = False,
    u: User = Depends(current_user),
):
    with Session() as s:
        stmt = (
            select(FoodRequest, User.name, func.count(RequestVote.id).label("votes"))
            .join(User, FoodRequest.user_id == User.id)
            .outerjoin(RequestVote, RequestVote.request_id == FoodRequest.id)
            .where(FoodRequest.mess_id == u.mess_id)
        )
        if status:
            stmt = stmt.where(FoodRequest.status == status)
        if category:
            stmt = stmt.where(FoodRequest.category == category)
        if mine:
            stmt = stmt.where(FoodRequest.user_id == u.id)
        rows = s.execute(
            stmt.group_by(FoodRequest.id, User.name)
            .order_by(func.count(RequestVote.id).desc(), FoodRequest.created_at.desc())
        ).all()
        my_votes = set(s.scalars(select(RequestVote.request_id).where(RequestVote.user_id == u.id)).all())
    return [_request_view(req, uname, int(votes or 0), req.id in my_votes, u.id) for req, uname, votes in rows]


@app.post("/requests", status_code=201)
def create_food_request(d: FoodRequestIn, u: User = Depends(current_user)):
    with Session() as s:
        s.scalar(select(Mess.id).where(Mess.id == u.mess_id).with_for_update())
        existing_titles = s.scalars(
            select(FoodRequest.title).where(FoodRequest.mess_id == u.mess_id)
        ).all()
        title_key = " ".join(d.title.casefold().split())
        if any(" ".join(title.casefold().split()) == title_key for title in existing_titles):
            raise HTTPException(409, "A request with this title already exists; support it instead.")
        req = FoodRequest(
            mess_id=u.mess_id,
            user_id=u.id,
            title=d.title.strip(),
            description=d.description.strip(),
            category=d.category,
            related_meal_type=d.related_meal_type,
            related_dish=d.related_dish.strip(),
            status="pending",
        )
        s.add(req)
        s.flush()
        s.add(RequestVote(request_id=req.id, user_id=u.id))
        s.commit()
        return _request_view(req, u.name, 1, True, u.id)


@app.post("/requests/{request_id}/vote")
def toggle_request_vote(request_id: int, u: User = Depends(current_user)):
    with Session() as s:
        req = s.get(FoodRequest, request_id)
        if not req or req.mess_id != u.mess_id:
            raise HTTPException(404, "Request not found")
        existing = s.scalar(
            select(RequestVote).where(RequestVote.request_id == request_id, RequestVote.user_id == u.id)
        )
        if existing:
            s.delete(existing)
            voted = False
        else:
            s.add(RequestVote(request_id=request_id, user_id=u.id))
            voted = True
        s.commit()
        count = s.scalar(select(func.count(RequestVote.id)).where(RequestVote.request_id == request_id)) or 0
        return {"request_id": request_id, "voted_by_me": voted, "votes_count": int(count)}


@app.delete("/requests/{request_id}")
def withdraw_food_request(request_id: int, u: User = Depends(current_user)):
    with Session() as s:
        req = s.get(FoodRequest, request_id)
        if not req or req.mess_id != u.mess_id:
            raise HTTPException(404, "Request not found")
        if req.user_id != u.id and u.role not in ("admin", "owner"):
            raise HTTPException(403, "You can only withdraw your own request")
        if req.user_id == u.id and req.status in ("accepted", "implemented"):
            raise HTTPException(400, "Accepted or implemented requests cannot be withdrawn")
        s.delete(req)
        s.commit()
    return {"ok": True}


@app.patch("/admin/requests/{request_id}")
def respond_food_request(request_id: int, d: FoodRequestAdminUpdate, u: User = Depends(admin)):
    with Session() as s:
        req = s.get(FoodRequest, request_id)
        if not req or req.mess_id != u.mess_id:
            raise HTTPException(404, "Request not found")
        req.status = d.status
        req.admin_response = d.admin_response.strip()
        req.responded_by = u.id
        req.responded_at = dt.datetime.now(dt.timezone.utc)
        s.commit()
        author = s.get(User, req.user_id)
        votes = s.scalar(select(func.count(RequestVote.id)).where(RequestVote.request_id == req.id)) or 0
        voted = bool(s.scalar(select(RequestVote.id).where(RequestVote.request_id == req.id, RequestVote.user_id == u.id)))
        return _request_view(req, author.name if author else "Student", int(votes), voted, u.id)


# --- Analytics & Reports ---

@app.get("/admin/analytics")
def get_analytics(
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    meal_type: str | None = None,
    dish: str | None = None,
    min_rating: int | None = Query(default=None, ge=1, le=5),
    max_rating: int | None = Query(default=None, ge=1, le=5),
    u: User = Depends(admin),
):
    return analytics.compute_analytics(
        mess_id=u.mess_id,
        start_date=start_date,
        end_date=end_date,
        meal_type=meal_type,
        dish=dish,
        min_rating=min_rating,
        max_rating=max_rating,
    )


@app.get("/admin/analytics/export")
def export_analytics_report(
    format: Literal["csv", "pdf"] = "csv",
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    meal_type: str | None = None,
    dish: str | None = None,
    min_rating: int | None = Query(default=None, ge=1, le=5),
    max_rating: int | None = Query(default=None, ge=1, le=5),
    u: User = Depends(admin),
):
    data = analytics.compute_analytics(
        mess_id=u.mess_id,
        start_date=start_date,
        end_date=end_date,
        meal_type=meal_type,
        dish=dish,
        min_rating=min_rating,
        max_rating=max_rating,
    )
    if format == "csv":
        csv_text = analytics.export_csv(data)
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="mess-feedback-report.csv"'},
        )
    pdf_bytes = analytics.export_pdf(data)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="mess-feedback-report.pdf"'},
    )


# --- AI Feedback Analysis ---

@app.post("/admin/ai/analyze", status_code=201)
def run_ai_analysis(d: AIAnalyzeIn, u: User = Depends(admin)):
    if d.period_end < d.period_start:
        raise HTTPException(422, "period_end must be on or after period_start")
    data = analytics.compute_analytics(mess_id=u.mess_id, start_date=d.period_start, end_date=d.period_end)
    report_dict = agent.generate_ai_feedback_report(data, str(d.period_start), str(d.period_end))
    with Session() as s:
        rec = AIReport(
            mess_id=u.mess_id,
            period_start=d.period_start,
            period_end=d.period_end,
            summary=report_dict["summary"],
            positives=report_dict["positives"],
            complaints=report_dict["complaints"],
            quality_issues=report_dict["quality_issues"],
            requested_changes=report_dict["requested_changes"],
            menu_suggestions=report_dict["menu_suggestions"],
            sentiment_breakdown=report_dict["sentiment_breakdown"],
            complaint_clusters=report_dict["complaint_clusters"],
            source_feedback_ids=report_dict["source_feedback_ids"],
            insufficient_data=report_dict["insufficient_data"],
            stats_snapshot={
                **data["overall"],
                "sentiment_breakdown": report_dict["sentiment_breakdown"],
                "complaint_clusters": report_dict["complaint_clusters"],
                "weekly_trends": data["by_week"],
                "monthly_trends": data["by_month"],
            },
            generated_by=u.id,
        )
        s.add(rec)
        s.commit()
        return {
            "id": rec.id,
            "period_start": str(rec.period_start),
            "period_end": str(rec.period_end),
            "summary": rec.summary,
            "positives": rec.positives,
            "complaints": rec.complaints,
            "quality_issues": rec.quality_issues,
            "requested_changes": rec.requested_changes,
            "menu_suggestions": rec.menu_suggestions,
            "sentiment_breakdown": rec.sentiment_breakdown,
            "complaint_clusters": rec.complaint_clusters,
            "insufficient_data": rec.insufficient_data,
            "evidence": rec.stats_snapshot,
            "stats_snapshot": rec.stats_snapshot,
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
        }


@app.get("/admin/ai/reports")
def list_ai_reports(u: User = Depends(admin)):
    with Session() as s:
        rows = s.scalars(
            select(AIReport).where(AIReport.mess_id == u.mess_id).order_by(AIReport.created_at.desc()).limit(20)
        ).all()
    return [
        {
            "id": r.id,
            "period_start": str(r.period_start),
            "period_end": str(r.period_end),
            "summary": r.summary,
            "positives": r.positives,
            "complaints": r.complaints,
            "quality_issues": r.quality_issues,
            "requested_changes": r.requested_changes,
            "menu_suggestions": r.menu_suggestions,
            "sentiment_breakdown": r.sentiment_breakdown,
            "complaint_clusters": r.complaint_clusters,
            "insufficient_data": r.insufficient_data,
            "evidence": r.stats_snapshot,
            "stats_snapshot": r.stats_snapshot,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


# --- Weekly Menu Planning (Draft -> Preview -> Compare -> Publish) ---

def _plan_view(plan: MenuPlan) -> dict:
    return {
        "id": plan.id,
        "mess_id": plan.mess_id,
        "title": plan.title,
        "week_start": str(plan.week_start),
        "status": plan.status,
        "entries": plan.entries or [],
        "notes": plan.notes,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
        "published_at": plan.published_at.isoformat() if plan.published_at else None,
    }


@app.get("/admin/menu-plans")
def list_menu_plans(u: User = Depends(editor_or_above)):
    with Session() as s:
        rows = s.scalars(
            select(MenuPlan).where(MenuPlan.mess_id == u.mess_id).order_by(MenuPlan.week_start.desc(), MenuPlan.id.desc())
        ).all()
    return [_plan_view(p) for p in rows]


@app.post("/admin/menu-plans/generate", status_code=201)
def generate_menu_plan(d: MenuPlanGenerateIn, u: User = Depends(editor_or_above)):
    if d.week_start.weekday() != 0:
        raise HTTPException(422, "week_start must be a Monday")
    try:
        entries, notes = analytics.generate_weekly_menu_entries(u.mess_id, d.week_start)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    with Session() as s:
        plan = MenuPlan(
            mess_id=u.mess_id,
            title=f"Recommended Menu for week of {d.week_start}",
            week_start=d.week_start,
            status="draft",
            entries=entries,
            notes=notes,
            created_by=u.id,
        )
        s.add(plan)
        s.commit()
        return _plan_view(plan)


@app.post("/admin/menu-plans", status_code=201)
def create_menu_plan(d: MenuPlanIn, u: User = Depends(editor_or_above)):
    with Session() as s:
        plan = MenuPlan(
            mess_id=u.mess_id,
            title=d.title.strip(),
            week_start=monday_of(d.week_start),
            status="draft",
            entries=[e.model_dump(mode="json") for e in d.entries],
            notes=d.notes.strip(),
            created_by=u.id,
        )
        s.add(plan)
        s.commit()
        return _plan_view(plan)


@app.put("/admin/menu-plans/{plan_id}")
def update_menu_plan(plan_id: int, d: MenuPlanIn, u: User = Depends(editor_or_above)):
    with Session() as s:
        plan = s.get(MenuPlan, plan_id)
        if not plan or plan.mess_id != u.mess_id:
            raise HTTPException(404, "Menu plan not found")
        if plan.status == "published":
            raise HTTPException(400, "Published plans cannot be edited; create a new draft")
        plan.title = d.title.strip()
        plan.week_start = monday_of(d.week_start)
        plan.entries = [e.model_dump(mode="json") for e in d.entries]
        plan.notes = d.notes.strip()
        plan.updated_at = dt.datetime.now(dt.timezone.utc)
        s.commit()
        return _plan_view(plan)


@app.get("/admin/menu-plans/{plan_id}/compare")
def compare_menu_plan(plan_id: int, u: User = Depends(editor_or_above)):
    with Session() as s:
        plan = s.get(MenuPlan, plan_id)
        if not plan or plan.mess_id != u.mess_id:
            raise HTTPException(404, "Menu plan not found")
    return analytics.compare_plan_with_history(u.mess_id, plan.week_start, plan.entries or [])


@app.post("/admin/menu-plans/{plan_id}/publish")
def publish_menu_plan(plan_id: int, d: MenuPlanPublishIn, u: User = Depends(admin)):
    today_date = sv.today()
    with Session() as s:
        plan = s.get(MenuPlan, plan_id)
        if not plan or plan.mess_id != u.mess_id:
            raise HTTPException(404, "Menu plan not found")
        if plan.status == "published":
            raise HTTPException(400, "Plan is already published")
        entries = plan.entries or []
        if not entries:
            raise HTTPException(422, "Cannot publish an empty menu plan")
        saved_count = 0
        for raw in entries:
            entry_date = dt.date.fromisoformat(raw["date"])
            if entry_date < today_date:
                continue
            existing = s.scalar(select(Menu).where(
                Menu.mess_id == u.mess_id, Menu.date == entry_date, Menu.meal_type == raw["meal_type"]
            ))
            if existing:
                if d.overwrite_future:
                    existing.menu_items = raw["menu_items"]
                    existing.special_notes = raw.get("special_notes", "")
                    saved_count += 1
            else:
                s.add(Menu(
                    mess_id=u.mess_id,
                    date=entry_date,
                    meal_type=raw["meal_type"],
                    menu_items=raw["menu_items"],
                    special_notes=raw.get("special_notes", ""),
                ))
                saved_count += 1
        plan.status = "published"
        plan.published_at = dt.datetime.now(dt.timezone.utc)
        s.add(Notice(
            mess_id=u.mess_id,
            title="Weekly Menu Published",
            category="menu",
            message=f"Published menu plan '{plan.title}' ({saved_count} meals).",
        ))
        s.commit()
        return {"saved_count": saved_count, "plan": _plan_view(plan)}


# --- Dishes & Allergens ---

def save_dish(d: DishIn, dish_id=None, mess_id: int = 1):
    with Session() as s:
        dish = s.get(Dish, dish_id) if dish_id else Dish(mess_id=mess_id)
        if not dish or (dish_id and dish.mess_id != mess_id):
            raise HTTPException(404, "Dish not found")
        key = sv.dish_key(d.name)
        duplicate = s.scalar(select(Dish).where(Dish.mess_id == mess_id, Dish.name_key == key))
        if duplicate and duplicate.id != dish.id:
            raise HTTPException(409, "A dish with that name already exists")
        dish.name, dish.name_key = d.name, key
        dish.dietary_tags = list(dict.fromkeys(d.dietary_tags))
        dish.allergens = d.allergens
        dish.allergens_verified = d.allergens_verified
        s.add(dish)
        try:
            s.commit()
        except IntegrityError as e:
            raise HTTPException(409, "A dish with that name already exists") from e
        return sv.dish_view(dish)


@app.get("/admin/dishes")
def all_dishes(u: User = Depends(editor_or_above)):
    return sv.list_dishes(mess_id=u.mess_id)


@app.post("/admin/dishes", status_code=201)
def create_dish(d: DishIn, u: User = Depends(editor_or_above)):
    return save_dish(d, mess_id=u.mess_id)


@app.put("/admin/dishes/{dish_id}")
def update_dish(dish_id: int, d: DishIn, u: User = Depends(editor_or_above)):
    return save_dish(d, dish_id, mess_id=u.mess_id)


# --- Owner: Mess & Role Management ---

@app.get("/owner/users")
def list_mess_users(u: User = Depends(owner_only)):
    with Session() as s:
        users = s.scalars(select(User).where(User.mess_id == u.mess_id).order_by(User.id)).all()
    return [{"id": usr.id, "name": usr.name, "email": usr.email, "role": usr.role, "mess_id": usr.mess_id} for usr in users]


@app.put("/owner/users/{user_id}/role")
def assign_user_role(user_id: int, d: RoleAssignIn, u: User = Depends(owner_only)):
    if user_id == u.id and d.role != "owner":
        raise HTTPException(400, "Owner cannot demote themselves")
    with Session() as s:
        target = s.get(User, user_id)
        if not target or target.mess_id != u.mess_id:
            raise HTTPException(404, "User not found")
        target.role = d.role
        s.commit()
        return {"id": target.id, "name": target.name, "email": target.email, "role": target.role}


@app.get("/owner/mess")
def get_mess_settings(u: User = Depends(owner_only)):
    with Session() as s:
        m = s.get(Mess, u.mess_id)
        if not m:
            raise HTTPException(404, "Mess not found")
        return {"id": m.id, "name": m.name, "hostel_name": m.hostel_name}


@app.put("/owner/mess")
def update_mess_settings(d: MessUpdateIn, u: User = Depends(owner_only)):
    with Session() as s:
        m = s.get(Mess, u.mess_id)
        if not m:
            raise HTTPException(404, "Mess not found")
        m.name = d.name.strip()
        m.hostel_name = d.hostel_name.strip()
        s.commit()
        return {"id": m.id, "name": m.name, "hostel_name": m.hostel_name}


# --- AI Chat ---

@app.post("/chat")
@limiter.limit("20/minute")
def chat(request: Request, d: Chat, u: User = Depends(current_user)):
    try:
        return agent.ask(d.message, u.id, app.state.checkpointer)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/chat/history")
def chat_history(u: User = Depends(current_user)):
    return agent.history(u.id, app.state.checkpointer)


@app.post("/chat/stream")
@limiter.limit("20/minute")
def chat_stream(request: Request, d: Chat, u: User = Depends(current_user)):
    def events():
        for event in agent.stream_chat(d.message, u.id, app.state.checkpointer):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
