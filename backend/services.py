"""All menu logic. REST routes and agent tools both call these functions."""
import os, datetime as dt
from zoneinfo import ZoneInfo
from sqlalchemy import select, cast, String, func, true, distinct
from db import Session, Menu, Feedback, StudentPreference, Dish, engine

MEALS = {"breakfast": "09:30", "lunch": "14:30", "snacks": "18:00", "dinner": "21:30"}  # serving ends
FEEDBACK_TAGS = [
    "too spicy",
    "too oily",
    "cold food",
    "undercooked",
    "good taste",
    "insufficient quantity",
    "fresh & hygienic",
    "poor hygiene",
    "bland",
]


def feedback_edit_window_minutes() -> int:
    try:
        return max(0, int(os.getenv("FEEDBACK_EDIT_WINDOW_MINUTES", "120")))
    except ValueError:
        return 120


def clock(): return dt.datetime.now(ZoneInfo(os.getenv("APP_TZ", "Asia/Kolkata")))
def today(): return clock().date()
def view(m): return {"id": m.id, "mess_id": m.mess_id, "date": str(m.date), "day": m.date.strftime("%A"),
                     "meal_type": m.meal_type, "menu_items": m.menu_items, "special_notes": m.special_notes}


def menu_by_id(menu_id, mess_id: int | None = None):
    with Session() as s:
        m = s.get(Menu, menu_id)
        if not m or (mess_id is not None and m.mess_id != mess_id):
            return None
        return view(m)


def dish_key(name):
    return " ".join(name.casefold().split())


def dish_view(d):
    return {"id": d.id, "mess_id": d.mess_id, "name": d.name, "dietary_tags": d.dietary_tags,
            "allergens": d.allergens, "allergens_verified": d.allergens_verified}


def list_dishes(mess_id: int = 1):
    with Session() as s:
        rows = s.scalars(select(Dish).where(Dish.mess_id == mess_id).order_by(Dish.name_key)).all()
    return [dish_view(d) for d in rows]


def dish_dietary_info(name, mess_id: int = 1):
    with Session() as s:
        dish = s.scalar(select(Dish).where(Dish.mess_id == mess_id, Dish.name_key == dish_key(name)))
    if not dish:
        return {"dish": name, "dietary_tags": [], "allergens": None, "allergens_verified": False}
    return {
        "dish": dish.name,
        "dietary_tags": dish.dietary_tags,
        "allergens": dish.allergens if dish.allergens_verified else None,
        "allergens_verified": dish.allergens_verified,
    }


def preferences(user_id):
    with Session() as s:
        p = s.get(StudentPreference, user_id)
    if not p:
        return {"dietary_preferences": [], "allergies": [], "dislikes": []}
    return {"dietary_preferences": p.dietary_preferences, "allergies": p.allergies, "dislikes": p.dislikes}


def save_preferences(user_id, data):
    with Session() as s:
        p = s.get(StudentPreference, user_id)
        if not p:
            p = StudentPreference(user_id=user_id)
        p.dietary_preferences = list(dict.fromkeys(data["dietary_preferences"]))
        p.allergies = list(dict.fromkeys(" ".join(item.casefold().split()) for item in data["allergies"]))
        p.dislikes = list(dict.fromkeys(" ".join(item.casefold().split()) for item in data["dislikes"]))
        s.add(p)
        s.commit()
        return {"dietary_preferences": p.dietary_preferences, "allergies": p.allergies, "dislikes": p.dislikes}


