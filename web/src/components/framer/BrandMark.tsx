"use client";

import { useEffect, useState } from "react";
import { BRAND_CONFIG } from "@/config/brand-assets";

const ASPECT_RATIO = 340 / 202; // Natural uncropped FD 3D mark ratio (~1.68:1)

export function BrandMark({ size = 24 }: { size?: number }) {
  const [mode, setMode] = useState<"video" | "webp" | "svg">("video");
  const width = Math.round(size * ASPECT_RATIO);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      if (reduced) {
        setMode("webp");
      }
    }
  }, []);

  if (mode === "video") {
    return (
      <video
        autoPlay
        loop
        muted
        playsInline
        preload="auto"
        width={width}
        height={size}
        aria-hidden="true"
        onError={() => setMode("webp")}
        style={{ width, height: size }}
        className="shrink-0 object-contain pointer-events-none select-none"
      >
        <source src={`${BRAND_CONFIG.logoVideoWebmPath}?v=3`} type="video/webm" />
      </video>
    );
  }

  if (mode === "webp") {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={`${BRAND_CONFIG.logoWebpFallbackPath}?v=3`}
        alt={BRAND_CONFIG.name}
        width={width}
        height={size}
        onError={() => setMode("svg")}
        style={{ width, height: size }}
        className="shrink-0 object-contain"
      />
    );
  }

  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M4 3H20V9H12L4 3Z" fill="currentColor" />
      <path d="M4 9H12L20 15H4V9Z" fill="currentColor" fillOpacity="0.82" />
      <path d="M4 15H12V21L4 15Z" fill="#0099ff" />
    </svg>
  );
}
