import Link from "next/link";
import { BRAND_CONFIG } from "@/config/brand-assets";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-black px-5 text-center text-white">
      <div className="font-mono-code text-[12px] text-[#0099ff]">ERROR 404</div>
      <h1 className="mt-3 font-display text-[42px] font-medium tracking-[-0.04em]">
        Page not found
      </h1>
      <p className="mt-2 max-w-[420px] text-[14px] text-white/60">
        The route you requested does not exist in {BRAND_CONFIG.name}. Return to the homepage or open your workspace.
      </p>
      <div className="mt-6 flex gap-3">
        <Link href="/" className="btn-primary">
          Back to home
        </Link>
        <Link href="/app" className="btn-secondary">
          Open /app workspace
        </Link>
      </div>
    </div>
  );
}
