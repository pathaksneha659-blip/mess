"""Feedback analytics, dish demand aggregation, menu comparison, and CSV/PDF export."""
import csv
import datetime as dt
import io
from collections import Counter, defaultdict
from sqlalchemy import select, func
from db import Session, Menu, Feedback, FoodRequest, RequestVote
import pdf_utils

MEAL_ORDER = ["breakfast", "lunch", "snacks", "dinner"]


def _dish_key(name: str) -> str:
    return " ".join(name.casefold().split())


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

    overall = {
        "total_feedback": total,
        "average_rating": _avg([fb.rating for fb, _ in filtered]),
        "average_taste": _avg([fb.taste_rating for fb, _ in filtered]),
        "average_quality": _avg([fb.quality_rating for fb, _ in filtered]),
        "average_quantity": _avg([fb.quantity_rating for fb, _ in filtered]),
    }

    by_date_map: dict[str, list[Feedback]] = defaultdict(list)
    by_meal_map: dict[str, list[Feedback]] = defaultdict(list)
    dish_ratings: dict[str, dict] = {}
    meal_breakdown_map: dict[int, dict] = {}
    tag_counter: Counter[str] = Counter()
    comments_sample: list[dict] = []

    for fb, menu in filtered:
        d_str = str(menu.date)
        by_date_map[d_str].append(fb)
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
        })
        mb["ratings"].append(fb.rating)

        for item in (menu.menu_items or []):
            dk = _dish_key(item)
            if dk not in dish_ratings:
                dish_ratings[dk] = {"dish": item, "ratings": [], "taste": [], "quality": [], "quantity": []}
            dish_ratings[dk]["ratings"].append(fb.rating)
            if fb.taste_rating is not None:
                dish_ratings[dk]["taste"].append(fb.taste_rating)
            if fb.quality_rating is not None:
                dish_ratings[dk]["quality"].append(fb.quality_rating)
            if fb.quantity_rating is not None:
                dish_ratings[dk]["quantity"].append(fb.quantity_rating)

    by_date = [
        {
            "date": d,
            "count": len(fbs),
            "avg_rating": _avg([f.rating for f in fbs]),
            "avg_taste": _avg([f.taste_rating for f in fbs]),
            "avg_quality": _avg([f.quality_rating for f in fbs]),
            "avg_quantity": _avg([f.quantity_rating for f in fbs]),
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
        }
        for mt in MEAL_ORDER
        if mt in by_meal_map
    ]

    dish_stats = [
        {
            "dish": v["dish"],
            "ratings_count": len(v["ratings"]),
            "average_rating": round(sum(v["ratings"]) / len(v["ratings"]), 2),
            "average_taste": _avg(v["taste"]),
            "average_quality": _avg(v["quality"]),
            "average_quantity": _avg(v["quantity"]),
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
        }
        for m in sorted(meal_breakdown_map.values(), key=lambda x: (x["date"], MEAL_ORDER.index(x["meal_type"]) if x["meal_type"] in MEAL_ORDER else 9))
    ]

    req_dish_counts: Counter[str] = Counter()
    top_requests = []
    for req, votes in req_rows:
        if req.related_dish:
            req_dish_counts[req.related_dish.strip()] += 1 + int(votes or 0)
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

    return {
        "overall": overall,
        "by_date": by_date,
        "by_meal_type": by_meal_type,
        "most_liked_dishes": most_liked,
        "least_liked_dishes": least_liked,
        "common_complaints": common_complaints,
        "most_requested_dishes": most_requested_dishes,
        "top_requests": top_requests[:10],
        "meal_breakdown": meal_breakdown,
        "dish_stats": sorted(dish_stats, key=lambda x: x["dish"]),
        "comments_sample": comments_sample,
    }


def export_csv(data: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Key / Date", "Meal / Category", "Count / Votes", "Avg Rating", "Taste", "Quality", "Quantity", "Details"])
    ov = data["overall"]
    writer.writerow(["Overall", "All", "-", ov["total_feedback"], ov["average_rating"], ov["average_taste"], ov["average_quality"], ov["average_quantity"], ""])
    for row in data["by_date"]:
        writer.writerow(["By Date", row["date"], "-", row["count"], row["avg_rating"], row["avg_taste"], row["avg_quality"], row["avg_quantity"], ""])
    for row in data["by_meal_type"]:
        writer.writerow(["By Meal", "-", row["meal_type"], row["count"], row["avg_rating"], row["avg_taste"], row["avg_quality"], row["avg_quantity"], ""])
    for row in data["dish_stats"]:
        writer.writerow(["Dish", row["dish"], "-", row["ratings_count"], row["average_rating"], row["average_taste"], row["average_quality"], row["average_quantity"], ""])
    for row in data["common_complaints"]:
        writer.writerow(["Tag", row["tag"], "-", row["count"], "", "", "", "", ""])
    for row in data["top_requests"]:
        writer.writerow(["Request", row["title"], row["category"], row["votes"], "", "", "", "", f"status={row['status']} dish={row['related_dish']}"])
    return buf.getvalue()


def export_pdf(data: dict, title: str = "Hostel Mess Feedback & Analytics Report") -> bytes:
    ov = data["overall"]
    lines = [
        f"Total Feedback: {ov['total_feedback']} | Avg Rating: {ov['average_rating'] or 'N/A'} / 5",
        f"Taste: {ov['average_taste'] or 'N/A'} | Quality: {ov['average_quality'] or 'N/A'} | Quantity: {ov['average_quantity'] or 'N/A'}",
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
