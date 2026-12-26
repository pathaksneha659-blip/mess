import { useState, useEffect } from "react";
import {
  api, apiUpload, fetchBlobWithAuth, values, useData, Status,
  STATUS_COLORS,
} from "../api";

function BarRow({ label, value, max = 5, subtitle = "" }) {
  const pct = value != null ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div className="grid gap-1 text-sm">
      <div className="flex justify-between gap-2">
        <span className="font-medium text-slate-800">{label}</span>
        <span className="text-xs font-semibold text-slate-600">
          {value != null ? value : "-"} {subtitle}
        </span>
      </div>
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
        <div className="h-full rounded-full bg-[#2f6b4f]" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function UploadPdfView() {
  const pdfs = useData("/menus/pdfs");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [editingPdf, setEditingPdf] = useState(null);
  const [entriesText, setEntriesText] = useState("");

  const upload = async (e) => {
    e.preventDefault();
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const fd = new FormData(e.target);
      const res = await apiUpload("/admin/menus/pdf", fd, "POST");
      setMsg(`Uploaded '${res.title}' (${res.extracted_entries?.length || 0} meals extracted).`);
      e.target.reset();
      pdfs.load();
    } catch (error) {
      setErr(error.message);
    } finally {
      setBusy(false);
    }
  };

  const replacePdf = async (pdfId, file) => {
    if (!file) return;
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiUpload(`/admin/menus/pdf/${pdfId}`, fd, "PUT");
      setMsg(`Replaced PDF for '${res.title}'.`);
      pdfs.load();
    } catch (error) {
      setErr(error.message);
    } finally {
      setBusy(false);
    }
  };

  const openReview = (pdf) => {
    setEditingPdf(pdf);
    const lines = (pdf.extracted_entries || []).map(
      (x) => `${x.date} | ${x.meal_type} | ${(x.menu_items || []).join(", ")}${x.special_notes ? ` | ${x.special_notes}` : ""}`
    );
    setEntriesText(lines.join("\n"));
  };

  const saveEntries = async () => {
    if (!editingPdf) return;
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      const parsed = entriesText
        .split("\n")
        .map((l) => l.trim())
        .filter(Boolean)
        .map((l) => {
          const p = l.split("|").map((s) => s.trim());
          return {
            date: p[0],
            meal_type: (p[1] || "").toLowerCase(),
            menu_items: (p[2] || "").split(",").map((s) => s.trim()).filter(Boolean),
            special_notes: p[3] || "",
          };
        });
      const updated = await api(`/admin/menus/pdf/${editingPdf.id}/entries`, { entries: parsed }, "PUT");
      setEditingPdf(updated);
      setMsg("Extracted entries updated. Click Publish to save to the official menu.");
      pdfs.load();
    } catch (error) {
      setErr(error.message);
    } finally {
      setBusy(false);
    }
  };

  const publishPdf = async (pdfId) => {
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      const res = await api(`/admin/menus/pdf/${pdfId}/publish`, { overwrite_existing: false }, "POST");
      setMsg(
        `Published ${res.saved_count} meals (skipped ${res.skipped_historical} past, ${res.skipped_existing} existing).`
      );
      setEditingPdf(null);
      pdfs.load();
    } catch (error) {
      setErr(error.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-5">
      <form onSubmit={upload} className="cup grid gap-3">
        <h2 className="text-xl font-extrabold">Upload Weekly or Monthly Menu PDF</h2>
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1 text-sm font-medium">
            Menu Title
            <input name="title" placeholder="e.g. Week 1 Jan Menu" required minLength="2" maxLength="160" />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Period Type
            <select name="period_type" defaultValue="weekly">
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Valid From
            <input type="date" name="valid_from" required />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Valid To
            <input type="date" name="valid_to" required />
          </label>
        </div>
        <label className="grid gap-1 text-sm font-medium">
          PDF File (max 10 MB)
          <input type="file" name="file" accept="application/pdf,.pdf" required />
        </label>
        <button disabled={busy}>{busy ? "Uploading…" : "Upload & Extract PDF"}</button>
        {msg && <p role="status" className="text-sm text-[#2f6b4f]">{msg}</p>}
        {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
      </form>

      {editingPdf && (
        <div className="cup grid gap-3 border-2 border-[#2f6b4f]">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-extrabold">Review Extracted Meals: {editingPdf.title}</h3>
            <button type="button" className="secondary" onClick={() => setEditingPdf(null)}>Close</button>
          </div>
          <p className="text-xs text-slate-600">
            Format: <code>YYYY-MM-DD | meal_type | dish 1, dish 2 | optional notes</code>
          </p>
          <textarea rows="7" value={entriesText} onChange={(e) => setEntriesText(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <button type="button" className="secondary" disabled={busy} onClick={saveEntries}>
              Save Edited Entries
            </button>
            <button type="button" disabled={busy} onClick={() => publishPdf(editingPdf.id)}>
              Publish Meals to Official Menu
            </button>
          </div>
        </div>
      )}

      <section className="grid gap-3">
        <h3 className="text-xl font-extrabold">Uploaded PDFs</h3>
        <Status q={pdfs} emptyText="No menu PDFs uploaded yet." />
        {pdfs.data.map((p) => (
          <div key={p.id} className="cup flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <h4 className="font-bold">{p.title}</h4>
                <span className={`badge ${STATUS_COLORS[p.status] || "bg-slate-200"}`}>{p.status}</span>
              </div>
              <p className="text-xs text-slate-600">
                {p.period_type} · {p.valid_from} to {p.valid_to} · Extracted: {p.extracted_entries?.length || 0} meals
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="secondary" onClick={() => openReview(p)}>
                Review / Publish
              </button>
              <label className="cursor-pointer rounded-lg bg-slate-200 px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-300">
                Replace PDF
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => replacePdf(p.id, e.target.files?.[0])}
                />
              </label>
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}

export function EditMenuView({ isAdmin }) {
  const [day, setDay] = useState(new Date().toLocaleDateString("en-CA"));
  const [edit, setEdit] = useState(null);
  const [msg, setMsg] = useState("");
  const [noticeMsg, setNoticeMsg] = useState("");
  const menu = useData("/menu/date/" + day);
  const dishes = useData("/admin/dishes");
  const [editingDish, setEditingDish] = useState(null);
  const [dishMsg, setDishMsg] = useState("");

  const run = (p) =>
    p
      .then(() => {
        setMsg("Saved.");
        setEdit(null);
        menu.load();
      })
      .catch((e) => setMsg(e.message));

  const saveMeal = (e) => {
    const v = values(e);
    run(
      api(
        "/admin/menu" + (edit ? "/" + edit.id : ""),
        { ...v, menu_items: v.menu_items.split(",").map((s) => s.trim()).filter(Boolean) },
        edit ? "PUT" : "POST"
      )
    );
  };

  const postNotice = async (e) => {
    const v = values(e);
    setNoticeMsg("");
    try {
      await api("/admin/notices", v, "POST");
      e.target.reset();
      setNoticeMsg("Announcement posted.");
    } catch (error) {
      setNoticeMsg(error.message);
    }
  };

  const saveDish = (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const payload = {
      name: form.get("name"),
      dietary_tags: form.getAll("dietary_tags").filter(Boolean),
      allergens: form.get("allergens").split(",").map((item) => item.trim()).filter(Boolean),
      allergens_verified: form.has("allergens_verified"),
    };
    const path = "/admin/dishes" + (editingDish ? "/" + editingDish.id : "");
    api(path, payload, editingDish ? "PUT" : "POST")
      .then(() => {
        setDishMsg("Dish tags saved.");
        setEditingDish(null);
        dishes.load();
      })
      .catch((error) => setDishMsg(error.message));
  };

  return (
    <div className="grid gap-5">
      <form key={edit?.id ?? day} onSubmit={saveMeal} className="cup grid gap-3">
        <h2 className="text-xl font-extrabold">{edit ? "Edit Meal" : "Add Individual Meal"}</h2>
        <div className="grid gap-2 sm:grid-cols-2">
          <input
            type="date"
            name="date"
            defaultValue={edit?.date ?? day}
            onChange={(e) => !edit && e.target.value && setDay(e.target.value)}
            required
          />
          <select name="meal_type" defaultValue={edit?.meal_type}>
            {["breakfast", "lunch", "snacks", "dinner"].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </div>
        <input name="menu_items" placeholder="Dishes, separated by commas" defaultValue={edit?.menu_items.join(", ")} required />
        <input name="special_notes" placeholder="Note for students (optional)" defaultValue={edit?.special_notes} />
        <div className="flex gap-2">
          <button>{edit ? "Save changes" : "Add meal"}</button>
          {edit && (
            <button type="button" className="secondary" onClick={() => setEdit(null)}>Cancel</button>
          )}
        </div>
        {msg && <p role="status" className="text-sm text-[#2f6b4f]">{msg}</p>}
      </form>

      <section className="cup grid gap-2">
        <h3 className="text-lg font-extrabold">Meals on {day}</h3>
        <Status q={menu} emptyText="No meals for this date." />
        {menu.data.map((m) => (
          <div key={m.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 p-3 text-sm">
            <div>
              <b className="capitalize">{m.meal_type}:</b> {m.menu_items.join(", ")}
            </div>
            <div className="flex gap-2">
              <button type="button" className="link" onClick={() => setEdit(m)}>Edit</button>
              {isAdmin && (
                <button
                  type="button"
                  className="link text-[#b23a2b]"
                  onClick={() => confirm("Delete this meal and its ratings?") && run(api("/admin/menu/" + m.id, null, "DELETE"))}
                >
                  Delete
                </button>
              )}
            </div>
          </div>
        ))}
      </section>

      <form onSubmit={postNotice} className="cup grid gap-2">
        <h3 className="text-lg font-extrabold">Post Announcement</h3>
        <input name="title" placeholder="Title" defaultValue="Mess Announcement" required />
        <input name="message" placeholder="Message for students..." required maxLength="300" />
        <button>Post Announcement</button>
        {noticeMsg && <p role="status" className="text-sm text-[#2f6b4f]">{noticeMsg}</p>}
      </form>

      <section className="cup grid gap-3">
        <h3 className="text-lg font-extrabold">Dish Dietary & Allergen Tags</h3>
        <form key={editingDish?.id ?? "new-dish"} onSubmit={saveDish} className="grid gap-2">
          <input name="name" placeholder="Exact dish name" defaultValue={editingDish?.name} required />
          <div className="grid gap-2 sm:grid-cols-2">
            <select name="dietary_tags" defaultValue={editingDish?.dietary_tags[0] || ""}>
              <option value="">Not classified</option>
              {["veg", "egg", "non-veg"].map((tag) => (
                <option key={tag} value={tag}>{tag}</option>
              ))}
            </select>
            <input name="allergens" placeholder="Allergens (comma-separated)" defaultValue={editingDish?.allergens.join(", ")} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="allergens_verified" defaultChecked={editingDish?.allergens_verified} />
            Allergen information verified
          </label>
          <div className="flex gap-2">
            <button>{editingDish ? "Save dish tags" : "Add dish tags"}</button>
            {editingDish && (
              <button type="button" className="secondary" onClick={() => setEditingDish(null)}>Cancel</button>
            )}
          </div>
          {dishMsg && <p role="status" className="text-sm text-[#2f6b4f]">{dishMsg}</p>}
        </form>
        <div className="grid gap-1">
          {dishes.data.map((dish) => (
            <div key={dish.id} className="flex items-center justify-between rounded bg-slate-50 p-2 text-sm">
              <span>
                <b>{dish.name}</b> — {dish.dietary_tags.join(", ") || "untagged"}
                {dish.allergens_verified ? ` · verified (${dish.allergens.join(", ") || "none"})` : " · unverified"}
              </span>
              <button type="button" className="link" onClick={() => setEditingDish(dish)}>Edit</button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export function WeeklyPlannerView({ isAdmin }) {
  const plans = useData("/admin/menu-plans");
  const [title, setTitle] = useState("Next Week Draft Menu");
  const [weekStart, setWeekStart] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7) + 7);
    return d.toLocaleDateString("en-CA");
  });
  const [pasteText, setPasteText] = useState("");
  const [notes, setNotes] = useState("");
  const [comparison, setComparison] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [editingPlanId, setEditingPlanId] = useState(null);
  const [generating, setGenerating] = useState(false);
  const [importText, setImportText] = useState("");
  const [importPreview, setImportPreview] = useState(null);
  const [importBusy, setImportBusy] = useState(false);
  const [importMsg, setImportMsg] = useState("");
  const [importErr, setImportErr] = useState("");

  const parseLines = (text) =>
    text
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean)
      .map((l) => {
        const p = l.split("|").map((s) => s.trim());
        return {
          date: p[0],
          meal_type: (p[1] || "").toLowerCase(),
          menu_items: (p[2] || "").split(",").map((s) => s.trim()).filter(Boolean),
          special_notes: p[3] || "",
        };
      });

  const previewMenuImport = async () => {
    setImportBusy(true);
    setImportMsg("");
    setImportErr("");
    setImportPreview(null);
    try {
      const preview = await api("/admin/menu/import/preview", { text: importText }, "POST");
      setImportPreview(preview);
      if (preview.entries.length > 0 && preview.errors.length === 0) {
        setImportMsg("Preview ready. Check every date and dish before approving the import.");
      }
    } catch (error) {
      setImportErr(error.message);
    } finally {
      setImportBusy(false);
    }
  };

  const approveAndSaveImport = async () => {
    if (!importPreview?.preview_hash || importPreview.errors.length > 0) return;
    if (!confirm("Approve and save these menu entries to the official menu?")) return;
    setImportBusy(true);
    setImportMsg("");
    setImportErr("");
    try {
      const result = await api("/admin/menu/import/commit", {
        text: importText,
        preview_hash: importPreview.preview_hash,
        approved: true,
      }, "POST");
      setImportMsg(`Saved ${result.saved.length} menu entries.`);
      setImportText("");
      setImportPreview(null);
    } catch (error) {
      setImportErr(error.message);
    } finally {
      setImportBusy(false);
    }
  };

  const saveDraft = async (e) => {
    e.preventDefault();
    setMsg("");
    setErr("");
    try {
      const entries = parseLines(pasteText);
      const body = { title, week_start: weekStart, entries, notes };
      if (editingPlanId) {
        await api(`/admin/menu-plans/${editingPlanId}`, body, "PUT");
        setMsg("Draft updated.");
      } else {
        await api("/admin/menu-plans", body, "POST");
        setMsg("Menu plan saved as Draft.");
      }
      setEditingPlanId(null);
      setPasteText("");
      plans.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  const editPlan = (plan) => {
    setEditingPlanId(plan.id);
    setTitle(plan.title);
    setWeekStart(plan.week_start);
    setNotes(plan.notes || "");
    setPasteText((plan.entries || []).map((entry) =>
      [entry.date, entry.meal_type, (entry.menu_items || []).join(", "), entry.special_notes || ""]
        .filter((part, index) => index < 3 || part)
        .join(" | ")
    ).join("\n"));
    setMsg(`Editing draft: ${plan.title}`);
    setErr("");
  };

  const generateDraft = async () => {
    setGenerating(true);
    setMsg("");
    setErr("");
    try {
      const plan = await api("/admin/menu-plans/generate", { week_start: weekStart }, "POST");
      editPlan(plan);
      setMsg("Recommendation draft generated. Review and save your edits before publishing.");
      plans.load();
    } catch (error) {
      setErr(error.message);
    } finally {
      setGenerating(false);
    }
  };

  const comparePlan = async (id) => {
    setErr("");
    try {
      setComparison(await api(`/admin/menu-plans/${id}/compare`));
    } catch (error) {
      setErr(error.message);
    }
  };

  const publishPlan = async (id) => {
    if (!confirm("Approve and publish this weekly menu plan to the official menu?")) return;
    setMsg("");
    setErr("");
    try {
      const res = await api(`/admin/menu-plans/${id}/publish`, { approved: true, overwrite_future: true }, "POST");
      setMsg(`Published ${res.saved_count} meals.`);
      plans.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  return (
    <div className="grid gap-5">
      <section className="cup grid gap-3">
        <h2 className="text-xl font-extrabold">Import Weekly Menu</h2>
        <p className="text-sm text-slate-600">
          Paste one entry per line: <code>YYYY-MM-DD | meal_type | dish 1, dish 2 | optional notes</code>.
          Preview does not save anything.
        </p>
        <textarea
          rows="6"
          value={importText}
          onChange={(event) => {
            setImportText(event.target.value);
            setImportPreview(null);
            setImportMsg("");
            setImportErr("");
          }}
          placeholder="2026-12-28 | breakfast | Poha, Tea | Serve hot"
          aria-label="Weekly menu text to import"
        />
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={importBusy || !importText.trim()} onClick={previewMenuImport}>
            {importBusy ? "Please wait…" : "Preview Menu"}
          </button>
          <button
            type="button"
            disabled={importBusy || !importPreview?.preview_hash || importPreview.errors.length > 0}
            onClick={approveAndSaveImport}
          >
            Approve and save menu
          </button>
        </div>
        {importMsg && <p role="status" className="text-sm text-[#2f6b4f]">{importMsg}</p>}
        {importErr && <p role="alert" className="text-sm text-[#b23a2b]">{importErr}</p>}
        {importPreview && (
          <div className="grid gap-2 rounded-lg border border-slate-200 p-3" aria-live="polite">
            <h3 className="font-bold">Parsed menu preview</h3>
            {importPreview.errors.length > 0 && (
              <ul className="list-disc pl-5 text-sm text-[#b23a2b]">
                {importPreview.errors.map((message, index) => <li key={index}>{message}</li>)}
              </ul>
            )}
            {importPreview.entries.length === 0 && importPreview.errors.length === 0 && (
              <p className="text-sm text-slate-500">No menu entries to preview.</p>
            )}
            {importPreview.entries.map((entry, index) => (
              <div key={`${entry.date}-${entry.meal_type}-${index}`} className="rounded bg-slate-50 p-2 text-sm">
                <b>{entry.date} · {entry.meal_type}</b>
                <p>{entry.menu_items.join(", ")}</p>
                {entry.special_notes && <p className="text-xs text-slate-600">{entry.special_notes}</p>}
              </div>
            ))}
          </div>
        )}
      </section>

      <form onSubmit={saveDraft} className="cup grid gap-3">
        <h2 className="text-xl font-extrabold">Create Weekly Menu Draft</h2>
        <div className="grid gap-2 sm:grid-cols-2">
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Plan title" required />
          <input type="date" value={weekStart} onChange={(e) => setWeekStart(e.target.value)} required />
        </div>
        <p className="text-xs text-slate-600">
          One meal per line: <code>YYYY-MM-DD | meal_type | dish 1, dish 2 | optional notes</code>
        </p>
        <textarea
          rows="6"
          value={pasteText}
          onChange={(e) => setPasteText(e.target.value)}
          placeholder="2026-12-28 | breakfast | Poha, Tea | Serve hot"
          required
        />
        <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Planning notes (optional)" />
        <div className="flex flex-wrap gap-2">
          <button disabled={generating}>{editingPlanId ? "Save Draft Changes" : "Save as Draft"}</button>
          <button type="button" className="secondary" disabled={generating} onClick={generateDraft}>
            {generating ? "Generating…" : "Generate Evidence-Based Draft"}
          </button>
          {editingPlanId && (
            <button type="button" className="secondary" onClick={() => {
              setEditingPlanId(null);
              setPasteText("");
              setNotes("");
              setMsg("");
            }}>
              Cancel Edit
            </button>
          )}
        </div>
        {msg && <p role="status" className="text-sm text-[#2f6b4f]">{msg}</p>}
        {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
      </form>

      {comparison && (
        <div className="cup grid gap-2 border-2 border-amber-400">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-extrabold">Menu Rating Comparison</h3>
            <button type="button" className="secondary" onClick={() => setComparison(null)}>Close</button>
          </div>
          <p className="text-sm">
            Previous week ({comparison.previous_week_start}) average: <b>{comparison.previous_week_avg ?? "N/A"} / 5</b> ({comparison.previous_week_feedback_count} ratings) ·
            Projected average from dish history: <b>{comparison.projected_avg_from_history ?? "N/A"} / 5</b>
          </p>
          <div className="grid gap-1 text-xs">
            {comparison.dish_history.map((d) => (
              <div key={d.dish} className="flex justify-between rounded bg-slate-50 px-2 py-1">
                <span>{d.dish}</span>
                <span>{d.historical_avg != null ? `${d.historical_avg}/5 (${d.historical_count})` : "No prior ratings"}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <section className="grid gap-3">
        <h3 className="text-xl font-extrabold">Saved Menu Plans</h3>
        <Status q={plans} emptyText="No menu plans created yet." />
        {plans.data.map((p) => (
          <div key={p.id} className="cup grid gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="font-bold">{p.title} (Week of {p.week_start})</h4>
                <p className="text-xs text-slate-500">{p.entries.length} meals · {p.notes}</p>
              </div>
              <span className={`badge ${STATUS_COLORS[p.status] || "bg-slate-200"}`}>{p.status}</span>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="secondary" onClick={() => comparePlan(p.id)}>
                Compare with History
              </button>
              {p.status === "draft" && (
                <button type="button" className="secondary" onClick={() => editPlan(p)}>
                  Edit Draft
                </button>
              )}
              {isAdmin && p.status === "draft" && (
                <button type="button" onClick={() => publishPlan(p.id)}>
                  Approve & Publish
                </button>
              )}
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}

export function AnalyticsView() {
  const [filters, setFilters] = useState({ start_date: "", end_date: "", meal_type: "", dish: "", min_rating: "" });
  const qs = Object.entries(filters)
    .filter(([, v]) => v !== "")
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`)
    .join("&");
  const analytics = useData("/admin/analytics" + (qs ? `?${qs}` : ""));
  const [exportErr, setExportErr] = useState("");

  const downloadExport = async (format) => {
    setExportErr("");
    try {
      const url = `/admin/analytics/export?format=${format}${qs ? `&${qs}` : ""}`;
      const blob = await fetchBlobWithAuth(url);
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = `mess-feedback-report.${format}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
    } catch (error) {
      setExportErr(error.message);
    }
  };

  const d = analytics.data;
  const ov = d?.overall || {};

  return (
    <div className="grid gap-5">
      <div className="cup grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-extrabold">Feedback & Analytics Dashboard</h2>
          <div className="flex gap-2">
            <button type="button" className="secondary" onClick={() => downloadExport("csv")}>Export CSV</button>
            <button type="button" onClick={() => downloadExport("pdf")}>Export PDF</button>
          </div>
        </div>
        {exportErr && <p role="alert" className="text-sm text-[#b23a2b]">{exportErr}</p>}
        <div className="grid gap-2 sm:grid-cols-5">
          <input type="date" value={filters.start_date} onChange={(e) => setFilters({ ...filters, start_date: e.target.value })} />
          <input type="date" value={filters.end_date} onChange={(e) => setFilters({ ...filters, end_date: e.target.value })} />
          <select value={filters.meal_type} onChange={(e) => setFilters({ ...filters, meal_type: e.target.value })}>
            <option value="">All meals</option>
            <option value="breakfast">Breakfast</option>
            <option value="lunch">Lunch</option>
            <option value="snacks">Snacks</option>
            <option value="dinner">Dinner</option>
          </select>
          <input placeholder="Filter dish..." value={filters.dish} onChange={(e) => setFilters({ ...filters, dish: e.target.value })} />
          <select value={filters.min_rating} onChange={(e) => setFilters({ ...filters, min_rating: e.target.value })}>
            <option value="">Any rating</option>
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n}+ stars</option>)}
          </select>
        </div>
      </div>

      {analytics.loading && <p role="status">Loading analytics…</p>}
      {analytics.error && <p role="alert" className="text-sm text-[#b23a2b]">{analytics.error}</p>}
      {!analytics.loading && d?.overall && (
        <>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="cup text-center"><p className="text-xs text-slate-500">Total Ratings</p><p className="text-2xl font-extrabold">{ov.total_feedback}</p></div>
            <div className="cup text-center"><p className="text-xs text-slate-500">Avg Overall</p><p className="text-2xl font-extrabold">{ov.average_rating ?? "-"}</p></div>
            <div className="cup text-center"><p className="text-xs text-slate-500">Avg Taste</p><p className="text-2xl font-extrabold">{ov.average_taste ?? "-"}</p></div>
            <div className="cup text-center"><p className="text-xs text-slate-500">Avg Quality</p><p className="text-2xl font-extrabold">{ov.average_quality ?? "-"}</p></div>
            <div className="cup text-center"><p className="text-xs text-slate-500">Avg Quantity</p><p className="text-2xl font-extrabold">{ov.average_quantity ?? "-"}</p></div>
            <div className="cup text-center"><p className="text-xs text-slate-500">Avg Hygiene</p><p className="text-2xl font-extrabold">{ov.average_hygiene ?? "-"}</p></div>
          </div>

          <div className="tray">
            <div className="cup grid gap-3">
              <h3 className="font-extrabold">Average Rating by Meal Type</h3>
              {d.by_meal_type.length === 0 && <p className="text-sm text-slate-500">No data.</p>}
              {d.by_meal_type.map((m) => (
                <BarRow key={m.meal_type} label={m.meal_type.toUpperCase()} value={m.avg_rating} subtitle={`(${m.count} ratings)`} />
              ))}
            </div>
            <div className="cup grid gap-3">
              <h3 className="font-extrabold">Rating Trend by Date</h3>
              {d.by_date.length === 0 && <p className="text-sm text-slate-500">No data.</p>}
              {d.by_date.slice(-7).map((r) => (
                <BarRow key={r.date} label={r.date} value={r.avg_rating} subtitle={`(${r.count})`} />
              ))}
            </div>
          </div>

          <div className="tray">
            <div className="cup grid gap-3">
              <h3 className="font-extrabold">Weekly Rating Trend</h3>
              {d.by_week.length === 0 && <p className="text-sm text-slate-500">No weekly data yet.</p>}
              {d.by_week.slice(-8).map((row) => (
                <div key={row.period} className="grid gap-1 border-b border-slate-100 pb-2">
                  <b className="text-sm">{row.period} ({row.count} feedback entries)</b>
                  {[
                    ["Overall", "average_rating", "overall"],
                    ["Taste", "average_taste", "taste"],
                    ["Quality", "average_quality", "quality"],
                    ["Quantity", "average_quantity", "quantity"],
                    ["Hygiene", "average_hygiene", "hygiene"],
                  ].map(([label, valueKey, countKey]) => (
                    <BarRow key={label} label={label} value={row[valueKey]} subtitle={`(${row.rating_counts[countKey]} ratings)`} />
                  ))}
                </div>
              ))}
            </div>
            <div className="cup grid gap-3">
              <h3 className="font-extrabold">Monthly Rating Trend</h3>
              {d.by_month.length === 0 && <p className="text-sm text-slate-500">No monthly data yet.</p>}
              {d.by_month.slice(-12).map((row) => (
                <div key={row.period} className="grid gap-1 border-b border-slate-100 pb-2">
                  <b className="text-sm">{row.period} ({row.count} feedback entries)</b>
                  {[
                    ["Overall", "average_rating", "overall"],
                    ["Taste", "average_taste", "taste"],
                    ["Quality", "average_quality", "quality"],
                    ["Quantity", "average_quantity", "quantity"],
                    ["Hygiene", "average_hygiene", "hygiene"],
                  ].map(([label, valueKey, countKey]) => (
                    <BarRow key={label} label={label} value={row[valueKey]} subtitle={`(${row.rating_counts[countKey]} ratings)`} />
                  ))}
                </div>
              ))}
            </div>
          </div>

          <div className="tray">
            <div className="cup grid gap-3">
              <h3 className="font-extrabold">Most Liked Dishes</h3>
              {d.most_liked_dishes.length === 0 && <p className="text-sm text-slate-500">No dish ratings yet.</p>}
              {d.most_liked_dishes.slice(0, 5).map((x) => (
                <BarRow key={x.dish} label={x.dish} value={x.average_rating} subtitle={`(${x.ratings_count})`} />
              ))}
            </div>
            <div className="cup grid gap-3">
              <h3 className="font-extrabold">Least Liked Dishes</h3>
              {d.least_liked_dishes.length === 0 && <p className="text-sm text-slate-500">No dish ratings yet.</p>}
              {d.least_liked_dishes.slice(0, 5).map((x) => (
                <BarRow key={x.dish} label={x.dish} value={x.average_rating} subtitle={`(${x.ratings_count})`} />
              ))}
            </div>
          </div>

          <div className="tray">
            <div className="cup grid gap-2">
              <h3 className="font-extrabold">Common Feedback Tags</h3>
              {d.common_complaints.length === 0 && <p className="text-sm text-slate-500">No tagged feedback yet.</p>}
              {d.common_complaints.map((t) => (
                <div key={t.tag} className="flex justify-between text-sm">
                  <span>{t.tag}</span><b>{t.count}</b>
                </div>
              ))}
            </div>
            <div className="cup grid gap-2">
              <h3 className="font-extrabold">Most Requested Dishes & Changes</h3>
              {d.top_requests.length === 0 && <p className="text-sm text-slate-500">No food requests yet.</p>}
              {d.top_requests.slice(0, 6).map((r) => (
                <div key={r.id} className="flex justify-between text-sm">
                  <span>{r.title}</span><b>{r.votes} votes</b>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export function AdminRequestsView() {
  const requests = useData("/requests");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const respond = async (e, id) => {
    const v = values(e);
    setMsg("");
    setErr("");
    try {
      await api(`/admin/requests/${id}`, v, "PATCH");
      setMsg("Updated request.");
      requests.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  return (
    <div className="grid gap-4">
      <h2 className="text-2xl font-extrabold">Student Food Requests</h2>
      {msg && <p role="status" className="text-sm text-[#2f6b4f]">{msg}</p>}
      {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
      <Status q={requests} emptyText="No student requests yet." />
      {requests.data.map((r) => (
        <div key={r.id} className="cup grid gap-2">
          <div className="flex justify-between gap-2">
            <div>
              <h3 className="font-bold">{r.title}</h3>
              <p className="text-xs text-slate-500">By {r.author_name} · {r.votes_count} votes · {r.category}</p>
            </div>
            <span className={`badge ${STATUS_COLORS[r.status] || "bg-slate-200"}`}>{r.status}</span>
          </div>
          <p className="text-sm">{r.description}</p>
          <form onSubmit={(e) => respond(e, r.id)} className="grid gap-2 sm:grid-cols-3">
            <select name="status" defaultValue={r.status}>
              <option value="pending">Pending</option>
              <option value="under_review">Under Review</option>
              <option value="accepted">Accepted</option>
              <option value="rejected">Rejected</option>
              <option value="implemented">Implemented</option>
            </select>
            <input name="admin_response" placeholder="Admin response..." defaultValue={r.admin_response} />
            <button>Save Response</button>
          </form>
        </div>
      ))}
    </div>
  );
}

export function AIInsightsView() {
  const [periodStart, setPeriodStart] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - 7);
    return d.toLocaleDateString("en-CA");
  });
  const [periodEnd, setPeriodEnd] = useState(() => new Date().toLocaleDateString("en-CA"));
  const reports = useData("/admin/ai/reports");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const analyze = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await api("/admin/ai/analyze", { period_start: periodStart, period_end: periodEnd }, "POST");
      reports.load();
    } catch (error) {
      setErr(error.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-5">
      <form onSubmit={analyze} className="cup grid gap-3">
        <h2 className="text-xl font-extrabold">AI Feedback & Menu Improvement Insights</h2>
        <p className="text-xs text-slate-600">
          Analyzes actual stored ratings, tags, and student requests. Suggestions are advisory only and never alter the official menu automatically.
        </p>
        <div className="grid gap-2 sm:grid-cols-3">
          <input type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} required />
          <input type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} required />
          <button disabled={busy}>{busy ? "Analyzing…" : "Generate AI Report"}</button>
        </div>
        {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
      </form>

      <Status q={reports} emptyText="No AI reports generated yet." />
      {reports.data.map((r) => (
        <div key={r.id} className="cup grid gap-3">
          {r.insufficient_data && (
            <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">
              Insufficient feedback data for a reliable trend. Counts below are the available records only.
            </p>
          )}
          <div className="flex justify-between text-xs text-slate-500">
            <span>Period: {r.period_start} to {r.period_end}</span>
            <span>Generated: {r.created_at ? new Date(r.created_at).toLocaleString() : ""}</span>
          </div>
          <p className="rounded-lg bg-emerald-50 p-3 text-sm font-medium text-emerald-950">{r.summary}</p>
          {Object.keys(r.sentiment_breakdown || {}).length > 0 && (
            <div className="flex flex-wrap gap-2 text-sm">
              {Object.entries(r.sentiment_breakdown).map(([label, item]) => (
                <span key={label} className="badge bg-slate-100 text-slate-700">
                  {label}: {item.count} ({item.percentage == null ? "N/A" : `${item.percentage}%`})
                </span>
              ))}
            </div>
          )}
          {r.evidence?.total_feedback != null && (
            <div className="rounded-lg bg-slate-50 p-3 text-sm">
              <b>Database evidence:</b> {r.evidence.total_feedback} feedback ratings; overall average{" "}
              {r.evidence.average_rating ?? "N/A"}/5. Taste: {r.evidence.average_taste ?? "N/A"}{" "}
              ({r.evidence.rating_counts?.taste ?? 0}), quality: {r.evidence.average_quality ?? "N/A"}{" "}
              ({r.evidence.rating_counts?.quality ?? 0}), quantity: {r.evidence.average_quantity ?? "N/A"}{" "}
              ({r.evidence.rating_counts?.quantity ?? 0}), hygiene: {r.evidence.average_hygiene ?? "N/A"}{" "}
              ({r.evidence.rating_counts?.hygiene ?? 0}).
            </div>
          )}
          {r.source_feedback_ids?.length > 0 && (
            <p className="text-xs text-slate-500">
              Source feedback records ({r.source_feedback_ids.length}): {r.source_feedback_ids.slice(0, 10).join(", ")}
              {r.source_feedback_ids.length > 10 ? ", …" : ""}
            </p>
          )}
          {r.complaint_clusters?.length > 0 && (
            <div className="grid gap-1 text-sm">
              <b>Issue groups (tag counts):</b>
              {r.complaint_clusters.map((group) => (
                <p key={group.category}>
                  {group.category}: {group.count} — {group.tags.map((tag) => `${tag.tag} (${tag.count})`).join(", ")}
                </p>
              ))}
            </div>
          )}
          {r.positives?.length > 0 && (
            <div><b className="text-sm">Appreciated Dishes:</b><ul className="list-disc pl-5 text-sm">{r.positives.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
          )}
          {r.complaints?.length > 0 && (
            <div><b className="text-sm">Common Complaints:</b><ul className="list-disc pl-5 text-sm">{r.complaints.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
          )}
          {r.quality_issues?.length > 0 && (
            <div><b className="text-sm">Quality & Quantity Issues:</b><ul className="list-disc pl-5 text-sm">{r.quality_issues.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
          )}
          {r.menu_suggestions?.length > 0 && (
            <div>
              <b className="text-sm">Advisory Menu Suggestions (Requires Admin Approval):</b>
              <ul className="mt-1 grid gap-1 text-sm">
                {r.menu_suggestions.map((s, i) => (
                  <li key={i} className="rounded bg-amber-50 p-2">
                    <b className="capitalize">{s.meal_type}:</b> {s.recommendation} <span className="text-xs text-slate-600">({s.current_issue})</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export function MenuHistoryView() {
  const history = useData("/menu/history?days=60");
  return (
    <div className="grid gap-4">
      <h2 className="text-2xl font-extrabold">Historical Menus (Read-Only)</h2>
      <Status q={history} emptyText="No historical menus found." />
      <div className="tray">
        {history.data.map((m) => (
          <div key={m.id} className="cup">
            <h3 className="font-bold capitalize">{m.meal_type} — {m.date} ({m.day})</h3>
            <p className="text-sm text-slate-700">{m.menu_items.join(", ")}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

export function OwnerPanelView() {
  const users = useData("/owner/users");
  const mess = useData("/owner/mess");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const assignRole = async (uid, role) => {
    setMsg("");
    setErr("");
    try {
      await api(`/owner/users/${uid}/role`, { role }, "PUT");
      setMsg("Role updated.");
      users.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  const saveMess = async (e) => {
    const v = values(e);
    setMsg("");
    setErr("");
    try {
      await api("/owner/mess", v, "PUT");
      setMsg("Mess settings saved.");
      mess.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  return (
    <div className="grid gap-5">
      {mess.data?.name && (
        <form onSubmit={saveMess} className="cup grid gap-3">
          <h2 className="text-xl font-extrabold">Mess Settings</h2>
          <input name="name" defaultValue={mess.data.name} required />
          <input name="hostel_name" defaultValue={mess.data.hostel_name} required />
          <button>Save Mess Settings</button>
        </form>
      )}
      {msg && <p role="status" className="text-sm text-[#2f6b4f]">{msg}</p>}
      {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
      <section className="cup grid gap-3">
        <h3 className="text-lg font-extrabold">Manage Mess Staff & Roles</h3>
        <Status q={users} />
        {users.data.map((u) => (
          <div key={u.id} className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-50 p-2 text-sm">
            <span><b>{u.name}</b> ({u.email})</span>
            <select className="w-auto" value={u.role} onChange={(e) => assignRole(u.id, e.target.value)}>
              <option value="student">Student</option>
              <option value="editor">Editor</option>
              <option value="admin">Admin</option>
              <option value="owner">Owner</option>
            </select>
          </div>
        ))}
      </section>
    </div>
  );
}
