import { useState, useEffect } from "react";
import {
  API, api, getAuth, logout, values, useData, Status,
  fetchBlobWithAuth, FEEDBACK_TAGS, REQUEST_CATEGORIES, STATUS_COLORS,
} from "../api";

function StarPicker({ label, value, onChange }) {
  return (
    <div className="flex items-center justify-between gap-2 text-sm">
      <span className="font-medium text-slate-700">{label}</span>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            onClick={() => onChange(n)}
            className={`px-2 py-1 text-xs ${
              value >= n ? "bg-[#e8a317] text-slate-900 hover:bg-[#d49212]" : "secondary"
            }`}
          >
            {n}★
          </button>
        ))}
      </div>
    </div>
  );
}

function MealFeedbackForm({ meal, initialFeedback = null, onSaved }) {
  const [rating, setRating] = useState(initialFeedback?.rating ?? 5);
  const [taste, setTaste] = useState(initialFeedback?.taste_rating ?? 5);
  const [quality, setQuality] = useState(initialFeedback?.quality_rating ?? 5);
  const [quantity, setQuantity] = useState(initialFeedback?.quantity_rating ?? 5);
  const [hygiene, setHygiene] = useState(initialFeedback?.hygiene_rating ?? 5);
  const [tags, setTags] = useState(initialFeedback?.tags ?? []);
  const [comment, setComment] = useState(initialFeedback?.comment ?? "");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const toggleTag = (t) =>
    setTags((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const payload = {
        menu_id: meal.id,
        rating,
        taste_rating: taste,
        quality_rating: quality,
        quantity_rating: quantity,
        hygiene_rating: hygiene,
        tags,
        comment,
      };
      if (initialFeedback?.id) {
        await api(`/feedback/${initialFeedback.id}`, payload, "PUT");
        setMsg("Your feedback has been updated.");
      } else {
        const res = await api("/feedback", payload, "POST");
        setMsg(res.message || "Feedback saved.");
      }
      if (onSaved) onSaved();
    } catch (error) {
      setErr(error.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="mt-3 grid gap-3 border-t border-slate-200 pt-3">
      <StarPicker label="Overall Rating" value={rating} onChange={setRating} />
      <StarPicker label="Taste" value={taste} onChange={setTaste} />
      <StarPicker label="Food Quality" value={quality} onChange={setQuality} />
      <StarPicker label="Quantity / Sufficiency" value={quantity} onChange={setQuantity} />
      <StarPicker label="Hygiene" value={hygiene} onChange={setHygiene} />
      <div>
        <p className="mb-1 text-xs font-medium text-slate-600">Optional tags</p>
        <div className="flex flex-wrap gap-1.5">
          {FEEDBACK_TAGS.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => toggleTag(t)}
              className={`rounded-full px-2.5 py-1 text-xs ${
                tags.includes(t) ? "bg-[#2f6b4f] text-white" : "secondary"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      <textarea
        rows="2"
        maxLength="500"
        placeholder="Optional written feedback (private to you & mess admins)"
        value={comment}
        onChange={(e) => setComment(e.target.value)}
      />
      <button disabled={busy}>{busy ? "Saving…" : initialFeedback ? "Update Feedback" : "Submit Feedback"}</button>
      {msg && <p role="status" className="text-sm font-medium text-[#2f6b4f]">{msg}</p>}
      {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
    </form>
  );
}

export function MealCard({ m, showRate = true }) {
  return (
    <article className="cup flex flex-col justify-between">
      <div>
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xl font-extrabold capitalize text-[#1f513b]">{m.meal_type}</h3>
          <span className="text-xs font-medium text-slate-500">{m.day}, {m.date}</span>
        </div>
        <ul className="mt-2 list-disc pl-5 text-sm text-slate-800">
          {m.menu_items.map((item, idx) => (
            <li key={idx}>{item}</li>
          ))}
        </ul>
        {m.special_notes && (
          <p className="mt-2 rounded-lg bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900">
            Note: {m.special_notes}
          </p>
        )}
      </div>
      {showRate && (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm font-semibold text-[#2f6b4f]">
            Rate this meal
          </summary>
          <MealFeedbackForm meal={m} />
        </details>
      )}
    </article>
  );
}

export function TodayView() {
  const today = useData("/menu/today");
  const next = useData("/menu/next");
  const notes = useData("/notices");
  const n = next.data;

  return (
    <div className="grid gap-5">
      {n?.menu_items && (
        <div className="rounded-2xl bg-[#e8a317] p-4 text-slate-900 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wider">Up Next</p>
          <p className="text-lg font-extrabold capitalize">
            {n.meal_type} ({n.day})
          </p>
          <p className="text-sm font-medium">{n.menu_items.join(", ")}</p>
        </div>
      )}

      <section className="grid gap-3">
        <h2 className="text-2xl font-extrabold">Today’s Mess Menu</h2>
        <Status q={today} emptyText="No meals published for today yet." />
        {today.data?.length > 0 && (
          <div className="tray">
            {today.data.map((m) => (
              <MealCard key={m.id} m={m} />
            ))}
          </div>
        )}
      </section>

      <section className="cup grid gap-2">
        <h3 className="text-lg font-extrabold">Announcements & Updates</h3>
        <Status q={notes} emptyText="No announcements." />
        <div className="grid gap-2">
          {notes.data.map((x) => (
            <div key={x.id} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-slate-800">{x.title || "Update"}</span>
                {x.created_at && (
                  <span className="text-xs text-slate-500">
                    {new Date(x.created_at).toLocaleDateString()}
                  </span>
                )}
              </div>
              <p className="mt-0.5 text-slate-700">{x.message}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export function WeeklyView() {
  const [mode, setMode] = useState("upcoming");
  const [searchTerm, setSearchTerm] = useState("");
  const upcoming = useData("/menu/upcoming?days=7");
  const history = useData("/menu/history?days=30");
  const searchResults = useData(
    searchTerm ? "/menu/search?q=" + encodeURIComponent(searchTerm) : "/menu/upcoming?days=7"
  );

  const activeQuery = searchTerm ? searchResults : mode === "upcoming" ? upcoming : history;

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-2">
          <button
            type="button"
            className={mode === "upcoming" && !searchTerm ? "" : "secondary"}
            onClick={() => { setMode("upcoming"); setSearchTerm(""); }}
          >
            Next 7 Days
          </button>
          <button
            type="button"
            className={mode === "history" && !searchTerm ? "" : "secondary"}
            onClick={() => { setMode("history"); setSearchTerm(""); }}
          >
            Previous Menu History
          </button>
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => setSearchTerm(values(e).q.trim())}
        >
          <input name="q" placeholder="Search dish (e.g. paneer)" defaultValue={searchTerm} />
          <button>Search</button>
          {searchTerm && (
            <button type="button" className="secondary" onClick={() => setSearchTerm("")}>
              Clear
            </button>
          )}
        </form>
      </div>

      <Status q={activeQuery} emptyText="No menu entries found." />
      {activeQuery.data?.length > 0 && (
        <div className="tray">
          {activeQuery.data.map((m) => (
            <MealCard key={m.id} m={m} showRate={mode === "history"} />
          ))}
        </div>
      )}
    </div>
  );
}

export function MenuPdfView() {
  const pdfs = useData("/menus/pdfs");
  const [previewUrl, setPreviewUrl] = useState(null);
  const [previewTitle, setPreviewTitle] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handleOpen = async (pdf, download = false) => {
    setErr("");
    try {
      const blob = await fetchBlobWithAuth(`/menus/pdfs/${pdf.id}/download?inline=${!download}`);
      const url = URL.createObjectURL(blob);
      if (download) {
        const a = document.createElement("a");
        a.href = url;
        a.download = pdf.file_name || "mess-menu.pdf";
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        setPreviewUrl(url);
        setPreviewTitle(pdf.title);
      }
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <div className="grid gap-4">
      <h2 className="text-2xl font-extrabold">Uploaded Menu PDFs</h2>
      {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
      <Status q={pdfs} emptyText="No menu PDFs have been uploaded yet." />

      <div className="grid gap-3">
        {pdfs.data.map((p) => (
          <div key={p.id} className="cup flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-lg font-bold">{p.title}</h3>
                <span className="badge bg-slate-200 text-slate-800">{p.period_type}</span>
                <span className={`badge ${STATUS_COLORS[p.status] || "bg-slate-200"}`}>{p.status}</span>
              </div>
              <p className="text-sm text-slate-600">
                Valid: {p.valid_from} to {p.valid_to} · Uploaded by {p.uploaded_by_name} on{" "}
                {p.uploaded_at ? new Date(p.uploaded_at).toLocaleDateString() : ""}
              </p>
              <p className="text-xs text-slate-500">
                File: {p.file_name} ({Math.max(1, Math.round(p.file_size / 1024))} KB)
              </p>
            </div>
            <div className="flex gap-2">
              <button type="button" className="secondary" onClick={() => handleOpen(p, false)}>
                Preview PDF
              </button>
              <button type="button" onClick={() => handleOpen(p, true)}>
                Download PDF
              </button>
            </div>
          </div>
        ))}
      </div>

      {previewUrl && (
        <div className="cup grid gap-2">
          <div className="flex items-center justify-between">
            <h3 className="font-bold">Preview: {previewTitle}</h3>
            <button type="button" className="secondary" onClick={() => setPreviewUrl(null)}>
              Close Preview
            </button>
          </div>
          <iframe src={previewUrl} title={previewTitle} className="h-[520px] w-full rounded-lg border" />
        </div>
      )}
    </div>
  );
}

export function RateMealsView() {
  const today = useData("/menu/today");
  const myFb = useData("/feedback/my");

  const byMenuId = {};
  for (const f of myFb.data || []) {
    byMenuId[f.menu_id] = f;
  }

  return (
    <div className="grid gap-4">
      <h2 className="text-2xl font-extrabold">Rate Today’s Meals</h2>
      <p className="text-sm text-slate-600">
        Submit one rating per meal. You can edit your rating within the allowed edit window. Your individual feedback is private.
      </p>
      <Status q={today} emptyText="No meals available to rate today." />
      <Status q={myFb} emptyText="No previous ratings yet." />
      <div className="tray">
        {today.data.map((m) => {
          const existing = byMenuId[m.id];
          return (
            <div key={m.id} className="cup">
              <h3 className="text-xl font-extrabold capitalize text-[#1f513b]">{m.meal_type}</h3>
              <p className="text-xs text-slate-500">{m.day}, {m.date}</p>
              <p className="my-2 text-sm text-slate-800">{m.menu_items.join(", ")}</p>
              {existing && !existing.can_edit ? (
                <p className="rounded-lg bg-slate-100 p-2 text-sm text-slate-700">
                  Submitted: <b>{existing.rating}/5</b> (edit window closed)
                </p>
              ) : (
                <MealFeedbackForm meal={m} initialFeedback={existing} onSaved={myFb.load} />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function MyFeedbackView() {
  const myFb = useData("/feedback/my");
  const [editingId, setEditingId] = useState(null);

  return (
    <div className="grid gap-4">
      <h2 className="text-2xl font-extrabold">My Private Feedback</h2>
      <Status q={myFb} emptyText="You have not submitted any meal feedback yet." />
      <div className="grid gap-3">
        {myFb.data.map((f) => (
          <div key={f.id} className="cup grid gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-bold capitalize">{f.meal_type} — {f.date}</h3>
                <p className="text-xs text-slate-500">{(f.menu_items || []).join(", ")}</p>
              </div>
              <span className="badge bg-amber-100 text-amber-900">{f.rating} / 5 ★</span>
            </div>
            <p className="text-xs text-slate-600">
              Taste: {f.taste_rating ?? "-"} · Quality: {f.quality_rating ?? "-"} · Quantity: {f.quantity_rating ?? "-"} · Hygiene: {f.hygiene_rating ?? "-"}
            </p>
            {f.tags?.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {f.tags.map((t) => (
                  <span key={t} className="badge bg-slate-200 text-slate-700">{t}</span>
                ))}
              </div>
            )}
            {f.comment && <p className="text-sm text-slate-800">{f.comment}</p>}
            {f.can_edit && (
              <div>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setEditingId(editingId === f.id ? null : f.id)}
                >
                  {editingId === f.id ? "Cancel Edit" : "Edit Feedback"}
                </button>
                {editingId === f.id && (
                  <MealFeedbackForm
                    meal={{ id: f.menu_id }}
                    initialFeedback={f}
                    onSaved={() => {
                      setEditingId(null);
                      myFb.load();
                    }}
                  />
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function FoodRequestsView() {
  const [statusFilter, setStatusFilter] = useState("");
  const [mineOnly, setMineOnly] = useState(false);
  const query = new URLSearchParams();
  if (statusFilter) query.set("status", statusFilter);
  if (mineOnly) query.set("mine", "true");
  const queryString = query.toString();
  const queryPath = `/requests${queryString ? `?${queryString}` : ""}`;
  const requests = useData(queryPath);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const submitRequest = async (e) => {
    const v = values(e);
    setMsg("");
    setErr("");
    try {
      await api("/requests", v, "POST");
      e.target.reset();
      setMsg("Food request submitted.");
      requests.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  const vote = async (id) => {
    try {
      await api(`/requests/${id}/vote`, {}, "POST");
      requests.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  const withdraw = async (id) => {
    if (!confirm("Withdraw this request?")) return;
    try {
      await api(`/requests/${id}`, null, "DELETE");
      requests.load();
    } catch (error) {
      setErr(error.message);
    }
  };

  return (
    <div className="grid gap-5">
      <form onSubmit={submitRequest} className="cup grid gap-3">
        <h2 className="text-xl font-extrabold">Submit Food Request or Suggestion</h2>
        {msg && <p role="status" className="text-sm text-[#2f6b4f]">{msg}</p>}
        {err && <p role="alert" className="text-sm text-[#b23a2b]">{err}</p>}
        <input name="title" placeholder="Short title (e.g. Add masala dosa on Sunday breakfast)" minLength="3" maxLength="160" required />
        <div className="grid gap-2 sm:grid-cols-3">
          <select name="category" defaultValue="add_dish">
            {REQUEST_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>{c.label}</option>
            ))}
          </select>
          <select name="related_meal_type" defaultValue="">
            <option value="">Any meal</option>
            <option value="breakfast">Breakfast</option>
            <option value="lunch">Lunch</option>
            <option value="snacks">Snacks</option>
            <option value="dinner">Dinner</option>
          </select>
          <input name="related_dish" placeholder="Related dish (optional)" maxLength="120" />
        </div>
        <textarea name="description" rows="3" placeholder="Explain your suggestion or demand..." minLength="5" maxLength="1000" required />
        <button>Submit Request</button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xl font-extrabold">Student Requests</h3>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={mineOnly ? "" : "secondary"} onClick={() => setMineOnly(!mineOnly)}>
            {mineOnly ? "Show all mess requests" : "Show my request history"}
          </button>
          <select className="w-auto" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All statuses</option>
            <option value="pending">Pending</option>
            <option value="under_review">Under Review</option>
            <option value="accepted">Accepted</option>
            <option value="rejected">Rejected</option>
            <option value="implemented">Implemented</option>
          </select>
        </div>
      </div>

      <Status q={requests} emptyText="No food requests yet." />
      <div className="grid gap-3">
        {requests.data.map((r) => (
          <div key={r.id} className="cup grid gap-2">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h4 className="text-lg font-bold">{r.title}</h4>
                <p className="text-xs text-slate-500">
                  By {r.author_name} · {r.category.replace("_", " ")}
                  {r.related_meal_type ? ` · ${r.related_meal_type}` : ""}
                  {r.related_dish ? ` · Dish: ${r.related_dish}` : ""}
                </p>
              </div>
              <span className={`badge ${STATUS_COLORS[r.status] || "bg-slate-200"}`}>
                {r.status.replace("_", " ")}
              </span>
            </div>
            <p className="text-sm text-slate-700">{r.description}</p>
            {r.admin_response && (
              <div className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">
                <b>Admin response:</b> {r.admin_response}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                className={r.voted_by_me ? "" : "secondary"}
                onClick={() => vote(r.id)}
              >
                {r.voted_by_me ? "Supported" : "Support"} ({r.votes_count})
              </button>
              {r.is_mine && !["accepted", "implemented"].includes(r.status) && (
                <button type="button" className="danger" onClick={() => withdraw(r.id)}>
                  Withdraw
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function AskView() {
  const [chat, setChat] = useState([]);
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const auth = getAuth();

  useEffect(() => {
    api("/chat/history")
      .then((data) => {
        setChat(data.messages);
        setPending(data.pending_confirmation);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  async function sendMessage(message) {
    setBusy(true);
    setError("");
    setChat((current) => [
      ...current,
      { role: "user", content: message },
      { role: "assistant", content: "", tools: [] },
    ]);
    try {
      const response = await fetch(API + "/chat/stream", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + auth.token,
        },
        body: JSON.stringify({ message }),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        if (response.status === 401 && auth) logout();
        throw new Error(typeof data.detail === "string" ? data.detail : "The assistant could not answer.");
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
        const events = buffer.split("\n\n");
        buffer = events.pop();
        for (const block of events) {
          const line = block.split("\n").find((part) => part.startsWith("data: "));
          if (!line) continue;
          const event = JSON.parse(line.slice(6));
          if (event.type === "tool") {
            setChat((current) =>
              current.map((m, i) =>
                i === current.length - 1 ? { ...m, tools: [...new Set([...(m.tools || []), event.name])] } : m
              )
            );
          } else if (event.type === "token") {
            setChat((current) =>
              current.map((m, i) =>
                i === current.length - 1 ? { ...m, content: m.content + event.text } : m
              )
            );
          } else if (event.type === "done") {
            setPending(event.pending_confirmation);
            setChat((current) =>
              current.map((m, i) =>
                i === current.length - 1
                  ? { ...m, tools: [...new Set([...(m.tools || []), ...(event.tool_calls || [])])] }
                  : m
              )
            );
          } else if (event.type === "error") {
            throw new Error(event.message);
          }
        }
        if (done) break;
      }
    } catch (e) {
      setChat((current) =>
        current.map((m, i) =>
          i === current.length - 1
            ? { ...m, content: m.content ? `${m.content}\n\n${e.message}` : e.message }
            : m
        )
      );
    } finally {
      setBusy(false);
    }
  }

  function send(e) {
    const message = values(e).q;
    e.target.reset();
    sendMessage(message);
  }

  return (
    <div className="cup grid gap-3">
      <h2 className="text-xl font-extrabold">Ask Mess AI Assistant</h2>
      {loading && <p role="status">Loading your chat…</p>}
      {!loading && !chat.length && (
        <p className="text-sm text-slate-600">
          Try “What’s for dinner tonight?”, “When is paneer served this week?”, or “Recommend dishes for me”. Hindi and Hinglish work too.
        </p>
      )}
      {chat.map((m, i) => (
        <div key={i} className={`grid gap-1 ${m.role === "user" ? "justify-items-end" : "justify-items-start"}`}>
          <p
            className={`max-w-[85%] whitespace-pre-wrap rounded-2xl p-3 text-sm ${
              m.role === "user" ? "bg-[#2f6b4f] text-white" : "bg-slate-100 text-slate-900"
            }`}
          >
            {m.content}
          </p>
          {m.tools?.length > 0 && <small className="text-slate-500">Used: {m.tools.join(", ")}</small>}
          {pending && i === chat.length - 1 && m.role === "assistant" && (
            <div className="flex gap-2">
              <button disabled={busy} onClick={() => sendMessage("yes")}>Confirm rating</button>
              <button disabled={busy} className="secondary" onClick={() => sendMessage("no")}>Cancel</button>
            </div>
          )}
        </div>
      ))}
      {error && <p role="alert" className="text-sm text-[#b23a2b]">{error}</p>}
      <form onSubmit={send} className="flex gap-2">
        <input name="q" aria-label="Your question" placeholder="Ask about today's menu, allergens, or rate a meal..." required maxLength="500" disabled={busy || loading} />
        <button disabled={busy || loading}>{busy ? "Checking…" : "Ask"}</button>
      </form>
    </div>
  );
}

export function PreferencesView() {
  const [dietaryPreferences, setDietaryPreferences] = useState([]);
  const [allergies, setAllergies] = useState("");
  const [dislikes, setDislikes] = useState("");
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");

  useEffect(() => {
    api("/preferences")
      .then((data) => {
        setDietaryPreferences(data.dietary_preferences);
        setAllergies(data.allergies.join(", "));
        setDislikes(data.dislikes.join(", "));
      })
      .catch((e) => setMessage(e.message))
      .finally(() => setLoading(false));
  }, []);

  const save = (e) => {
    const data = values(e);
    const list = (value) => value.split(",").map((item) => item.trim()).filter(Boolean);
    api(
      "/preferences",
      {
        dietary_preferences: dietaryPreferences,
        allergies: list(data.allergies),
        dislikes: list(data.dislikes),
      },
      "PUT"
    )
      .then((saved) => {
        setDietaryPreferences(saved.dietary_preferences);
        setAllergies(saved.allergies.join(", "));
        setDislikes(saved.dislikes.join(", "));
        setMessage("Preferences saved.");
      })
      .catch((error) => setMessage(error.message));
  };

  const toggleDiet = (tag) =>
    setDietaryPreferences((current) =>
      current.includes(tag) ? current.filter((item) => item !== tag) : [...current, tag]
    );

  return (
    <form onSubmit={save} className="cup grid gap-3">
      <h2 className="text-2xl font-extrabold">Food Preferences & Allergies</h2>
      {loading ? (
        <p role="status">Loading preferences…</p>
      ) : (
        <>
          <p className="text-sm text-slate-600">
            Select food types you eat. Egg includes veg dishes; non-veg includes all types.
          </p>
          <div className="flex flex-wrap gap-4">
            {["veg", "egg", "non-veg"].map((tag) => (
              <label key={tag} className="flex items-center gap-2 text-sm capitalize">
                <input
                  type="checkbox"
                  checked={dietaryPreferences.includes(tag)}
                  onChange={() => toggleDiet(tag)}
                />
                {tag}
              </label>
            ))}
          </div>
          <label className="grid gap-1 text-sm font-medium">
            Allergies (comma-separated)
            <input
              name="allergies"
              value={allergies}
              onChange={(e) => setAllergies(e.target.value)}
              placeholder="For example: peanuts, dairy"
            />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Disliked dishes or ingredients (comma-separated)
            <input
              name="dislikes"
              value={dislikes}
              onChange={(e) => setDislikes(e.target.value)}
              placeholder="For example: mushrooms, okra"
            />
          </label>
          <button>Save preferences</button>
        </>
      )}
      {message && <p role="status" className="text-sm text-[#2f6b4f]">{message}</p>}
    </form>
  );
}
