import datetime as dt
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("UPLOAD_DIR", tempfile.mkdtemp())

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
import main
import pdf_utils
import services as sv
from db import Session, User


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    main.limiter.reset()


def _auth_headers(client, email, password, name=None):
    if name:
        client.post("/auth/register", json={"name": name, "email": email, "password": password})
    res = client.post("/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": "Bearer " + res.json()["token"]}


def test_pdf_upload_extract_publish_download_and_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    with TestClient(main.app) as c:
        admin_h = _auth_headers(c, "admin@example.com", "adminpass1")
        stud_h = _auth_headers(c, "pdf_stud@example.com", "password123", name="PDF Student")

        # Reject invalid file extension / signature
        bad = c.post(
            "/admin/menus/pdf",
            data={"title": "Bad", "period_type": "weekly", "valid_from": str(sv.today()), "valid_to": str(sv.today())},
            files={"file": ("evil.exe", b"MZ\x90\x00", "application/octet-stream")},
            headers=admin_h,
        )
        assert bad.status_code == 400

        bad_sig = c.post(
            "/admin/menus/pdf",
            data={"title": "Fake PDF", "period_type": "weekly", "valid_from": str(sv.today()), "valid_to": str(sv.today())},
            files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
            headers=admin_h,
        )
        assert bad_sig.status_code == 400

        # Valid generated PDF with structured menu text
        tomorrow = sv.today() + dt.timedelta(days=1)
        pdf_bytes = pdf_utils.build_analytics_pdf(
            "Hostel Mess Weekly Menu",
            [f"{tomorrow} | lunch | Rajma, Jeera Rice, Salad | Freshly prepared"],
        )
        up = c.post(
            "/admin/menus/pdf",
            data={
                "title": "Week 1 Menu",
                "period_type": "weekly",
                "valid_from": str(sv.today()),
                "valid_to": str(sv.today() + dt.timedelta(days=6)),
            },
            files={"file": ("week1.pdf", pdf_bytes, "application/pdf")},
            headers=admin_h,
        )
        assert up.status_code == 201, up.text
        pdf_id = up.json()["id"]
        assert len(up.json()["extracted_entries"]) == 1
        assert up.json()["extracted_entries"][0]["meal_type"] == "lunch"

        # Student can list and download PDF
        listed = c.get("/menus/pdfs", headers=stud_h)
        assert listed.status_code == 200
        assert any(p["id"] == pdf_id for p in listed.json())

        dl = c.get(f"/menus/pdfs/{pdf_id}/download", headers=stud_h)
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF-")

        # Publish extracted entries
        pub = c.post(f"/admin/menus/pdf/{pdf_id}/publish", json={"overwrite_existing": False}, headers=admin_h)
        assert pub.status_code == 200
        assert pub.json()["saved_count"] == 1

        # Replace PDF
        new_pdf = pdf_utils.build_analytics_pdf("Updated Menu", [f"{tomorrow} | dinner | Paneer Butter Masala, Roti"])
        rep = c.put(
            f"/admin/menus/pdf/{pdf_id}",
            data={"title": "Week 1 Menu v2"},
            files={"file": ("week1_v2.pdf", new_pdf, "application/pdf")},
            headers=admin_h,
        )
        assert rep.status_code == 200
        assert rep.json()["title"] == "Week 1 Menu v2"


