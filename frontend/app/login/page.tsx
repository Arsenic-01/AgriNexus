"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuthStore } from "@/stores/authStore";
import type { UserProfile } from "@/types/agrinexus";

export default function LoginPage() {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("demo@agrinexus.local");
  const [password, setPassword] = useState("AgriNexus2026!");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const endpoint =
        mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const body =
        mode === "login"
          ? { email, password }
          : { email, password, full_name: fullName };
      const res = await apiFetch<{ access_token: string; user: UserProfile }>(
        endpoint,
        { method: "POST", body: JSON.stringify(body) },
      );
      setSession(res.access_token, res.user);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="panel w-full max-w-md p-6 space-y-5">
        <div className="space-y-1">
          <div className="text-xs font-semibold uppercase tracking-wider text-agri-600">
            VIT Pune · CSE (AI &amp; ML) · Group 15
          </div>
          <h1 className="text-xl font-semibold">Apollo AgriNexus</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Digital Twin &amp; Water Ledger — Reliability-Aware Multi-Field
            Irrigation DSS
          </p>
        </div>

        <div className="flex border border-[var(--border)] rounded overflow-hidden text-xs font-medium">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`flex-1 py-2 ${mode === "login" ? "bg-agri-600 text-white" : "bg-[var(--surface-muted)]"}`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`flex-1 py-2 ${mode === "register" ? "bg-agri-600 text-white" : "bg-[var(--surface-muted)]"}`}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          {mode === "register" && (
            <div>
              <label className="block text-xs font-medium mb-1">
                Full Name
              </label>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Vedant Bhor"
                className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm"
                required
              />
            </div>
          )}
          <div>
            <label className="block text-xs font-medium mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm"
              required
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-sm"
              required
            />
          </div>

          {error && (
            <div className="rounded border border-red-400 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs text-red-700 dark:text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded bg-agri-600 py-2 text-sm font-medium text-white hover:bg-agri-700 disabled:opacity-50"
          >
            {loading
              ? "Authenticating..."
              : mode === "login"
                ? "Sign In"
                : "Register & Initialize Farm"}
          </button>
        </form>
      </div>
    </div>
  );
}
