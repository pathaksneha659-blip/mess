"""Feedback analytics, dish demand aggregation, menu comparison, and CSV/PDF export."""
import csv
import datetime as dt
import io
from collections import Counter, defaultdict
from sqlalchemy import select, func
from db import (
    Session, Menu, Feedback, FoodRequest, RequestVote,
    Dish, StudentPreference, User,
)
import pdf_utils

MEAL_ORDER = ["breakfast", "lunch", "snacks", "dinner"]


def _dish_key(name: str) -> str:
    return " ".join(name.casefold().split())


def _complaint_category(tag: str) -> str | None:
    value = tag.casefold()
    if value in {"good taste", "fresh & hygienic"}:
        return None
    if any(word in value for word in ("taste", "spicy", "bland", "flavor")):
        return "taste"
    if any(word in value for word in ("oily", "cold", "undercooked", "preparation")):
        return "preparation"
    if any(word in value for word in ("quantity", "portion", "serving")):
        return "quantity"
    if any(word in value for word in ("hygiene", "hygienic", "clean", "stale")):
        return "hygiene"
    return "other"


def compute_analytics(
    mess_id: int = 1,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    meal_type: str | None = None,
    dish: str | None = None,
    min_rating: int | None = None,
    max_rating: int | None = None,
) -> dict:
    with Session() as s:
        stmt = (
            select(Feedback, Menu)
            .join(Menu, Feedback.menu_id == Menu.id)
            .where(Menu.mess_id == mess_id)
        )
        if start_date:
            stmt = stmt.where(Menu.date >= start_date)
        if end_date:
            stmt = stmt.where(Menu.date <= end_date)
        if meal_type:
            stmt = stmt.where(Menu.meal_type == meal_type.lower())
        if min_rating is not None:
            stmt = stmt.where(Feedback.rating >= min_rating)
        if max_rating is not None:
            stmt = stmt.where(Feedback.rating <= max_rating)
        rows = s.execute(stmt.order_by(Menu.date.asc(), Feedback.created_at.desc())).all()

        req_rows = s.execute(
            select(FoodRequest, func.count(RequestVote.id).label("votes"))
            .outerjoin(RequestVote, RequestVote.request_id == FoodRequest.id)
            .where(FoodRequest.mess_id == mess_id)
            .group_by(FoodRequest.id)
            .order_by(func.count(RequestVote.id).desc(), FoodRequest.created_at.desc())
        ).all()

    dish_filter = _dish_key(dish) if dish and dish.strip() else ""
    filtered: list[tuple[Feedback, Menu]] = []
    for fb, menu in rows:
        if dish_filter:
            if not any(dish_filter in _dish_key(item) for item in (menu.menu_items or [])):
                continue
        filtered.append((fb, menu))

    total = len(filtered)
    def _avg(vals: list[int | None]) -> float | None:
        clean = [v for v in vals if v is not None]
        return round(sum(clean) / len(clean), 2) if clean else None

    def _rating_counts(feedback_rows: list[Feedback]) -> dict[str, int]:
        return {
            "overall": len(feedback_rows),
            "taste": sum(fb.taste_rating is not None for fb in feedback_rows),
            "quality": sum(fb.quality_rating is not None for fb in feedback_rows),
            "quantity": sum(fb.quantity_rating is not None for fb in feedback_rows),
            "hygiene": sum(fb.hygiene_rating is not None for fb in feedback_rows),
        }

    overall = {
        "total_feedback": total,
        "average_rating": _avg([fb.rating for fb, _ in filtered]),
        "average_taste": _avg([fb.taste_rating for fb, _ in filtered]),
        "average_quality": _avg([fb.quality_rating for fb, _ in filtered]),
        "average_quantity": _avg([fb.quantity_rating for fb, _ in filtered]),
        "average_hygiene": _avg([fb.hygiene_rating for fb, _ in filtered]),
        "rating_counts": _rating_counts([fb for fb, _ in filtered]),
    }

    by_date_map: dict[str, list[Feedback]] = defaultdict(list)
    by_week_map: dict[dt.date, list[Feedback]] = defaultdict(list)
    by_month_map: dict[tuple[int, int], list[Feedback]] = defaultdict(list)
    by_meal_map: dict[str, list[Feedback]] = defaultdict(list)
    dish_ratings: dict[str, dict] = {}
    meal_breakdown_map: dict[int, dict] = {}
    tag_counter: Counter[str] = Counter()
    comments_sample: list[dict] = []

    for fb, menu in filtered:
        d_str = str(menu.date)
        by_date_map[d_str].append(fb)
        by_week_map[menu.date - dt.timedelta(days=menu.date.weekday())].append(fb)
        by_month_map[(menu.date.year, menu.date.month)].append(fb)
        by_meal_map[menu.meal_type].append(fb)
        for tag in (fb.tags or []):
            tag_counter[tag] += 1
        if fb.comment and len(comments_sample) < 30:
            comments_sample.append({
                "date": d_str,
                "meal_type": menu.meal_type,
                "rating": fb.rating,
                "tags": fb.tags or [],
                "comment": fb.comment,
            })

        mb = meal_breakdown_map.setdefault(menu.id, {
            "menu_id": menu.id,
            "date": d_str,
            "meal_type": menu.meal_type,
            "menu_items": menu.menu_items,
            "ratings": [],
            "hygiene": [],
        })
        mb["ratings"].append(fb.rating)
        mb["hygiene"].append(fb.hygiene_rating)

        for item in (menu.menu_items or []):
            dk = _dish_key(item)
            if dk not in dish_ratings:
                dish_ratings[dk] = {
                    "dish": item, "ratings": [], "taste": [], "quality": [],
                    "quantity": [], "hygiene": [],
                }
            dish_ratings[dk]["ratings"].append(fb.rating)
            if fb.taste_rating is not None:
                dish_ratings[dk]["taste"].append(fb.taste_rating)
            if fb.quality_rating is not None:
                dish_ratings[dk]["quality"].append(fb.quality_rating)
            if fb.quantity_rating is not None:
                dish_ratings[dk]["quantity"].append(fb.quantity_rating)
            if fb.hygiene_rating is not None:
                dish_ratings[dk]["hygiene"].append(fb.hygiene_rating)

    by_date = [
        {
            "date": d,
            "count": len(fbs),
            "avg_rating": _avg([f.rating for f in fbs]),
            "avg_taste": _avg([f.taste_rating for f in fbs]),
            "avg_quality": _avg([f.quality_rating for f in fbs]),
            "avg_quantity": _avg([f.quantity_rating for f in fbs]),
            "avg_hygiene": _avg([f.hygiene_rating for f in fbs]),
            "rating_counts": _rating_counts(fbs),
        }
        for d, fbs in sorted(by_date_map.items())
    ]

    by_meal_type = [
        {
            "meal_type": mt,
            "count": len(by_meal_map[mt]),
            "avg_rating": _avg([f.rating for f in by_meal_map[mt]]),
            "avg_taste": _avg([f.taste_rating for f in by_meal_map[mt]]),
            "avg_quality": _avg([f.quality_rating for f in by_meal_map[mt]]),
            "avg_quantity": _avg([f.quantity_rating for f in by_meal_map[mt]]),
            "avg_hygiene": _avg([f.hygiene_rating for f in by_meal_map[mt]]),
            "rating_counts": _rating_counts(by_meal_map[mt]),
        }
        for mt in MEAL_ORDER
        if mt in by_meal_map
    ]

    def trend_row(period: str, feedback_rows: list[Feedback]) -> dict:
        return {
            "period": period,
            "count": len(feedback_rows),
            "average_rating": _avg([fb.rating for fb in feedback_rows]),
            "average_taste": _avg([fb.taste_rating for fb in feedback_rows]),
            "average_quality": _avg([fb.quality_rating for fb in feedback_rows]),
            "average_quantity": _avg([fb.quantity_rating for fb in feedback_rows]),
            "average_hygiene": _avg([fb.hygiene_rating for fb in feedback_rows]),
            "rating_counts": _rating_counts(feedback_rows),
        }

    weekly_trends = [
        trend_row(str(week_start), feedback_rows)
        for week_start, feedback_rows in sorted(by_week_map.items())
    ]
    monthly_trends = [
        trend_row(f"{year:04d}-{month:02d}", feedback_rows)
        for (year, month), feedback_rows in sorted(by_month_map.items())
    ]

    dish_stats = [
        {
            "dish": v["dish"],
            "ratings_count": len(v["ratings"]),
            "average_rating": round(sum(v["ratings"]) / len(v["ratings"]), 2),
            "average_taste": _avg(v["taste"]),
            "average_quality": _avg(v["quality"]),
            "average_quantity": _avg(v["quantity"]),
            "average_hygiene": _avg(v["hygiene"]),
            "taste_count": len(v["taste"]),
            "quality_count": len(v["quality"]),
            "quantity_count": len(v["quantity"]),
            "hygiene_count": len(v["hygiene"]),
        }
        for v in dish_ratings.values()
    ]
    most_liked = sorted(dish_stats, key=lambda x: (-x["average_rating"], -x["ratings_count"], x["dish"]))[:10]
    least_liked = sorted(dish_stats, key=lambda x: (x["average_rating"], -x["ratings_count"], x["dish"]))[:10]

    meal_breakdown = [
        {
            "menu_id": m["menu_id"],
            "date": m["date"],
            "meal_type": m["meal_type"],
            "menu_items": m["menu_items"],
            "feedback_count": len(m["ratings"]),
            "average_rating": round(sum(m["ratings"]) / len(m["ratings"]), 2),
            "average_hygiene": _avg(m["hygiene"]),
        }
        for m in sorted(meal_breakdown_map.values(), key=lambda x: (x["date"], MEAL_ORDER.index(x["meal_type"]) if x["meal_type"] in MEAL_ORDER else 9))
    ]

    req_dish_counts: Counter[str] = Counter()
    top_requests = []
    for req, votes in req_rows:
        if req.related_dish:
            req_dish_counts[req.related_dish.strip()] += int(votes or 0)
        top_requests.append({
            "id": req.id,
            "title": req.title,
            "category": req.category,
            "related_dish": req.related_dish,
            "status": req.status,
            "votes": int(votes or 0),
        })

    most_requested_dishes = [{"dish": d, "score": sc} for d, sc in req_dish_counts.most_common(10)]
    common_complaints = [{"tag": t, "count": c} for t, c in tag_counter.most_common()]
    complaint_groups: dict[str, Counter[str]] = defaultdict(Counter)
    for tag, count in tag_counter.items():
        category = _complaint_category(tag)
        if category:
            complaint_groups[category][tag] += count
    complaint_clusters = [
        {
            "category": category,
            "count": sum(tags.values()),
            "tags": [{"tag": tag, "count": count} for tag, count in tags.most_common()],
        }
        for category, tags in sorted(complaint_groups.items())
    ]
    sentiment_counts = {
        "positive": sum(fb.rating >= 4 for fb, _ in filtered),
        "neutral": sum(fb.rating == 3 for fb, _ in filtered),
        "negative": sum(fb.rating <= 2 for fb, _ in filtered),
    }
    sentiment_breakdown = {
        sentiment: {
            "count": count,
            "percentage": round(count * 100 / total, 1) if total else None,
        }
        for sentiment, count in sentiment_counts.items()
    }

    return {
        "overall": overall,
        "by_date": by_date,
        "by_week": weekly_trends,
        "by_month": monthly_trends,
        "by_meal_type": by_meal_type,
        "most_liked_dishes": most_liked,
        "least_liked_dishes": least_liked,
        "common_complaints": common_complaints,
        "complaint_clusters": complaint_clusters,
        "sentiment_breakdown": sentiment_breakdown,
        "source_feedback_ids": sorted(fb.id for fb, _ in filtered),
        "most_requested_dishes": most_requested_dishes,
        "top_requests": top_requests[:10],
        "meal_breakdown": meal_breakdown,
        "dish_stats": sorted(dish_stats, key=lambda x: x["dish"]),
        "comments_sample": comments_sample,
    }