def test_extended_feedback_edit_window_and_privacy(monkeypatch):
    with TestClient(main.app) as c:
        admin_h = _auth_headers(c, "admin@example.com", "adminpass1")
        s1_h = _auth_headers(c, "fb1@example.com", "password123", name="FB One")
        s2_h = _auth_headers(c, "fb2@example.com", "password123", name="FB Two")

        meal_res = c.post(
            "/admin/menu",
            json={"date": str(sv.today()), "meal_type": "breakfast", "menu_items": ["Aloo Paratha", "Curd"]},
            headers=admin_h,
        )
        if meal_res.status_code == 409:
            mid = c.get(f"/menu/date/{sv.today()}").json()[0]["id"]
        else:
            assert meal_res.status_code == 201
            mid = meal_res.json()["id"]

        fb = c.post(
            "/feedback",
            json={
                "menu_id": mid,
                "rating": 4,
                "taste_rating": 5,
                "quality_rating": 4,
                "quantity_rating": 3,
                "hygiene_rating": 4,
                "tags": ["good taste", "insufficient quantity"],
                "comment": "Tasty paratha, portions slightly small",
            },
            headers=s1_h,
        )
        assert fb.status_code == 201

        my_fb = c.get("/feedback/my", headers=s1_h).json()
        assert len(my_fb) >= 1
        fb_id = next(x["id"] for x in my_fb if x["menu_id"] == mid)
        assert my_fb[0]["can_edit"] is True
        assert my_fb[0]["hygiene_rating"] == 4

        # Student 2 cannot edit Student 1's feedback
        forbidden = c.put(
            f"/feedback/{fb_id}",
            json={"rating": 1, "comment": "hacked"},
            headers=s2_h,
        )
        assert forbidden.status_code == 403

        # Student 1 can edit within window
        updated = c.put(
            f"/feedback/{fb_id}",
            json={"rating": 5, "taste_rating": 5, "quality_rating": 5, "quantity_rating": 4,
                  "hygiene_rating": 5, "tags": ["good taste"], "comment": "Updated"},
            headers=s1_h,
        )
        assert updated.status_code == 200
        assert updated.json()["rating"] == 5
        assert updated.json()["hygiene_rating"] == 5

        # Expired edit window blocks update
        monkeypatch.setenv("FEEDBACK_EDIT_WINDOW_MINUTES", "0")
        expired = c.put(f"/feedback/{fb_id}", json={"rating": 2}, headers=s1_h)
        assert expired.status_code == 400


