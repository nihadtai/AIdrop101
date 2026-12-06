"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Lock, Mail, Sparkles, User, X } from "lucide-react";
import { BrandMark } from "./BrandMark";
import { BRAND_CONFIG } from "@/config/brand-assets";

export interface AuthModalProps {
  open: boolean;
  initialMode?: "register" | "login";
  initialNiche?: string;
  onClose: () => void;
}

export function AuthModal({
  open,
  initialMode = "register",
  initialNiche = "",
  onClose,
}: AuthModalProps) {
  const router = useRouter();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<"register" | "login">(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  // Safari fallback for light-dismiss when clicking backdrop outside dialog box
  const handleDialogClick = (e: React.MouseEvent<HTMLDialogElement>) => {
    if (e.target === dialogRef.current) {
      onClose();
    }
  };

  const redirectToWorkspace = () => {
    const target = initialNiche
      ? `/app?niche=${encodeURIComponent(initialNiche)}`
      : "/app";
    onClose();
    router.push(target);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const endpoint = mode === "register" ? "/api/auth/register" : "/api/auth/login";
      const payload =
        mode === "register"
          ? { email, password, full_name: fullName, workspace_name: workspaceName }
          : { email, password };

      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data?.detail || "Authentication failed. Please check your details.");
        return;
      }
      redirectToWorkspace();
    } catch {
      setError("Could not reach ForzaDrop backend on :8000. Ensure FastAPI is running.");
    } finally {
      setLoading(false);
    }
  };

  const handleInstantSandbox = async () => {
    setError("");
    setLoading(true);
    try {
      const res = await fetch("/api/auth/demo-guest", {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        setError("Could not initialize sandbox workspace.");
        return;
      }
      redirectToWorkspace();
    } catch {
      setError("Backend offline. Start FastAPI with ./start-saas.ps1 and try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      closedby="any"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={handleDialogClick}
      className="framer-dialog"
      aria-labelledby="auth-dialog-title"
    >
      <div className="p-6">
        <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-4">
          <div className="flex items-center gap-2.5">
            <BrandMark size={18} />
            <span className="text-[14px] font-medium tracking-tight">{BRAND_CONFIG.name}</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--ink-secondary)] hover:bg-white/10 hover:text-white"
          >
            <X size={16} />
          </button>
        </div>

        <div className="mt-5">
          <h2 id="auth-dialog-title" className="font-display text-[22px] font-medium tracking-[-0.03em]">
            {mode === "register" ? "Start now for free" : "Sign in to your workspace"}
          </h2>
          <p className="mt-1.5 text-[13px] text-[var(--ink-secondary)]">
            {mode === "register"
              ? "Free Trial includes 3 AI pipelines, 3 9:16 UGC videos, and live 172-store Trend Radar."
              : "Resume your isolated LangGraph pipeline, 3PL monitor, and encrypted API keys."}
          </p>
          {initialNiche && (
            <div className="mt-3 flex items-center gap-2 rounded-lg border border-[#0099ff]/30 bg-[#0099ff]/10 px-3 py-2 text-[12px] text-[#7cc8ff]">
              <Sparkles size={14} />
              <span>Queued launch prompt: &ldquo;{initialNiche}&rdquo;</span>
            </div>
          )}
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-3.5">
          {mode === "register" && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[12px] text-[var(--ink-secondary)]">Full name</label>
                <div className="relative">
                  <User size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-tertiary)]" />
                  <input
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Alex Carter"
                    className="w-full rounded-lg border border-[var(--border-hairline)] bg-[#050505] py-2 pl-8 pr-3 text-[13px] text-white outline-none focus:border-[#0099ff]"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block text-[12px] text-[var(--ink-secondary)]">Store workspace</label>
                <input
                  type="text"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  placeholder="Nova Dropship"
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[#050505] px-3 py-2 text-[13px] text-white outline-none focus:border-[#0099ff]"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-[12px] text-[var(--ink-secondary)]">Work email</label>
            <div className="relative">
              <Mail size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-tertiary)]" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@store.com"
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[#050505] py-2 pl-8 pr-3 text-[13px] text-white outline-none focus:border-[#0099ff]"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[12px] text-[var(--ink-secondary)]">Password</label>
            <div className="relative">
              <Lock size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-tertiary)]" />
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 6 characters"
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[#050505] py-2 pl-8 pr-3 text-[13px] text-white outline-none focus:border-[#0099ff]"
              />
            </div>
          </div>

          {error && (
            <p className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-[12px] text-red-300">
              {error}
            </p>
          )}

          <button type="submit" disabled={loading} className="btn-primary w-full py-2.5">
            {loading
              ? "Preparing workspace..."
              : mode === "register"
                ? BRAND_CONFIG.ctaPrimary
                : "Sign in"}
            {!loading && <ArrowRight size={14} />}
          </button>
        </form>

        <div className="my-4 flex items-center gap-3 text-[11px] text-[var(--ink-tertiary)]">
          <div className="h-px flex-1 bg-[var(--border-hairline)]" />
          <span>OR</span>
          <div className="h-px flex-1 bg-[var(--border-hairline)]" />
        </div>

        <button
          type="button"
          disabled={loading}
          onClick={handleInstantSandbox}
          className="btn-secondary w-full py-2.5 text-[13px]"
        >
          Launch instant 1-click Free Sandbox
        </button>

        <div className="mt-4 text-center text-[12px] text-[var(--ink-secondary)]">
          {mode === "register" ? (
            <>
              Already have a workspace?{" "}
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError("");
                }}
                className="text-white underline-offset-2 hover:underline"
              >
                Log in
              </button>
            </>
          ) : (
            <>
              New to {BRAND_CONFIG.name}?{" "}
              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setError("");
                }}
                className="text-white underline-offset-2 hover:underline"
              >
                Start now for free
              </button>
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}