def generate_weekly_menu_entries(mess_id: int, week_start: dt.date) -> tuple[list[dict], str]:
    if week_start.weekday() != 0:
        raise ValueError("week_start must be a Monday")

    with Session() as session:
        history = session.execute(
            select(
                Menu,
                func.count(Feedback.id).label("feedback_count"),
                func.avg(Feedback.rating).label("average_rating"),
            )
            .outerjoin(Feedback, Feedback.menu_id == Menu.id)
            .where(Menu.mess_id == mess_id, Menu.date < week_start)
            .group_by(Menu.id)
        ).all()
        preferences = session.scalars(
            select(StudentPreference)
            .join(User, User.id == StudentPreference.user_id)
            .where(User.mess_id == mess_id)
        ).all()
        dishes = session.scalars(select(Dish).where(Dish.mess_id == mess_id)).all()
        requests = session.execute(
            select(FoodRequest, func.count(RequestVote.id).label("votes"))
            .outerjoin(RequestVote, RequestVote.request_id == FoodRequest.id)
            .where(
                FoodRequest.mess_id == mess_id,
                FoodRequest.status != "rejected",
                FoodRequest.related_dish != "",
            )
            .group_by(FoodRequest.id)
        ).all()

    if not history:
        raise ValueError("No historical menu is available to build a draft")

    diet_preferences = {
        choice
        for preference in preferences
        for choice in (preference.dietary_preferences or [])
    }
    if "veg" in diet_preferences:
        allowed_diet_tags = {"veg"}
    elif "egg" in diet_preferences:
        allowed_diet_tags = {"veg", "egg"}
    elif "non-veg" in diet_preferences:
        allowed_diet_tags = {"veg", "egg", "non-veg"}
    else:
        allowed_diet_tags = set()

    allergies = {
        _dish_key(allergy)
        for preference in preferences
        for allergy in (preference.allergies or [])
    }
    dislikes = {
        _dish_key(dislike)
        for preference in preferences
        for dislike in (preference.dislikes or [])
    }
    dish_lookup = {_dish_key(dish.name): dish for dish in dishes}

    request_scores: Counter[str] = Counter()
    for request, votes in requests:
        request_scores[_dish_key(request.related_dish)] += 1 + int(votes or 0)

    def eligible_items(items: list[str]) -> list[str]:
        eligible = []
        for name in items or []:
            key = _dish_key(name)
            if any(dislike in key for dislike in dislikes):
                continue
            dish = dish_lookup.get(key)
            if allowed_diet_tags and (
                not dish or not set(dish.dietary_tags or []).intersection(allowed_diet_tags)
            ):
                continue
            if allergies:
                if not dish or not dish.allergens_verified:
                    continue
                known_allergens = {_dish_key(tag) for tag in (dish.allergens or [])}
                if any(
                    allergy == allergen or allergy in allergen or allergen in allergy
                    for allergy in allergies for allergen in known_allergens
                ):
                    continue
            eligible.append(name)
        return eligible

    by_meal: dict[str, list[dict]] = defaultdict(list)
    for menu, feedback_count, average_rating in history:
        items = eligible_items(menu.menu_items)
        if not items:
            continue
        request_score = sum(request_scores[_dish_key(name)] for name in items)
        rating_score = float(average_rating) if average_rating is not None else 0.0
        by_meal[menu.meal_type].append({
            "date": menu.date,
            "meal_type": menu.meal_type,
            "menu_items": items,
            "feedback_count": int(feedback_count or 0),
            "score": rating_score + min(request_score, 4) * 0.25,
        })

    entries = []
    for offset in range(7):
        target_date = week_start + dt.timedelta(days=offset)
        for meal_type in MEAL_ORDER:
            candidates = by_meal.get(meal_type, [])
            if not candidates:
                continue
            source = max(
                candidates,
                key=lambda row: (
                    row["date"].weekday() == target_date.weekday(),
                    row["score"],
                    row["feedback_count"],
                    row["date"],
                ),
            )
            entries.append({
                "date": str(target_date),
                "meal_type": meal_type,
                "menu_items": source["menu_items"],
                "special_notes": "",
            })

    if not entries:
        raise ValueError("No historical dishes meet the saved dietary and verified-allergen preferences")

    notes = (
        "Draft based on historical menu items, ratings, and related request votes. "
        "Saved dietary preferences and verified allergy data were applied where available. "
        "Review and edit this draft before publishing."
    )
    if len(entries) < 28:
        notes += f" Only {len(entries)} of 28 meals had eligible historical data."
    if allergies:
        notes += " Dishes without verified allergen records were excluded."
    return entries, notes


