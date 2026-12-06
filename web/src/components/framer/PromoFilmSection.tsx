"use client";

import { useEffect, useRef, useState } from "react";
import { Film, Maximize2, Play, Volume2, VolumeX } from "lucide-react";

const PROMO_VIDEO_SRC = "/brand/forzadrop-promo.mp4";

const CHAPTERS = [
  { id: "01", label: "01 Prompt Hook" },
  { id: "02", label: "02 6-Agent Crew" },
  { id: "03", label: "03 7 HITL Gates" },
  { id: "04", label: "04 1688 dHash" },
  { id: "05", label: "05 AIDA & 9:16 UGC" },
  { id: "06", label: "06 Social & Meta Ads" },
];

export function PromoFilmSection() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [hasVideo, setHasVideo] = useState(false);
  const [muted, setMuted] = useState(true);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    fetch(PROMO_VIDEO_SRC, { method: "HEAD" })
      .then((r) => setHasVideo(r.ok))
      .catch(() => setHasVideo(false));
  }, []);

  const toggleSound = () => {
    const v = videoRef.current;
    if (!v) return;
    const next = !muted;
    v.muted = next;
    setMuted(next);
    if (v.paused) {
      v.play().catch(() => null);
      setPlaying(true);
    }
  };

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      v.play().catch(() => null);
      setPlaying(true);
    } else {
      v.pause();
      setPlaying(false);
    }
  };

  return (
    <section
      id="film"
      className="mx-auto max-w-[1200px] border-t border-[var(--border-hairline)] px-5 py-20"
    >
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#0099ff]/30 bg-[#0099ff]/10 px-2.5 py-0.5 font-mono-code text-[11px] text-[#66c2ff]">
            <Film size={12} /> 35S PRODUCT FILM
          </span>
          <h2 className="font-display mt-3 text-[32px] font-medium leading-[1.08] tracking-[-0.04em] text-white sm:text-[42px]">
            Launch with AI, keep human control
          </h2>
          <p className="mt-2 max-w-[600px] text-[14px] text-[var(--ink-secondary)]">
            From viral product discovery and 1688 visual factory matching to AIDA storefronts and 9:16 UGC creatives.
          </p>
        </div>

        {hasVideo && (
          <div className="flex items-center gap-2">
            <button type="button" onClick={toggleSound} className="btn-secondary !text-[12.5px]">
              {muted ? <VolumeX size={14} /> : <Volume2 size={14} />}
              {muted ? "Enable Sound" : "Mute"}
            </button>
            <button
              type="button"
              onClick={() => videoRef.current?.requestFullscreen?.().catch(() => null)}
              className="btn-secondary !px-3"
              aria-label="Fullscreen product film"
            >
              <Maximize2 size={14} />
            </button>
          </div>
        )}
      </div>

      {/* 16:9 Framer-style Cinema Stage */}
      <div className="mt-8 overflow-hidden rounded-[16px] border border-[var(--border-strong)] bg-[#040507] shadow-[0_0_80px_rgba(0,153,255,0.12)]">
        <div className="relative aspect-video w-full bg-black">
          {hasVideo ? (
            <>
              <video
                ref={videoRef}
                src={PROMO_VIDEO_SRC}
                autoPlay
                muted
                loop
                playsInline
                preload="metadata"
                onClick={togglePlay}
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
                className="h-full w-full cursor-pointer object-cover"
              />
              {!playing && (
                <button
                  type="button"
                  onClick={togglePlay}
                  aria-label="Play product film"
                  className="absolute inset-0 m-auto flex h-16 w-16 items-center justify-center rounded-full border border-white/25 bg-black/70 text-white backdrop-blur-md transition-transform hover:scale-105"
                >
                  <Play size={24} className="ml-1" />
                </button>
              )}
            </>
          ) : (
            <div className="flex h-full flex-col items-center justify-center bg-[radial-gradient(circle_at_50%_40%,rgba(0,153,255,0.18),transparent_60%),#000000] p-6 text-center">
              <div className="flex h-14 w-14 items-center justify-center rounded-full border border-[#0099ff]/40 bg-[#0099ff]/15 text-[#66c2ff]">
                <Play size={22} className="ml-0.5" />
              </div>
              <p className="mt-4 text-[15px] font-medium text-white">
                Product Launch Film Slot Ready
              </p>
              <p className="mt-1 max-w-[460px] font-mono-code text-[12px] text-white/55">
                Export your edited 16:9 video to <span className="text-[#66c2ff]">web/public/brand/forzadrop-promo.mp4</span> to activate auto-play here.
              </p>
            </div>
          )}
        </div>

        {/* Bottom Chapter Strip */}
        <div className="grid grid-cols-2 gap-px border-t border-[var(--border-hairline)] bg-[var(--border-hairline)] sm:grid-cols-6">
          {CHAPTERS.map((ch) => (
            <div
              key={ch.id}
              className="bg-[#08090c] px-3 py-2.5 font-mono-code text-[11px] text-white/60"
            >
              {ch.label}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
