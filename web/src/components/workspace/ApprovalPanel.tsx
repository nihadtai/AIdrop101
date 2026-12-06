"use client";

/**
 * HITL approval gate router for `/app` workspace.
 * Delegates each LangGraph `pending_approval.step` to its dedicated
 * ForzaDrop Framer/Graphite gate component under `./hitl/`.
 */

import { useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { postApprove } from "@/lib/pipelineApi";
import { GateShell } from "./hitl/GateShell";
import { ProductGate, SupplierGate } from "./hitl/ProductSupplierGates";
import { StageOneGate, StoreConfigGate, StorePreviewGate } from "./hitl/StoreStageGates";
import { CreativesGate, StudioGate } from "./hitl/StudioCreativesGates";

interface Props {
  pending: any;
  fallbackMessage?: string;
  targetCountry?: string;
  onDone: () => void | Promise<void>;
}

export function ApprovalPanel({ pending, fallbackMessage, targetCountry = "US", onDone }: Props) {
  const step: string = pending?.step || "review";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
  }, [step]);

  const submit = async (decision: string, extra: Record<string, any> = {}) => {
    setBusy(true);
    setError("");
    try {
      await postApprove({ decision, ...extra });
      await onDone();
    } catch (e: any) {
      setError(e?.message || "Approval failed");
    } finally {
      setBusy(false);
    }
  };

  const shared = { pending, fallbackMessage, busy, error, setError, submit };

  if (step === "product_approval") return <ProductGate {...shared} />;
  if (step === "supplier_approval") return <SupplierGate {...shared} targetCountry={targetCountry} />;
  if (step === "store_config_approval") return <StoreConfigGate {...shared} />;
  if (step === "store_approval") return <StorePreviewGate {...shared} />;
  if (step === "stage_one_decision") return <StageOneGate {...shared} />;
  if (step === "video_source_approval") return <StudioGate {...shared} />;
  if (step === "creatives_approval") return <CreativesGate {...shared} onDone={onDone} />;

  return (
    <GateShell
      step={step}
      backendMessage={pending?.message || fallbackMessage}
      error={error}
      footer={
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("rejected")}
            className="btn-secondary !border-red-500/35 !text-[12.5px] !text-[var(--status-danger-fg)]"
          >
            <XCircle size={14} /> Reject
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => submit("approved")}
            className="btn-blue !text-[12.5px]"
          >
            <CheckCircle2 size={14} /> Approve &amp; Continue
          </button>
        </>
      }
    >
      <p className="text-[13px] text-[var(--ink-secondary)]">
        Review the checkpoint details above and choose an action below to continue the pipeline.
      </p>
    </GateShell>
  );
}
