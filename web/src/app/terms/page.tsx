import Link from "next/link";
import { BRAND_CONFIG } from "@/config/brand-assets";

export default function TermsPage() {
  return (
    <div className="min-h-screen bg-black px-5 py-16 text-white">
      <div className="mx-auto max-w-[760px]">
        <Link href="/" className="text-[13px] text-[#0099ff] hover:underline">
          ← Back to {BRAND_CONFIG.name}
        </Link>
        <h1 className="mt-6 font-display text-[36px] font-medium tracking-[-0.03em]">
          Terms of Service
        </h1>
        <p className="mt-2 text-[13px] text-white/50">Effective Date: November 2026</p>

        <div className="mt-8 space-y-6 text-[14px] leading-relaxed text-white/75">
          <section>
            <h2 className="text-[16px] font-medium text-white">1. Service Scope</h2>
            <p className="mt-2">
              {BRAND_CONFIG.name} provides multi-tenant AI automation for product discovery, supplier sourcing, storefront publishing, UGC video rendering, and ad campaign blueprinting. You retain full ownership of stores, catalogs, and creative assets generated in your workspace.
            </p>
          </section>
          <section>
            <h2 className="text-[16px] font-medium text-white">2. Workspace Quotas &amp; Billing</h2>
            <p className="mt-2">
              Each workspace operates under its selected plan quota (Free Trial, Starter, Growth Pro, or Agency). Paid plans renew monthly or annually and may be canceled anytime from Workspace Settings.
            </p>
          </section>
          <section>
            <h2 className="text-[16px] font-medium text-white">3. Third-Party Integrations</h2>
            <p className="mt-2">
              Connecting third-party accounts (Shopify, 1688, CJ Dropshipping, AliExpress, Fal.ai, ElevenLabs, Postiz, Meta Ads) is subject to those providers&apos; terms. You are responsible for reviewing outputs at Human-in-the-Loop approval gates before publishing.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