def recommend(user_id, mess_id: int = 1):
    prefs = preferences(user_id)
    today_date = today()
    with Session() as s:
        menus = s.scalars(
            select(Menu).where(Menu.mess_id == mess_id, Menu.date.between(today_date, today_date + dt.timedelta(days=6)))
        ).all()
        dishes = s.scalars(select(Dish).where(Dish.mess_id == mess_id)).all()
    known_dishes = {dish_key(d.name): d for d in dishes}
    allowed = set(prefs["dietary_preferences"])
    if "non-veg" in allowed:
        allowed = {"veg", "egg", "non-veg"}
    elif "egg" in allowed:
        allowed.add("veg")
    allergies = prefs["allergies"]
    dislikes = prefs["dislikes"]
    recommendations, unverified, untagged = [], [], []
    for menu in sorted(menus, key=lambda m: (m.date, list(MEALS).index(m.meal_type))):
        for name in menu.menu_items:
            dish = known_dishes.get(dish_key(name))
            if any(dislike in dish_key(name) for dislike in dislikes):
                continue
            if allergies and (not dish or not dish.allergens_verified):
                unverified.append(name)
                continue
            if allowed and (not dish or not set(dish.dietary_tags).intersection(allowed)):
                untagged.append(name)
                continue
            allergen_tags = dish.allergens if dish and dish.allergens_verified else None
            normalized_allergens = [" ".join(tag.casefold().split()) for tag in allergen_tags or []]
            if any(
                allergy == tag or allergy in tag or tag in allergy
                for allergy in allergies for tag in normalized_allergens
            ):
                continue
            recommendations.append({
                "dish": name,
                "date": str(menu.date),
                "meal_type": menu.meal_type,
                "dietary_tags": dish.dietary_tags if dish else [],
                "allergens": allergen_tags,
                "allergens_verified": bool(dish and dish.allergens_verified),
            })
    message = ""
    if unverified:
        message = "Some menu dishes were omitted because their allergen information is not verified. Ask mess staff before eating them."
    return {
        "recommendations": recommendations,
        "allergen_info_unverified": bool(unverified),
        "dietary_tags_missing": bool(untagged),
        "message": message,
    }


def query(*where):
    with Session() as s:
        rows = s.scalars(select(Menu).where(*where)).all()
    return [view(m) for m in sorted(rows, key=lambda m: (m.date, list(MEALS).index(m.meal_type)))]


def by_date(day, mess_id: int = 1): return query(Menu.mess_id == mess_id, Menu.date == day)


def weekly(mess_id: int = 1):
    start = today() - dt.timedelta(days=today().weekday())
    return query(Menu.mess_id == mess_id, Menu.date.between(start, start + dt.timedelta(days=6)))


def upcoming(days: int = 7, mess_id: int = 1):
    start = today()
    return query(Menu.mess_id == mess_id, Menu.date.between(start, start + dt.timedelta(days=days - 1)))


def history(days: int = 30, mess_id: int = 1):
    end = today() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=days)
    with Session() as s:
        rows = s.scalars(select(Menu).where(Menu.mess_id == mess_id, Menu.date.between(start, end))).all()
    return [view(m) for m in sorted(rows, key=lambda m: (m.date, -list(MEALS).index(m.meal_type)), reverse=True)]


def search(dish, mess_id: int = 1):
    term = dish.strip()
    if not term: return []
    return query(Menu.mess_id == mess_id, Menu.date >= today(), cast(Menu.menu_items, String).icontains(term, autoescape=True))


def details(day, meal, mess_id: int = 1):
    return query(Menu.mess_id == mess_id, Menu.date == day, Menu.meal_type == meal.lower())


def next_meal(mess_id: int = 1):
    t = clock()
    for m in query(Menu.mess_id == mess_id, Menu.date.between(t.date(), t.date() + dt.timedelta(days=7))):
        if m["date"] > str(t.date()) or MEALS[m["meal_type"]] > t.strftime("%H:%M"):
            return m


def _can_edit_feedback(fb: Feedback) -> bool:
    created = fb.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=dt.timezone.utc)
    window = dt.timedelta(minutes=feedback_edit_window_minutes())
    return (dt.datetime.now(dt.timezone.utc) - created) <= window


def feedback_view(fb: Feedback, menu: Menu | None = None) -> dict:
    return {
        "id": fb.id,
        "menu_id": fb.menu_id,
        "date": str(menu.date) if menu else None,
        "meal_type": menu.meal_type if menu else None,
        "menu_items": menu.menu_items if menu else [],
        "rating": fb.rating,
        "taste_rating": fb.taste_rating,
        "quality_rating": fb.quality_rating,
        "quantity_rating": fb.quantity_rating,
        "hygiene_rating": fb.hygiene_rating,
        "tags": fb.tags or [],
        "comment": fb.comment,
        "created_at": fb.created_at.isoformat() if fb.created_at else None,
        "updated_at": fb.updated_at.isoformat() if fb.updated_at else None,
        "can_edit": _can_edit_feedback(fb),
    }


