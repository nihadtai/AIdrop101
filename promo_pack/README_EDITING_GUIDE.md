# ForzaDrop AI — Variant B Tanıtım Videosu Montaj Təlimatı (35s, 16:9)

Bu paket referans videonun (**Framer Agents** — 16:9, `#000000` pure black + `#0099ff` glow, sürətli 3D/macro zoom keçidləri) vizual dilinə uyğun olaraq **forzadrop.com** üçün hazırlanmışdır.

## Qovluq Strukturu (`promo_pack/`)
- `01_VOICEOVER/forzadrop_vo_en.mp3` — ElevenLabs studio diktor səsi (`EN`)
- `02_UI_CAPTURES/*.png` — Canlı `1920×1080` landing page və `/app` 6-agent workspace ekran kadrları
- `03_BRAND_ASSETS/` — `01_prompt_hook_1080p.png`, `02_outro_forzadrop_1080p.png`, `03_forzadrop_mark_1080p.png`
- `04_SFX/` — `typing_burst.wav`, `ui_click.wav`, `whoosh.wav`
- `storyboard_forzadrop.json` — Saniyə-saniyə səhnə xəritəsi

---

## Timeline & Montaj Addımları (CapCut / After Effects / Screen Studio)

1. **Layihə Ayarları:** `1920×1080` (16:9), `60 fps`, arxa fon `#000000`.
2. **Audio Track-lər:**
   - **Track A1 (VO):** `01_VOICEOVER/forzadrop_vo_en.mp3`-i `00:00.2`-dən qoyun.
   - **Track A2 (Musiqi):** Öz seçdiyiniz 35–40 saniyəlik upbeat elektron/synth fon musiqisini əlavə edin; VO danışarkən səsi `-18 dB` (ducking), `00:31` outro hissəsində isə qısa beat-drop edin.
   - **Track A3 (SFX):**
     - `00:00.4` → `typing_burst.wav`
     - `00:04.0`, `00:15.0` → `whoosh.wav`
     - `00:10.5`, `00:26.5` → `ui_click.wav`
3. **Vizual Kadrlar (7 Səhnə):**
   - **00:00–00:04 (Hook):** `03_BRAND_ASSETS/01_prompt_hook_1080p.png` → `100% → 112%` yavaş zoom-in, yazının üstündə maska ilə typing effekti.
   - **00:04–00:10 (Workspace):** `02_UI_CAPTURES/02_app_pipeline_dark.png` + `01_landing_hero_canvas.png` → 3D perspektiv tilt + kənarına `#0099ff` Drop Shadow Glow (`Blur 45px, Opacity 40%`).
   - **00:10–00:15 (HITL Control):** `02_app_pipeline_dark.png` üzərində **6-Stage Strip** və **Trend Radar** (`03_app_radar.png`) hissəsinə macro zoom (`145%`).
   - **00:15–00:20 (1688 dHash & 3PL):** `04_app_sourcing_3pl.png` → sürətli slide-up keçidi.
   - **00:20–00:26 (Store & 9:16 UGC):** `05_app_store_catalog.png` → `06_app_ugc_studio.png` → `00_landing_ugc_showcase.png` (hər biri ~2 san, kəskin motion-blur keçid).
   - **00:26–00:31 (Social & Meta Ads):** `07_app_social_postiz.png` + `08_app_meta_ads.png` yan-yana / sürətli kəsik.
   - **00:31–00:35 (Outro):** `03_BRAND_ASSETS/02_outro_forzadrop_1080p.png` (`forzadrop.com` typing) → `03_forzadrop_mark_1080p.png` (fade-out).

---

## Final Faylı Sayta Yerləşdirmə
Montajı bitirdikdən sonra videonu **H.264 `.mp4`** (`1920×1080`) formatında ixrac edib bu yola qoyun:

```text
e:\Antigravity\agents\metagpt\ecommerce-agent\web\public\brand\apexcart-promo.mp4
```

Landing page-də (`http://localhost:3000/`) **Product Film** bölməsi bu faylı avtomatik oxuyub göstərəcək.
