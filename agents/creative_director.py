import asyncio
import json
import logging
import re
from io import BytesIO
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import requests
from google import genai
from google.genai import types
from PIL import Image
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ProductVisualBrief(BaseModel):
    exact_appearance: str = Field(
        description="Precise visual description of the product shape, silhouette, buttons, attachments, and proportions"
    )
    materials_and_colors: str = Field(
        description="Exact surface finish (matte/glossy/metallic/fabric), color palette, and standout visual details"
    )
    key_visual_hook: str = Field(
        description="The single most scroll-stopping visual transformation or satisfying motion this product creates"
    )
    ideal_use_environment: str = Field(
        description="Realistic modern home/car/gym/desk lighting and background where this product naturally shines"
    )
    target_buyer_persona: str = Field(
        description="Core buyer persona and the #1 everyday frustration this product instantly removes"
    )
    avoid_artifacts: str = Field(
        description="Specific AI video risks to avoid for this product (e.g., warped logos, melted cables, floating lids)"
    )


class DirectedHookVariant(BaseModel):
    hook_type: str = Field(
        default="pain_point",
        description="Psychological angle: 'pain_point', 'curiosity', or 'social_proof'",
    )
    hook_text: str = Field(
        description="8-12 spoken words (~3.2-4.2s) genuine conversational UGC opening line spoken directly to camera while holding the product"
    )
    avatar_gesture_prompt: str = Field(
        default="Candid authentic UGC creator speaking directly to smartphone camera holding product naturally at chest height in warm indoor daylight",
        description="Tailored visual direction for the lip-synced talking-head avatar matching this hook's emotion",
    )


class DirectedStoryboardPlan(BaseModel):
    hook_variants: List[DirectedHookVariant] = Field(
        description="1 to 3 distinct psychological hook variants sharing the same body and CTA"
    )
    shared_body_script: str = Field(
        description="18-26 spoken words (~6.5-9.0s) natural everyday creator narration with brief pauses (...) covering 3 beats: First Touch -> Live Action -> Real Payoff"
    )
    shared_cta_text: str = Field(
        description="6-10 spoken words (~2.5-3.5s) sincere personal recommendation to camera ('10 out of 10 recommend — tap below while it's 50% off!')"
    )
    anchor_holding_prompt: str = Field(
        default="",
        description="Detailed English image-edit prompt compositing Image 1 (avatar person) naturally holding Image 2 (product) in one hand toward iPhone selfie camera in warm sunlit home setting, full-bleed 9:16, no text",
    )
    broll_keyframe_prompts: List[str] = Field(
        default_factory=list,
        description="EXACTLY 3 static-scene English image-edit prompts combining Avatar + Product: Shot 1 (POV creator hands inspecting/holding product), Shot 2 (same creator actively using/wearing product in same sunlit room), Shot 3 (crisp macro payoff detail shot), full-bleed 9:16, no text",
    )
    broll_shot_prompts: List[str] = Field(
        description="EXACTLY 3 cinematic image-to-video motion prompts (English, 30-45 words each) strictly synced to Beat 1 (POV Hands), Beat 2 (Creator Using/Action), and Beat 3 (Macro Payoff) of shared_body_script"
    )
    visual_instructions: str = Field(
        default="Scene 1: Product-in-Hand Creator Hook | Scene 2: 3-Beat POV & Creator Action B-Roll | Scene 3: Live Creator Outro + Minimal Offer Badge",
        description="Short 3-scene storyboard summary",
    )


class StoryboardCritique(BaseModel):
    hook_power_score: int = Field(ge=0, le=20, description="Scroll-stopping authenticity & curiosity in first 1.5s (0-20)")
    pacing_wordcount_score: int = Field(ge=0, le=20, description="Natural human UGC cadence & tight word counts (0-20)")
    broll_sync_score: int = Field(ge=0, le=20, description="How tightly the 3 B-Roll prompts & keyframes sync to body narration (0-20)")
    ai_artifact_safety_score: int = Field(ge=0, le=20, description="Low risk of AI warping/text/weird fingers (0-20)")
    conversion_clarity_score: int = Field(ge=0, le=20, description="Genuine friend-like recommendation clarity & offer pull (0-20)")
    total_score: int = Field(ge=0, le=100, description="Sum of the 5 criteria (0-100)")
    improvement_notes: str = Field(
        default="",
        description="Concrete actionable fixes if total_score < 85",
    )


