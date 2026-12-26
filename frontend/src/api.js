import { useState, useEffect, createElement, Fragment } from "react";

export const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

export function getAuth() {
  return JSON.parse(localStorage.getItem("auth") || "null");
}

export function logout() {
  localStorage.removeItem("auth");
  location.reload();
}

export async function api(path, body, method = body ? "POST" : "GET") {
  const auth = getAuth();
  const res = await fetch(API + path, {
    method,
    body: body ? JSON.stringify(body) : undefined,
    headers: {
      "Content-Type": "application/json",
      ...(auth && { Authorization: "Bearer " + auth.token }),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && auth) logout();
  if (!res.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Check the values and try again");
  }
  return data;
}

export async function apiUpload(path, formData, method = "POST") {
  const auth = getAuth();
  const res = await fetch(API + path, {
    method,
    body: formData,
    headers: auth ? { Authorization: "Bearer " + auth.token } : {},
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && auth) logout();
  if (!res.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Upload failed");
  }
  return data;
}

export async function fetchBlobWithAuth(path) {
  const auth = getAuth();
  const res = await fetch(API + path, {
    headers: auth ? { Authorization: "Bearer " + auth.token } : {},
  });
  if (res.status === 401 && auth) logout();
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "Download failed");
  }
  return await res.blob();
}

export function values(e) {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.target));
}

export function useData(path) {
  const [state, set] = useState({ loading: true, data: [] });
  const load = () => {
    set((s) => ({ ...s, loading: true, error: undefined }));
    api(path)
      .then((data) => set({ loading: false, data }))
      .catch((e) => set({ loading: false, data: [], error: e.message }));
  };
  useEffect(() => {
    load();
  }, [path]);
  return { ...state, load };
}

export const Status = ({ q, emptyText = "No records found." }) =>
  createElement(
    Fragment,
    null,
    q.loading && createElement("p", { role: "status", className: "text-sm text-slate-600" }, "Loading…"),
    !q.loading && q.error && createElement("p", { role: "alert", className: "text-sm text-[#b23a2b]" }, q.error),
    !q.loading && !q.error && Array.isArray(q.data) && !q.data.length &&
      createElement("p", { className: "text-sm text-slate-600" }, emptyText)
  );

export const FEEDBACK_TAGS = [
  "too spicy",
  "too oily",
  "cold food",
  "undercooked",
  "good taste",
  "insufficient quantity",
  "fresh & hygienic",
  "poor hygiene",
  "bland",
];

export const REQUEST_CATEGORIES = [
  { value: "add_dish", label: "Add Dish" },
  { value: "replace_dish", label: "Replace Dish" },
  { value: "preparation_taste", label: "Preparation / Taste" },
  { value: "quantity", label: "Food Quantity" },
  { value: "variety", label: "More Variety" },
  { value: "breakfast_snacks", label: "Improve Breakfast / Snacks" },
  { value: "special_healthy", label: "Special / Healthy Option" },
];

export const STATUS_COLORS = {
  pending: "bg-amber-100 text-amber-800",
  under_review: "bg-blue-100 text-blue-800",
  accepted: "bg-emerald-100 text-emerald-800",
  rejected: "bg-rose-100 text-rose-800",
  implemented: "bg-purple-100 text-purple-800",
  draft: "bg-amber-100 text-amber-800",
  published: "bg-emerald-100 text-emerald-800",
  archived: "bg-slate-200 text-slate-700",
};
