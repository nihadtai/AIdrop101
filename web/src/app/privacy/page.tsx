import Link from "next/link";
import { BRAND_CONFIG } from "@/config/brand-assets";

export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-black px-5 py-16 text-white">
      <div className="mx-auto max-w-[760px]">
        <Link href="/" className="text-[13px] text-[#0099ff] hover:underline">
          ← Back to {BRAND_CONFIG.name}
        </Link>
        <h1 className="mt-6 font-display text-[36px] font-medium tracking-[-0.03em]">
          Privacy Policy &amp; Security
        </h1>
        <p className="mt-2 text-[13px] text-white/50">Effective Date: November 2026</p>

        <div className="mt-8 space-y-6 text-[14px] leading-relaxed text-white/75">
          <section>
            <h2 className="text-[16px] font-medium text-white">1. Multi-Tenant Isolation</h2>
            <p className="mt-2">
              Every registered account receives an isolated workspace ID bound to an HttpOnly JWT session cookie. Pipeline runs, logs, orders, and generated media are scoped strictly to your tenant workspace.
            </p>
          </section>
          <section>
            <h2 className="text-[16px] font-medium text-white">2. Encrypted API Keys (Fernet KMS)</h2>
            <p className="mt-2">
              Integration credentials saved in Settings are encrypted at rest using symmetric Fernet encryption and returned to the browser exclusively in masked format. Passwords are hashed using constant-time scrypt.
            </p>
          </section>
          <section>
            <h2 className="text-[16px] font-medium text-white">3. Data Deletion &amp; Contact</h2>
            <p className="mt-2">
              You may request complete workspace deletion at any time by contacting {BRAND_CONFIG.supportEmail}.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
