"""Secure PDF validation, permanent storage, text extraction, and PDF report generation."""
import datetime as dt
import io
import os
import re
import uuid
from pathlib import Path
from pypdf import PdfReader

MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_MEALS = ("breakfast", "lunch", "snacks", "dinner")
DAY_NAMES = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}


def upload_root() -> Path:
    configured = os.getenv("UPLOAD_DIR")
    base = Path(configured) if configured else Path(__file__).resolve().parent / "uploads" / "menus"
    base.mkdir(parents=True, exist_ok=True)
    return base


def validate_and_store_pdf(raw_bytes: bytes, original_filename: str, content_type: str | None) -> tuple[str, str, int, str]:
    """Validate PDF bytes, parse with pypdf, and store under a UUID filename."""
    clean_name = os.path.basename(original_filename or "menu.pdf").strip()
    if not clean_name.lower().endswith(".pdf"):
        raise ValueError("Only .pdf files are allowed")
    if content_type and content_type.lower() not in ("application/pdf", "application/x-pdf", "application/octet-stream"):
        raise ValueError("Invalid content type; expected application/pdf")
    if not raw_bytes:
        raise ValueError("Uploaded PDF file is empty")
    if len(raw_bytes) > MAX_PDF_BYTES:
        raise ValueError("PDF file exceeds the 10 MB limit")
    if not raw_bytes.lstrip().startswith(b"%PDF-"):
        raise ValueError("Invalid PDF signature; file is not a valid PDF")

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        if len(reader.pages) == 0:
            raise ValueError("PDF has no pages")
        extracted_text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Could not parse PDF file; ensure it is a valid, unencrypted PDF") from exc

    stored_name = f"{uuid.uuid4().hex}.pdf"
    dest = upload_root() / stored_name
    dest.write_bytes(raw_bytes)
    return clean_name, str(dest), len(raw_bytes), extracted_text


def safe_pdf_path(stored_path: str) -> Path:
    """Resolve stored_path and ensure it stays inside upload_root()."""
    root = upload_root().resolve()
    target = Path(stored_path).resolve()
    if root not in target.parents and target != root:
        raise ValueError("Invalid PDF storage path")
    if not target.is_file():
        raise FileNotFoundError("PDF file not found on disk")
    return target


def _parse_date_token(token: str, valid_from: dt.date) -> dt.date | None:
    token = token.strip()
    try:
        return dt.date.fromisoformat(token)
    except ValueError:
        pass
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    low = token.casefold().rstrip(":")
    if low in DAY_NAMES:
        target_wd = DAY_NAMES[low]
        offset = (target_wd - valid_from.weekday()) % 7
        return valid_from + dt.timedelta(days=offset)
    return None


def extract_menu_entries(text: str, valid_from: dt.date) -> list[dict]:
    """Best-effort extraction of structured meal entries from PDF text."""
    entries: list[dict] = []
    seen: set[tuple[str, str]] = set()
    current_date: dt.date = valid_from

    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue

        # Pipe-delimited format: YYYY-MM-DD | meal_type | dishes | optional notes
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
            if len(parts) in (3, 4):
                parsed_date = _parse_date_token(parts[0], valid_from)
                meal = parts[1].casefold()
                if parsed_date and meal in ALLOWED_MEALS:
                    dishes = [d.strip() for d in parts[2].split(",") if d.strip()]
                    if dishes:
                        key = (str(parsed_date), meal)
                        if key not in seen:
                            seen.add(key)
                            entries.append({
                                "date": str(parsed_date),
                                "meal_type": meal,
                                "menu_items": dishes[:20],
                                "special_notes": parts[3][:300] if len(parts) == 4 else "",
                            })
                        continue

        # Check if line starts with a date or weekday header
        iso_match = re.match(r"^(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b(.*)$", line)
        if iso_match:
            maybe_date = _parse_date_token(iso_match.group(1), valid_from)
            if maybe_date:
                current_date = maybe_date
                line = iso_match.group(2).strip(" -:|")
                if not line:
                    continue

        day_match = re.match(r"^(monday|mon|tuesday|tue|tues|wednesday|wed|thursday|thu|thur|thurs|friday|fri|saturday|sat|sunday|sun)\b[:\s-]*(.*)$", line, re.I)
        if day_match:
            maybe_date = _parse_date_token(day_match.group(1), valid_from)
            if maybe_date:
                current_date = maybe_date
                line = day_match.group(2).strip()
                if not line:
                    continue

        # Meal line: Breakfast: Poha, Tea
        meal_match = re.match(r"^(breakfast|lunch|snacks|evening snacks|dinner)\s*[:\-]\s*(.+)$", line, re.I)
        if meal_match:
            meal_raw = meal_match.group(1).casefold()
            meal = "snacks" if "snack" in meal_raw else meal_raw
            dishes_raw = meal_match.group(2)
            dishes = [d.strip(" .;") for d in re.split(r"[,;/]+", dishes_raw) if d.strip(" .;")]
            if dishes:
                key = (str(current_date), meal)
                if key not in seen:
                    seen.add(key)
                    entries.append({
                        "date": str(current_date),
                        "meal_type": meal,
                        "menu_items": dishes[:20],
                        "special_notes": "",
                    })
    return entries


def _pdf_escape(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_analytics_pdf(title: str, lines: list[str]) -> bytes:
    """Generate a clean multi-page PDF 1.4 report using built-in Helvetica font."""
    wrapped: list[str] = []
    for line in lines:
        if not line:
            wrapped.append("")
            continue
        while len(line) > 92:
            split_at = line.rfind(" ", 0, 92)
            if split_at <= 20:
                split_at = 92
            wrapped.append(line[:split_at])
            line = "  " + line[split_at:].lstrip()
        wrapped.append(line)

    lines_per_page = 48
    pages = [wrapped[i:i + lines_per_page] for i in range(0, max(1, len(wrapped)), lines_per_page)]

    objects: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    page_obj_ids = []
    next_id = 4
    content_objs: list[bytes] = []
    page_objs: list[bytes] = []

    for idx, page_lines in enumerate(pages):
        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        page_obj_ids.append(page_id)

        stream_cmds = ["BT", "/F1 14 Tf", "50 760 Td", f"({_pdf_escape(title if idx == 0 else title + ' (cont.)')}) Tj",
                       "/F1 10 Tf", "0 -24 Td"]
        for line in page_lines:
            stream_cmds.append(f"({_pdf_escape(line)}) Tj")
            stream_cmds.append("0 -14 Td")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1", "replace")
        content_objs.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        page_objs.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n".encode("ascii")
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_ids)} >>\nendobj\n".encode("ascii"))
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    for c_obj, p_obj in zip(content_objs, page_objs):
        objects.append(c_obj)
        objects.append(p_obj)

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return buf.getvalue()