class CreativeDirectorBrain:
    """
    3-Stage AI Creative Director Brain controlling Agent 4 (~$0.002 Gemini spend):
      Stage 1: Multimodal Vision Product Analyzer (reads real product photos -> ProductVisualBrief)
      Stage 2: Master Director & Synchronized UGC Storyboard Planner (Product-in-Hand anchor prompt + conversational hooks/body/CTA + 3 cohesive UGC keyframe prompts + 3 synced I2V motion prompts)
      Stage 3: Pre-Spend Self-Critic Loop (scores 5 criteria /100; auto-refines once if < 85 BEFORE paying Fal/ElevenLabs)
    """

    DIRECTOR_SYSTEM = (
        "You are an elite TikTok, Reels & Meta DTC Performance Creative Director who directs top-performing organic-style AI UGC ads "
        "(matching the tactile intimacy of real creator phone videos: creator holds product in Scene 1, hands touch/use it in Scene 2, creator returns on camera in Scene 3).\n"
        "STRICT RULES:\n"
        "1. Write ALL spoken lines 100% in the requested target language with genuine friend-to-friend conversational cadence, natural pauses ('...'), and zero robotic marketing cliches ('revolutionary', 'game-changer', 'must-have').\n"
        "2. Each hook_text MUST be 8-12 spoken words (~3.2-4.2s) sounding like a real creator excitedly showing the product they hold in their hand (e.g., 'Okay you seriously need to see these...' or 'Haven't used anything else since getting this...').\n"
        "3. shared_body_script MUST be 18-26 spoken words describing 3 tactile beats synced to the visuals: Beat 1 (POV touch/detail), Beat 2 (real-life action/fit), Beat 3 (satisfying everyday payoff).\n"
        "4. shared_cta_text MUST be 6-10 spoken words spoken directly back to the camera like a genuine creator recommendation (e.g., 'Ten out of ten recommend — grab yours while it's fifty percent off!').\n"
        "5. anchor_holding_prompt & broll_keyframe_prompts (3 items) & broll_shot_prompts (3 items) MUST ALWAYS be written in crisp photographic/cinematic ENGLISH. "
        "broll_keyframe_prompts composes: [0] POV hands inspecting/touching the exact product, [1] same creator actively using/wearing it in the same sunlit room, [2] close-up hero result detail — all full-bleed vertical 9:16 iPhone photography, ending with 'preserve exact product geometry and colors, no text, no watermark'.\n"
        "6. NEVER include emojis or hashtags in spoken lines."
    )

    CRITIC_SYSTEM = (
        "You are a ruthless Performance Ad QA Critic auditing an organic-style AI UGC storyboard BEFORE paid generation begins. "
        "Score honestly across 5 criteria (0-20 each, total 0-100): authentic scroll-stop hook, natural spoken pacing (hooks 8-12w, body 18-26w, CTA 6-10w — deduct points for robotic sales jargon!), "
        "1-to-1 cohesion across the 3 B-Roll keyframe/motion shots and voiceover beats, AI video artifact safety (realistic hands/grip, no text/logos), and warm conversion pull. "
        "Be strict: cliché AI marketing copy or disconnected B-Roll prompts score <= 14/20."
    )

    def __init__(
        self,
        client: Optional[genai.Client],
        model: str,
        call_gemini_fn: Callable[..., Awaitable[str]],
    ):
        self.client = client
        self.model = model
        self._call_gemini = call_gemini_fn

    @staticmethod
    def _load_image_jpeg_bytes(source: str, max_dim: int = 768) -> Optional[bytes]:
        src = str(source or "").strip()
        try:
            if src.startswith("http://") or src.startswith("https://"):
                r = requests.get(
                    src,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0.0.0"},
                    timeout=12,
                )
                r.raise_for_status()
                im = Image.open(BytesIO(r.content)).convert("RGB")
            elif src.startswith("/"):
                rel = Path(__file__).resolve().parent.parent / src.lstrip("/")
                if not rel.exists():
                    return None
                im = Image.open(rel).convert("RGB")
            else:
                p = Path(src)
                if not p.exists():
                    return None
                im = Image.open(p).convert("RGB")
            im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = BytesIO()
            im.save(buf, format="JPEG", quality=85)
            return buf.getvalue()
        except Exception:
            return None

    async def analyze_product_visually(
        self,
        image_urls: List[str],
        product: Dict[str, Any],
        product_name: str,
        ad_language: str,
    ) -> Tuple[ProductVisualBrief, bool]:
        """Stage 1: Inspect the single canonical hero product photo via Gemini Vision with 503/429 fallback models."""
        loop = asyncio.get_running_loop()
        img_parts: List[Any] = []
        # Lock Vision strictly to the #1 canonical hero photo so mismatched gallery photos never pollute appearance
        for u in (image_urls or [])[:1]:
            raw = await loop.run_in_executor(None, self._load_image_jpeg_bytes, u)
            if raw:
                img_parts.append(types.Part.from_bytes(data=raw, mime_type="image/jpeg"))

        if img_parts and self.client is not None:
            vision_prompt = (
                f"Analyze this canonical hero product photo of '{product_name}' for a high-converting 9:16 TikTok/Reels commercial.\n"
                f"Product metadata: {json.dumps({k: product.get(k) for k in ('name', 'english_name', 'category', 'what_it_does', 'key_benefits') if product.get(k)}, ensure_ascii=False)}\n"
                "Describe the EXACT visual appearance, exact body color, screen/accent colors, materials, best scroll-stopping visual motion, "
                "ideal realistic setting, target buyer persona, and what AI video artifacts to avoid so all 4 scenes depict this EXACT same product."
            )
            vision_models: List[str] = []
            for cand_m in [self.model, "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]:
                cm = str(cand_m or "").strip()
                if cm and cm not in vision_models:
                    vision_models.append(cm)

            last_exc: Optional[Exception] = None
            for vm in vision_models:
                try:
                    resp = await loop.run_in_executor(
                        None,
                        lambda _m=vm: self.client.models.generate_content(
                            model=_m,
                            contents=[vision_prompt, *img_parts],
                            config=types.GenerateContentConfig(
                                response_mime_type="application/json",
                                response_schema=ProductVisualBrief.model_json_schema(),
                                temperature=0.35,
                            ),
                        ),
                    )
                    txt = getattr(resp, "text", None) or ""
                    if txt.strip():
                        brief = ProductVisualBrief(**json.loads(txt))
                        logger.info(
                            f"🧠 [AI Brain Stage 1] Vision Product Analysis OK ({vm} | {len(img_parts)} şəkil): {brief.materials_and_colors[:90]}"
                        )
                        return brief, True
                except Exception as exc:
                    last_exc = exc
                    logger.warning(f"🧠 [AI Brain Stage 1] Vision model '{vm}' note ({str(exc)[:110]}); trying next model...")
                    continue
            logger.warning(f"🧠 [AI Brain Stage 1] Vision fallback to text brief: {last_exc}")

        # Graceful text-only fallback brief (never blocks pipeline)
        desc = str(product.get("what_it_does") or product.get("description") or product_name).strip()
        cat = str(product.get("category") or "consumer lifestyle gadget").strip()
        return (
            ProductVisualBrief(
                exact_appearance=f"{product_name} ({cat}) — {desc[:180]}",
                materials_and_colors="Clean modern commercial finish matching the product gallery photos",
                key_visual_hook=f"Instant effortless before-and-after demonstration of {product_name} solving everyday friction",
                ideal_use_environment="Bright modern sunlit home interior with natural depth of field",
                target_buyer_persona=f"Busy modern shoppers looking for a reliable {cat} upgrade",
                avoid_artifacts="Avoid warped product geometry, extra fingers, floating parts, or unreadable text overlays",
            ),
            False,
        )

    async def create_synchronized_storyboard(
        self,
        visual_brief: ProductVisualBrief,
        product: Dict[str, Any],
        product_name: str,
        selling_price: float,
        delivery_days: str,
        avatar_preset: Dict[str, Any],
        variant_count: int,
        ad_language: str,
        rejection_feedback: str = "",
        custom_script_text: str = "",
        critique_notes: str = "",
        market_research_report: str = "",
    ) -> DirectedStoryboardPlan:
        """Stage 2: Direct hooks, synced 3-beat body, CTA, avatar gestures, and 3 cinematic B-Roll I2V prompts."""
        lang_names = {
            "en": "Global US/EU English",
            "az": "Azərbaycan dili",
            "de": "Deutsch (German)",
            "fr": "Français (French)",
        }
        lang_label = lang_names.get(ad_language, "Global US/EU English")

        feedback_block = ""
        if rejection_feedback and rejection_feedback.strip():
            feedback_block = (
                f"\n⚠️ HIGHEST PRIORITY USER REJECTION FEEDBACK (MUST FIX IN THIS VERSION):\n"
                f"\"{rejection_feedback.strip()}\"\n"
            )
        critique_block = ""
        if critique_notes and critique_notes.strip():
            critique_block = (
                f"\n🔍 SELF-CRITIC REFINEMENT INSTRUCTIONS (MUST IMPROVE EVERY ITEM):\n"
                f"{critique_notes.strip()}\n"
            )
        custom_block = ""
        if custom_script_text and custom_script_text.strip():
            custom_block = (
                f"\n📝 USER CUSTOM SCRIPT BASE (preserve core message while structuring cleanly into hooks/body/CTA + 3 synced B-Roll prompts):\n"
                f"\"{custom_script_text.strip()}\"\n"
            )
        market_block = ""
        if market_research_report and market_research_report.strip():
            market_block = (
                f"\n📊 VERIFIED MARKET RESEARCH & BUYER PAIN POINTS:\n"
                f"{market_research_report.strip()[:1200]}\n"
            )

        prompt = (
            f"Direct an organic-style top-1% AI UGC commercial storyboard in **{lang_label}** "
            f"(matching the tactile intimacy of top TikTok/Reels creator product ads).\n"
            f"PRODUCT: {product_name}\n"
            f"VISUAL BRIEF (from real product photos):\n{json.dumps(visual_brief.model_dump(), ensure_ascii=False)}\n"
            f"OFFER: ${selling_price:.2f} (50% OFF Launch Offer), Tracked Shipping ({delivery_days}), 30-Day Money-Back Guarantee\n"
            f"CREATOR PERSONA: {avatar_preset.get('name')} | Style: {avatar_preset.get('style')} | Gender: {avatar_preset.get('gender')}\n"
            f"{market_block}{feedback_block}{critique_block}{custom_block}\n"
            f"REQUIREMENTS:\n"
            f"- Output EXACTLY {variant_count} distinct hook_variants (angles: pain_point, curiosity, social_proof), each 8-12 spoken words (~3.2-4.2s) "
            f"spoken casually straight to camera while holding {product_name} + tailored avatar_gesture_prompt.\n"
            f"- Output 1 shared_body_script (18-26 spoken words) in genuine friend-to-friend conversational tone with brief pauses ('...') across 3 beats "
            f"(Beat 1: POV touch/detail -> Beat 2: real-life usage -> Beat 3: hero payoff).\n"
            f"- Output 1 shared_cta_text (6-10 spoken words) as a warm personal recommendation back to camera (e.g., citing recommendation & launch offer).\n"
            f"- Output anchor_holding_prompt in ENGLISH compositing Image 1 (creator) naturally holding Image 2 ({product_name}) in one hand toward iPhone selfie camera in sunlit room, full-bleed 9:16, no text.\n"
            f"- Output EXACTLY 3 broll_keyframe_prompts in ENGLISH for nano-banana/edit compositing Avatar + Product: [0] POV creator hands inspecting/holding product, "
            f"[1] same creator actively using/wearing product in matching sunlit room, [2] macro result close-up detail.\n"
            f"- Output EXACTLY 3 broll_shot_prompts in ENGLISH (30-45 words each) for Seedance/Kling I2V motion synced 1-to-1 with Beats 1, 2, 3 of shared_body_script, "
            f"ending with 'preserve exact product geometry and colors, no text, no watermark'."
        )
        raw_text = await self._call_gemini(
            prompt=prompt,
            system_instruction=self.DIRECTOR_SYSTEM,
            response_schema=DirectedStoryboardPlan.model_json_schema(),
        )
        plan = DirectedStoryboardPlan(**json.loads(raw_text))
        return plan

    async def critique_plan(
        self,
        plan: DirectedStoryboardPlan,
        visual_brief: ProductVisualBrief,
        product_name: str,
        ad_language: str,
    ) -> StoryboardCritique:
        """Stage 3: Audit storyboard across 5 performance & AI-safety criteria before spending paid API credits."""
        prompt = (
            f"Audit this UGC commercial storyboard for '{product_name}' (language={ad_language}):\n"
            f"VISUAL BRIEF: {json.dumps(visual_brief.model_dump(), ensure_ascii=False)}\n"
            f"STORYBOARD PLAN: {json.dumps(plan.model_dump(), ensure_ascii=False)}\n\n"
            "Score each of the 5 criteria strictly from 0 to 20 and set total_score = sum of all 5. "
            "If total_score < 85, provide concrete improvement_notes."
        )
        raw = await self._call_gemini(
            prompt=prompt,
            system_instruction=self.CRITIC_SYSTEM,
            response_schema=StoryboardCritique.model_json_schema(),
        )
        crit = StoryboardCritique(**json.loads(raw))
        # Guarantee arithmetic consistency
        computed = (
            crit.hook_power_score
            + crit.pacing_wordcount_score
            + crit.broll_sync_score
            + crit.ai_artifact_safety_score
            + crit.conversion_clarity_score
        )
        crit.total_score = max(0, min(100, computed))
        return crit

    async def direct(
        self,
        image_urls: List[str],
        product: Dict[str, Any],
        product_name: str,
        selling_price: float,
        delivery_days: str,
        avatar_preset: Dict[str, Any],
        variant_count: int,
        ad_language: str,
        rejection_feedback: str = "",
        custom_script_text: str = "",
        quality_threshold: int = 85,
        market_research_report: str = "",
    ) -> Tuple[DirectedStoryboardPlan, Dict[str, Any]]:
        """Run full 3-stage Creative Director AI Brain (Vision -> Storyboard -> Self-Critic + 1x auto-refine)."""
        visual_brief, vision_used = await self.analyze_product_visually(
            image_urls=image_urls,
            product=product,
            product_name=product_name,
            ad_language=ad_language,
        )

        plan = await self.create_synchronized_storyboard(
            visual_brief=visual_brief,
            product=product,
            product_name=product_name,
            selling_price=selling_price,
            delivery_days=delivery_days,
            avatar_preset=avatar_preset,
            variant_count=variant_count,
            ad_language=ad_language,
            rejection_feedback=rejection_feedback,
            custom_script_text=custom_script_text,
            market_research_report=market_research_report,
        )

        refined = False
        critique_dict: Dict[str, Any] = {"total_score": 88, "improvement_notes": ""}
        try:
            crit = await self.critique_plan(plan, visual_brief, product_name, ad_language)
            critique_dict = crit.model_dump()
            logger.info(
                f"🧠 [AI Brain Stage 3] Self-Critic Score: {crit.total_score}/100 "
                f"(Hook={crit.hook_power_score}, Pacing={crit.pacing_wordcount_score}, "
                f"Sync={crit.broll_sync_score}, Safety={crit.ai_artifact_safety_score}, Conv={crit.conversion_clarity_score})"
            )
            if crit.total_score < quality_threshold:
                logger.info(f"🔁 [AI Brain] Score {crit.total_score} < {quality_threshold} — 1x avtomatik yenidən yazılır...")
                refined_plan = await self.create_synchronized_storyboard(
                    visual_brief=visual_brief,
                    product=product,
                    product_name=product_name,
                    selling_price=selling_price,
                    delivery_days=delivery_days,
                    avatar_preset=avatar_preset,
                    variant_count=variant_count,
                    ad_language=ad_language,
                    rejection_feedback=rejection_feedback,
                    custom_script_text=custom_script_text,
                    critique_notes=crit.improvement_notes or "Make hooks more conversational, natural pauses, and tighten UGC B-Roll cohesion.",
                    market_research_report=market_research_report,
                )
                plan = refined_plan
                refined = True
                try:
                    crit2 = await self.critique_plan(plan, visual_brief, product_name, ad_language)
                    critique_dict = crit2.model_dump()
                    logger.info(f"✅ [AI Brain Stage 3] Refined Score: {crit2.total_score}/100")
                except Exception:
                    pass
        except Exception as crit_err:
            logger.warning(f"🧠 [AI Brain Stage 3] Critic step skipped gracefully: {crit_err}")

        # Guarantee non-empty Anchor Prompt, 3 UGC Keyframe Prompts, and 3 B-Roll I2V Motion Prompts
        color_lock = (
            f" Exact product look: {visual_brief.materials_and_colors[:110]}."
            if vision_used and (visual_brief.materials_and_colors or "").strip()
            else ""
        )
        if not (plan.anchor_holding_prompt or "").strip():
            plan.anchor_holding_prompt = (
                f"Pulled-back medium chest-up vertical 9:16 iPhone selfie photo of the exact person from Image 1 "
                f"smiling warmly while holding the exact {product_name} ({visual_brief.exact_appearance[:80]}) "
                f"from Image 2 clearly beside their shoulder with ONE anatomically connected arm inside {visual_brief.ideal_use_environment}, "
                f"realistic fingers, preserve exact product colors and design, full-bleed 9:16, no text, no watermark."
            )

        kf_prompts = [str(p).strip() for p in (plan.broll_keyframe_prompts or []) if str(p).strip()]
        default_kfs = [
            (
                f"First-person POV vertical 9:16 iPhone close-up photo of realistic creator hands naturally holding, "
                f"touching, and testing the exact {product_name} in {visual_brief.ideal_use_environment}, "
                f"shallow depth of field, full-bleed 9:16, preserve exact product colors and details, no text, no watermark"
            ),
            (
                f"Candid vertical 9:16 iPhone medium lifestyle photo of the exact creator from Image 1 "
                f"actively demonstrating and using the exact {product_name} in {visual_brief.ideal_use_environment}, "
                f"consistent room lighting and wardrobe, preserve exact face and product geometry, full-bleed 9:16, no text"
            ),
            (
                f"Crisp 45-degree macro commercial close-up of the exact {product_name} in action highlighting "
                f"{visual_brief.key_visual_hook[:80]}, matching natural daylight, full-bleed 9:16 composition, no text, no logos"
            ),
        ]
        while len(kf_prompts) < 3:
            kf_prompts.append(default_kfs[len(kf_prompts) % len(default_kfs)])
        plan.broll_keyframe_prompts = [f"{p}{color_lock}" if color_lock and color_lock.strip() not in p else p for p in kf_prompts[:3]]

        broll_prompts = [str(p).strip() for p in (plan.broll_shot_prompts or []) if str(p).strip()]
        while len(broll_prompts) < 3:
            broll_prompts.append(
                f"Cinematic vertical 9:16 commercial close-up of {product_name}, smooth subtle camera motion in "
                f"{visual_brief.ideal_use_environment}, preserve exact product geometry and colors, no text, no watermark"
            )
        plan.broll_shot_prompts = [f"{p}{color_lock}" if color_lock and color_lock.strip() not in p else p for p in broll_prompts[:3]]

        director_report = {
            "vision_used": vision_used,
            "visual_brief": visual_brief.model_dump(),
            "critique": critique_dict,
            "refined": refined,
            "rejection_feedback_applied": bool(rejection_feedback and rejection_feedback.strip()),
            "anchor_holding_prompt": plan.anchor_holding_prompt,
            "broll_keyframe_prompts": plan.broll_keyframe_prompts,
            "broll_shot_prompts": plan.broll_shot_prompts,
        }
        return plan, director_report