def test_food_requests_votes_withdraw_and_admin_response():
    with TestClient(main.app) as c:
        admin_h = _auth_headers(c, "admin@example.com", "adminpass1")
        s1_h = _auth_headers(c, "req1@example.com", "password123", name="Req One")
        s2_h = _auth_headers(c, "req2@example.com", "password123", name="Req Two")

        created = c.post(
            "/requests",
            json={
                "title": "Add Masala Dosa on Sunday",
                "description": "Students would love masala dosa with sambar for Sunday breakfast.",
                "category": "add_dish",
                "related_meal_type": "breakfast",
                "related_dish": "Masala Dosa",
            },
            headers=s1_h,
        )
        assert created.status_code == 201
        req_id = created.json()["id"]
        assert created.json()["votes_count"] == 1
        duplicate = c.post(
            "/requests",
            json={
                "title": "  ADD   MASALA DOSA ON SUNDAY ",
                "description": "Duplicate title should point students to the existing request.",
                "category": "add_dish",
                "related_meal_type": "breakfast",
                "related_dish": "Masala Dosa",
            },
            headers=s2_h,
        )
        assert duplicate.status_code == 409
        assert [item["id"] for item in c.get("/requests?mine=true", headers=s1_h).json()] == [req_id]
        assert c.get("/requests?mine=true", headers=s2_h).json() == []

        # Student 2 upvotes once, then toggles off
        v1 = c.post(f"/requests/{req_id}/vote", headers=s2_h)
        assert v1.status_code == 200 and v1.json()["votes_count"] == 2
        v2 = c.post(f"/requests/{req_id}/vote", headers=s2_h)
        assert v2.status_code == 200 and v2.json()["votes_count"] == 1

        # Student 2 cannot withdraw Student 1's request
        assert c.delete(f"/requests/{req_id}", headers=s2_h).status_code == 403

        # Admin responds and accepts
        resp = c.patch(
            f"/admin/requests/{req_id}",
            json={"status": "accepted", "admin_response": "Scheduled for next Sunday!"},
            headers=admin_h,
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "accepted"

        # Student 1 cannot withdraw an already accepted request
        assert c.delete(f"/requests/{req_id}", headers=s1_h).status_code == 400


def test_hygiene_analytics_weekly_monthly_and_sentiment_evidence():
    with TestClient(main.app) as c:
        admin_h = _auth_headers(c, "admin@example.com", "adminpass1")
        student_headers = [
            _auth_headers(c, f"phase3_analytics_{i}@example.com", "password123", name=f"Analytics {i}")
            for i in range(3)
        ]
        menu_ids = []
        for meal_date, items in (
            ("2024-06-03", ["Phase Three Curry"]),
            ("2024-06-10", ["Phase Three Rice"]),
        ):
            menu = c.post(
                "/admin/menu",
                json={"date": meal_date, "meal_type": "lunch", "menu_items": items},
                headers=admin_h,
            )
            assert menu.status_code == 201, menu.text
            menu_ids.append(menu.json()["id"])

        payloads = [
            (menu_ids[0], 5, 5, 4, 4, 4, ["good taste"]),
            (menu_ids[0], 1, 1, 2, 1, 2, ["too spicy", "poor hygiene"]),
            (menu_ids[1], 3, 3, 3, 3, None, []),
        ]
        for headers, (menu_id, rating, taste, quality, quantity, hygiene, tags) in zip(student_headers, payloads):
            response = c.post(
                "/feedback",
                json={
                    "menu_id": menu_id,
                    "rating": rating,
                    "taste_rating": taste,
                    "quality_rating": quality,
                    "quantity_rating": quantity,
                    "hygiene_rating": hygiene,
                    "tags": tags,
                },
                headers=headers,
            )
            assert response.status_code == 201, response.text

        result = c.get(
            "/admin/analytics?start_date=2024-06-03&end_date=2024-06-10",
            headers=admin_h,
        )
        assert result.status_code == 200
        data = result.json()
        assert data["overall"]["total_feedback"] == 3
        assert data["overall"]["average_hygiene"] == 3
        assert data["overall"]["rating_counts"]["hygiene"] == 2
        assert data["sentiment_breakdown"]["positive"]["count"] == 1
        assert data["sentiment_breakdown"]["neutral"]["count"] == 1
        assert data["sentiment_breakdown"]["negative"]["count"] == 1
        assert {row["period"]: row["count"] for row in data["by_week"]} == {
            "2024-06-03": 2,
            "2024-06-10": 1,
        }
        assert [(row["period"], row["count"]) for row in data["by_month"]] == [("2024-06", 3)]
        taste_group = next(group for group in data["complaint_clusters"] if group["category"] == "taste")
        hygiene_group = next(group for group in data["complaint_clusters"] if group["category"] == "hygiene")
        assert taste_group["count"] == 1
        assert hygiene_group["count"] == 1


def test_generated_menu_plan_respects_verified_allergies_and_stays_draft():
    with TestClient(main.app) as c:
        admin_h = _auth_headers(c, "admin@example.com", "adminpass1")
        student_h = _auth_headers(c, "phase3_draft_student@example.com", "password123", name="Draft Student")
        assert c.put(
            "/preferences",
            json={"dietary_preferences": ["veg"], "allergies": ["peanuts"], "dislikes": []},
            headers=student_h,
        ).status_code == 200

        for dish in (
            {"name": "Phase Three Safe Curry", "dietary_tags": ["veg"], "allergens": [], "allergens_verified": True},
            {"name": "Phase Three Peanut Curry", "dietary_tags": ["veg"], "allergens": ["peanuts"], "allergens_verified": True},
            {"name": "Phase Three Unknown Curry", "dietary_tags": ["veg"], "allergens": [], "allergens_verified": False},
        ):
            created = c.post("/admin/dishes", json=dish, headers=admin_h)
            assert created.status_code == 201, created.text

        history = c.post(
            "/admin/menu",
            json={
                "date": "2024-06-03",
                "meal_type": "breakfast",
                "menu_items": [
                    "Phase Three Safe Curry",
                    "Phase Three Peanut Curry",
                    "Phase Three Unknown Curry",
                ],
            },
            headers=admin_h,
        )
        assert history.status_code == 201, history.text

        before_count = len(c.get("/menu/date/2024-06-03", headers=student_h).json())
        non_monday = c.post(
            "/admin/menu-plans/generate",
            json={"week_start": "2024-06-04"},
            headers=admin_h,
        )
        assert non_monday.status_code == 422

        generated = c.post(
            "/admin/menu-plans/generate",
            json={"week_start": "2024-06-17"},
            headers=admin_h,
        )
        assert generated.status_code == 201, generated.text
        plan = generated.json()
        assert plan["status"] == "draft"
        assert len(plan["entries"]) == 7
        assert all(entry["menu_items"] == ["Phase Three Safe Curry"] for entry in plan["entries"])
        assert len(c.get("/menu/date/2024-06-03", headers=student_h).json()) == before_count


def test_analytics_export_ai_report_and_menu_planning():
    with TestClient(main.app) as c:
        admin_h = _auth_headers(c, "admin@example.com", "adminpass1")

        # Analytics & exports
        an = c.get("/admin/analytics", headers=admin_h)
        assert an.status_code == 200
        assert "overall" in an.json()

        csv_res = c.get("/admin/analytics/export?format=csv", headers=admin_h)
        assert csv_res.status_code == 200
        assert "Overall" in csv_res.text

        pdf_res = c.get("/admin/analytics/export?format=pdf", headers=admin_h)
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-")

        # AI Feedback Analysis
        ai_res = c.post(
            "/admin/ai/analyze",
            json={"period_start": str(sv.today() - dt.timedelta(days=7)), "period_end": str(sv.today())},
            headers=admin_h,
        )
        assert ai_res.status_code == 201
        assert "summary" in ai_res.json()
        assert "sentiment_breakdown" in ai_res.json()
        assert "complaint_clusters" in ai_res.json()
        assert "insufficient_data" in ai_res.json()
        assert len(c.get("/admin/ai/reports", headers=admin_h).json()) >= 1

        # Menu Planning: Draft -> Compare -> Publish
        next_mon = sv.today() + dt.timedelta(days=(7 - sv.today().weekday()))
        plan = c.post(
            "/admin/menu-plans",
            json={
                "title": "Next Week Plan",
                "week_start": str(next_mon),
                "entries": [{"date": str(next_mon), "meal_type": "lunch", "menu_items": ["Aloo Paratha", "Dal"]}],
                "notes": "Drafting based on feedback",
            },
            headers=admin_h,
        )
        assert plan.status_code == 201
        pid = plan.json()["id"]

        comp = c.get(f"/admin/menu-plans/{pid}/compare", headers=admin_h)
        assert comp.status_code == 200
        assert "dish_history" in comp.json()

        pub = c.post(f"/admin/menu-plans/{pid}/publish", json={"approved": True}, headers=admin_h)
        assert pub.status_code == 200
        assert pub.json()["plan"]["status"] == "published"


def test_rbac_owner_and_editor_roles():
    with TestClient(main.app) as c:
        _auth_headers(c, "owner_user@example.com", "password123", name="Mess Owner")
        ed_reg = c.post("/auth/register", json={"name": "Mess Editor", "email": "editor_user@example.com", "password": "password123"})
        ed_id = ed_reg.json()["id"]

        # Promote owner_user in DB (simulating initial owner setup)
        with Session() as s:
            owner = s.scalar(select(User).where(User.email == "owner_user@example.com"))
            owner.role = "owner"
            s.commit()

        owner_h = _auth_headers(c, "owner_user@example.com", "password123")
        assert c.get("/owner/users", headers=owner_h).status_code == 200
        assert c.put(f"/owner/users/{ed_id}/role", json={"role": "editor"}, headers=owner_h).status_code == 200

        ed_h = _auth_headers(c, "editor_user@example.com", "password123")
        # Editor can list menu plans, but cannot access admin analytics or owner endpoints
        assert c.get("/admin/menu-plans", headers=ed_h).status_code == 200
        assert c.get("/admin/analytics", headers=ed_h).status_code == 403
        assert c.get("/owner/users", headers=ed_h).status_code == 403
