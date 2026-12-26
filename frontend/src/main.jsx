import { useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import { api, getAuth, logout, values } from "./api";
import {
  TodayView,
  WeeklyView,
  MenuPdfView,
  RateMealsView,
  FoodRequestsView,
  MyFeedbackView,
  AskView,
  PreferencesView,
} from "./components/StudentViews";
import {
  UploadPdfView,
  EditMenuView,
  WeeklyPlannerView,
  AnalyticsView,
  AdminRequestsView,
  AIInsightsView,
  MenuHistoryView,
  OwnerPanelView,
} from "./components/AdminViews";

function Login() {
  const [isNew, setNew] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [error, setError] = useState("");

  const submit = (e) => {
    const body = values(e);
    if (forgot) {
      return api("/auth/password-reset/request", body)
        .then((r) => setError(r.message))
        .catch((x) => setError(x.message));
    }
    return api(isNew ? "/auth/register" : "/auth/login", body)
      .then((a) => {
        localStorage.setItem("auth", JSON.stringify(a));
        location.reload();
      })
      .catch((x) => setError(x.message));
  };

  return (
    <form onSubmit={submit} className="cup mx-auto mt-16 grid max-w-sm gap-3">
      <h1 className="text-3xl font-extrabold text-[#1f513b]">Hostel Mess Portal</h1>
      <p className="text-sm text-slate-600">Menus, feedback, food requests & AI insights</p>
      {isNew && !forgot && <input name="name" placeholder="Full Name" required />}
      <input name="email" type="email" placeholder="Email" required />
      {!forgot && (
        <input
          name="password"
          type="password"
          placeholder="Password (8+ characters)"
          minLength="8"
          maxLength="72"
          required
        />
      )}
      <button>{forgot ? "Send reset link" : isNew ? "Create account" : "Log in"}</button>
      {error && <p role="status" className="text-sm text-[#b23a2b]">{error}</p>}
      <div className="flex justify-between text-xs">
        {!isNew && (
          <button
            type="button"
            className="link"
            onClick={() => { setForgot(!forgot); setError(""); }}
          >
            {forgot ? "Back to log in" : "Forgot password?"}
          </button>
        )}
        {!forgot && (
          <button
            type="button"
            className="link ml-auto"
            onClick={() => { setNew(!isNew); setError(""); }}
          >
            {isNew ? "I have an account" : "Create account"}
          </button>
        )}
      </div>
    </form>
  );
}

function PasswordReset() {
  const [message, setMessage] = useState("");
  const token = new URLSearchParams(location.search).get("reset_token");
  const submit = (e) => {
    const data = values(e);
    if (data.password !== data.confirm_password) return setMessage("Passwords do not match.");
    api("/auth/password-reset/confirm", { token, password: data.password })
      .then((r) => {
        setMessage(r.message);
        history.replaceState(null, "", "/");
      })
      .catch((x) => setMessage(x.message));
  };

  return (
    <form onSubmit={submit} className="cup mx-auto mt-16 grid max-w-sm gap-3">
      <h1 className="text-2xl font-extrabold">Choose a new password</h1>
      <input name="password" type="password" placeholder="New password" minLength="8" maxLength="72" required />
      <input name="confirm_password" type="password" placeholder="Confirm password" minLength="8" maxLength="72" required />
      <button>Reset password</button>
      {message && <p role="status" className="text-sm">{message}</p>}
    </form>
  );
}

function App() {
  const auth = getAuth();
  const [tab, setTab] = useState("Today's Menu");

  if (new URLSearchParams(location.search).has("reset_token")) return <PasswordReset />;
  if (!auth) return <Login />;

  const isEditor = ["editor", "admin", "owner"].includes(auth.role);
  const isAdmin = ["admin", "owner"].includes(auth.role);
  const isOwner = auth.role === "owner";

  const pages = {
    "Today's Menu": <TodayView />,
    "Weekly Menu": <WeeklyView />,
    "Menu PDF": <MenuPdfView />,
    "Rate Meals": <RateMealsView />,
    "Food Requests": <FoodRequestsView />,
    "My Feedback": <MyFeedbackView />,
    "Ask AI": <AskView />,
    Preferences: <PreferencesView />,
    ...(isEditor && {
      "Upload PDF": <UploadPdfView />,
      "Edit Menu": <EditMenuView isAdmin={isAdmin} />,
      "Weekly Planner": <WeeklyPlannerView isAdmin={isAdmin} />,
      "Menu History": <MenuHistoryView />,
    }),
    ...(isAdmin && {
      Analytics: <AnalyticsView />,
      "Student Requests": <AdminRequestsView />,
      "AI Insights": <AIInsightsView />,
    }),
    ...(isOwner && {
      "Team & Mess": <OwnerPanelView />,
    }),
  };

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <div>
            <h1 className="text-lg font-extrabold text-[#1f513b]">Hostel Mess Management</h1>
            <p className="text-xs text-slate-500">
              Signed in as <b>{auth.name}</b> ({auth.role})
            </p>
          </div>
          <button type="button" className="secondary" onClick={logout}>
            Log out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-5xl p-4">
        <nav className="mb-5 flex flex-wrap gap-1.5">
          {Object.keys(pages).map((p) => (
            <button
              key={p}
              type="button"
              className={p === tab ? "" : "secondary"}
              onClick={() => setTab(p)}
            >
              {p}
            </button>
          ))}
        </nav>
        {pages[tab] || pages["Today's Menu"]}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