def add_feedback(
    user_id: int,
    menu_id: int,
    rating: int,
    comment: str = "",
    taste_rating: int | None = None,
    quality_rating: int | None = None,
    quantity_rating: int | None = None,
    hygiene_rating: int | None = None,
    tags: list[str] | None = None,
    mess_id: int = 1,
):
    if not 1 <= rating <= 5:
        raise ValueError("Rating must be from 1 to 5")
    for sub in (taste_rating, quality_rating, quantity_rating, hygiene_rating):
        if sub is not None and not 1 <= sub <= 5:
            raise ValueError("Sub-ratings must be from 1 to 5")
    with Session() as s:
        m = s.get(Menu, menu_id)
        if not m or m.mess_id != mess_id:
            raise ValueError("Meal not found")
        if m.date > today():
            raise ValueError("You can't rate a future meal")
        existing = s.scalar(select(Feedback).where(Feedback.user_id == user_id, Feedback.menu_id == menu_id))
        if existing:
            if not _can_edit_feedback(existing):
                raise ValueError("Feedback already submitted and the edit window has expired")
            f = existing
        else:
            f = Feedback(user_id=user_id, menu_id=menu_id)
            s.add(f)
        f.rating = rating
        f.taste_rating = taste_rating
        f.quality_rating = quality_rating
        f.quantity_rating = quantity_rating
        f.hygiene_rating = hygiene_rating
        f.tags = list(dict.fromkeys(tags or []))
        f.comment = (comment or "")[:500]
        f.updated_at = dt.datetime.now(dt.timezone.utc)
        s.commit()
    return "Feedback saved"


def update_feedback(
    user_id: int,
    feedback_id: int,
    rating: int,
    comment: str = "",
    taste_rating: int | None = None,
    quality_rating: int | None = None,
    quantity_rating: int | None = None,
    hygiene_rating: int | None = None,
    tags: list[str] | None = None,
):
    if not 1 <= rating <= 5:
        raise ValueError("Rating must be from 1 to 5")
    for sub in (taste_rating, quality_rating, quantity_rating, hygiene_rating):
        if sub is not None and not 1 <= sub <= 5:
            raise ValueError("Sub-ratings must be from 1 to 5")
    with Session() as s:
        f = s.get(Feedback, feedback_id)
        if not f:
            raise LookupError("Feedback not found")
        if f.user_id != user_id:
            raise PermissionError("You cannot modify another student's feedback")
        if not _can_edit_feedback(f):
            raise ValueError("Feedback edit window has expired")
        f.rating = rating
        f.taste_rating = taste_rating
        f.quality_rating = quality_rating
        f.quantity_rating = quantity_rating
        f.hygiene_rating = hygiene_rating
        f.tags = list(dict.fromkeys(tags or []))
        f.comment = (comment or "")[:500]
        f.updated_at = dt.datetime.now(dt.timezone.utc)
        s.commit()
        m = s.get(Menu, f.menu_id)
        return feedback_view(f, m)


def my_feedback(user_id: int):
    with Session() as s:
        rows = s.execute(
            select(Feedback, Menu)
            .join(Menu, Feedback.menu_id == Menu.id)
            .where(Feedback.user_id == user_id)
            .order_by(Menu.date.desc(), Feedback.created_at.desc())
        ).all()
    return [feedback_view(fb, menu) for fb, menu in rows]


def feedback_summary(week_start, mess_id: int = 1):
    if engine.dialect.name == "sqlite":
        menu_dishes = func.json_each(Menu.menu_items).table_valued(
            "key", "value"
        ).alias("menu_dishes")
        dish = menu_dishes.c.value
    elif engine.dialect.name == "postgresql":
        menu_dishes = func.json_array_elements_text(Menu.menu_items).table_valued(
            "dish"
        ).render_derived(name="menu_dishes")
        dish = menu_dishes.c.dish
    else:
        raise RuntimeError(f"Feedback summaries do not support database dialect {engine.dialect.name!r}")

    statement = (
        select(
            dish.label("dish"),
            func.count(distinct(Feedback.id)).label("ratings_count"),
            func.round(func.avg(Feedback.rating), 2).label("average_rating"),
        )
        .select_from(Feedback)
        .join(Menu, Feedback.menu_id == Menu.id)
        .join(menu_dishes, true())
        .where(Menu.mess_id == mess_id, Menu.date >= week_start, Menu.date < week_start + dt.timedelta(days=7))
        .group_by(dish)
        .order_by(dish)
    )
    with Session() as session:
        rows = session.execute(statement).all()
    return [
        {
            "dish": row.dish,
            "ratings_count": row.ratings_count,
            "average_rating": float(row.average_rating),
        }
        for row in rows
    ]
