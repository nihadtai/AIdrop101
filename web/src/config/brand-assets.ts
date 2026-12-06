/**
 * Central Brand & Asset Override Manifest
 * ---------------------------------------
 * Drop custom files into `web/public/brand/` at any time to override the
 * built-in geometric logo mark, procedural Three.js hero scene, or UI screenshots
 * without editing any React component.
 */

export const BRAND_CONFIG = {
  name: "ForzaDrop",
  tagline: "The pro dropshipping OS with a 6-agent launch crew",
  ctaPrimary: "Start now for free",
  supportEmail: "support@forzadrop.com",
  logoSvgPath: "/brand/logo.svg",
  logoVideoWebmPath: "/brand/logo-3d.webm",
  logoWebpFallbackPath: "/brand/logo-3d.webp",
  heroHeadlineVideoWebm: "/brand/hero-headline-3d.webm",
  heroHeadlineVideoMp4: "/brand/hero-headline-3d.mp4",
  heroHeadlinePoster: "/brand/hero-headline-3d-poster.webp",
  heroGlbPath: "/brand/hero.glb",
  screenshots: {
    dashboardHero: "/brand/dashboard-shot.webp",
    ugcSamples: [
      {
        title: "Portable Espresso — 9:16 UGC",
        src: "/static/media/rendered_ads/ugc11_9ef7ef_final.mp4",
        hook: "0–4s Talking Hook · Fal.ai 4K B-Roll",
        roas: "3.9x",
      },
      {
        title: "LED Neck Lamp — 9:16 UGC",
        src: "/static/media/rendered_ads/rendered_ugc_ad_1_a05264.mp4",
        hook: "0–4s Aysel UGC · ElevenLabs Voice",
        roas: "4.2x",
      },
    ],
  },
} as const;