def export_csv(data: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Key / Date", "Meal / Category", "Count / Votes", "Avg Rating", "Taste", "Quality", "Quantity", "Hygiene", "Details"])
    ov = data["overall"]
    writer.writerow(["Overall", "All", "-", ov["total_feedback"], ov["average_rating"], ov["average_taste"], ov["average_quality"], ov["average_quantity"], ov["average_hygiene"], ""])
    for row in data["by_date"]:
        writer.writerow(["By Date", row["date"], "-", row["count"], row["avg_rating"], row["avg_taste"], row["avg_quality"], row["avg_quantity"], row["avg_hygiene"], ""])
    for row in data["by_meal_type"]:
        writer.writerow(["By Meal", "-", row["meal_type"], row["count"], row["avg_rating"], row["avg_taste"], row["avg_quality"], row["avg_quantity"], row["avg_hygiene"], ""])
    for row in data["dish_stats"]:
        writer.writerow(["Dish", row["dish"], "-", row["ratings_count"], row["average_rating"], row["average_taste"], row["average_quality"], row["average_quantity"], row["average_hygiene"], ""])
    for row in data["common_complaints"]:
        writer.writerow(["Tag", row["tag"], "-", row["count"], "", "", "", "", "", ""])
    for row in data["top_requests"]:
        writer.writerow(["Request", row["title"], row["category"], row["votes"], "", "", "", "", "", f"status={row['status']} dish={row['related_dish']}"])
    return buf.getvalue()


def export_pdf(data: dict, title: str = "Hostel Mess Feedback & Analytics Report") -> bytes:
    ov = data["overall"]
    lines = [
        f"Total Feedback: {ov['total_feedback']} | Avg Rating: {ov['average_rating'] or 'N/A'} / 5",
        f"Taste: {ov['average_taste'] or 'N/A'} | Quality: {ov['average_quality'] or 'N/A'} | Quantity: {ov['average_quantity'] or 'N/A'} | Hygiene: {ov['average_hygiene'] or 'N/A'}",
        "",
        "=== Average Rating by Meal Type ===",
    ]
    for row in data["by_meal_type"]:
        lines.append(f"- {row['meal_type'].title()}: {row['avg_rating']} / 5 ({row['count']} ratings)")
    lines += ["", "=== Most Liked Dishes ==="]
    for row in data["most_liked_dishes"][:5]:
        lines.append(f"- {row['dish']}: {row['average_rating']} / 5 ({row['ratings_count']} ratings)")
    lines += ["", "=== Least Liked Dishes ==="]
    for row in data["least_liked_dishes"][:5]:
        lines.append(f"- {row['dish']}: {row['average_rating']} / 5 ({row['ratings_count']} ratings)")
    lines += ["", "=== Common Feedback Tags ==="]
    for row in data["common_complaints"][:8]:
        lines.append(f"- {row['tag']}: {row['count']}")
    lines += ["", "=== Top Student Food Requests ==="]
    for row in data["top_requests"][:8]:
        lines.append(f"- [{row['status']}] {row['title']} ({row['votes']} votes)")
    return pdf_utils.build_analytics_pdf(title, lines)


def compare_plan_with_history(mess_id: int, week_start: dt.date, entries: list[dict]) -> dict:
    """Compare a draft/planned week's dishes against historical dish ratings and previous week."""
    prev_start = week_start - dt.timedelta(days=7)
    prev_end = week_start - dt.timedelta(days=1)
    prev_analytics = compute_analytics(mess_id=mess_id, start_date=prev_start, end_date=prev_end)
    all_analytics = compute_analytics(mess_id=mess_id)
    dish_lookup = {_dish_key(d["dish"]): d for d in all_analytics["dish_stats"]}

    planned_dishes: list[dict] = []
    seen = set()
    for entry in entries:
        for item in entry.get("menu_items", []):
            dk = _dish_key(item)
            if dk in seen:
                continue
            seen.add(dk)
            hist = dish_lookup.get(dk)
            planned_dishes.append({
                "dish": item,
                "historical_avg": hist["average_rating"] if hist else None,
                "historical_count": hist["ratings_count"] if hist else 0,
            })

    rated_scores = [d["historical_avg"] for d in planned_dishes if d["historical_avg"] is not None]
    projected_avg = round(sum(rated_scores) / len(rated_scores), 2) if rated_scores else None
    return {
        "previous_week_start": str(prev_start),
        "previous_week_avg": prev_analytics["overall"]["average_rating"],
        "previous_week_feedback_count": prev_analytics["overall"]["total_feedback"],
        "projected_avg_from_history": projected_avg,
        "dish_history": planned_dishes,
        "top_student_requests": all_analytics["top_requests"][:5],
    }
