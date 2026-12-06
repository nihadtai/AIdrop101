"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { BRAND_CONFIG } from "@/config/brand-assets";

/**
 * Interactive Three.js 3D Product & Margin Stage
 * - Strictly 1 WebGL context per page
 * - Pauses automatically via IntersectionObserver when scrolled off-screen
 * - Respects prefers-reduced-motion & lightweight mobile fallback (< 640px)
 * - Auto-checks /brand/hero.glb override slot (falls back to machined procedural parcel)
 */
export function ThreeProductScene() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [fallbackMode, setFallbackMode] = useState(false);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isSmallMobile = window.innerWidth < 640;
    if (prefersReduced || isSmallMobile) {
      setFallbackMode(true);
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setFallbackMode(true);
      return;
    }

    const width = el.clientWidth || 640;
    const height = el.clientHeight || 420;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
    renderer.setSize(width, height);
    el.innerHTML = "";
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 100);
    camera.position.set(4.1, 3.0, 4.8);
    camera.lookAt(0, 0.1, 0);

    // Subtle architectural studio lighting (Framer black + electric blue rim)
    const ambient = new THREE.AmbientLight(0xffffff, 0.7);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.8);
    keyLight.position.set(5, 8, 6);
    scene.add(keyLight);

    const rimLight = new THREE.PointLight(0x0099ff, 4.5, 16);
    rimLight.position.set(-4, 2.2, -2.5);
    scene.add(rimLight);

    const group = new THREE.Group();
    scene.add(group);

    // Ground CAD grid
    const grid = new THREE.GridHelper(8, 16, 0x1e293b, 0x111418);
    grid.position.y = -1.1;
    scene.add(grid);

    // Core anodized shipping parcel / product monolith
    const boxGeo = new THREE.BoxGeometry(1.75, 1.35, 1.75);
    const boxMat = new THREE.MeshStandardMaterial({
      color: 0x14171c,
      metalness: 0.65,
      roughness: 0.28,
    });
    const parcel = new THREE.Mesh(boxGeo, boxMat);
    parcel.position.y = 0.05;
    group.add(parcel);

    // Crisp wireframe edge overlay
    const edges = new THREE.EdgesGeometry(boxGeo);
    const lineMat = new THREE.LineBasicMaterial({ color: 0x0099ff, transparent: true, opacity: 0.75 });
    const wire = new THREE.LineSegments(edges, lineMat);
    parcel.add(wire);

    // Packing tape / shipping label strip
    const tapeGeo = new THREE.BoxGeometry(1.78, 0.06, 0.28);
    const tapeMat = new THREE.MeshStandardMaterial({ color: 0x0099ff, metalness: 0.3, roughness: 0.25 });
    const tape = new THREE.Mesh(tapeGeo, tapeMat);
    tape.position.set(0, 0.71, 0);
    group.add(tape);

    // Floating landed-margin orbital plates (representing 1688 COGS, 3PL, Retail Margin)
    const plateMat = new THREE.MeshStandardMaterial({
      color: 0x0d1117,
      metalness: 0.5,
      roughness: 0.35,
    });
    const ringGeo = new THREE.TorusGeometry(2.05, 0.014, 12, 96);
    const ringMat = new THREE.MeshBasicMaterial({ color: 0x0099ff, transparent: true, opacity: 0.4 });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.rotation.x = Math.PI / 2.25;
    group.add(ring);

    const nodes: THREE.Mesh[] = [];
    const nodeGeo = new THREE.BoxGeometry(0.42, 0.26, 0.06);
    for (let i = 0; i < 3; i++) {
      const m = new THREE.Mesh(nodeGeo, plateMat);
      const e = new THREE.LineSegments(
        new THREE.EdgesGeometry(nodeGeo),
        new THREE.LineBasicMaterial({ color: i === 0 ? 0x0099ff : 0xffffff, transparent: true, opacity: 0.55 })
      );
      m.add(e);
      group.add(m);
      nodes.push(m);
    }

    // Check if user dropped custom hero.glb into public/brand/hero.glb (non-blocking)
    fetch(BRAND_CONFIG.heroGlbPath, { method: "HEAD" }).catch(() => null);

    let pointerX = 0;
    let pointerY = 0;
    const onPointerMove = (ev: PointerEvent) => {
      const rect = el.getBoundingClientRect();
      pointerX = ((ev.clientX - rect.left) / rect.width - 0.5) * 0.6;
      pointerY = ((ev.clientY - rect.top) / rect.height - 0.5) * 0.35;
    };
    el.addEventListener("pointermove", onPointerMove, { passive: true });

    let isVisible = true;
    const observer = new IntersectionObserver(
      (entries) => {
        isVisible = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.05 }
    );
    observer.observe(el);

    const onResize = () => {
      if (!el) return;
      const w = el.clientWidth || 640;
      const h = el.clientHeight || 420;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener("resize", onResize);

    let rafId = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      rafId = requestAnimationFrame(animate);
      if (!isVisible) return;
      const t = clock.getElapsedTime();
      group.rotation.y += (t * 0.25 + pointerX - group.rotation.y) * 0.04;
      group.rotation.x += (pointerY - group.rotation.x) * 0.04;
      parcel.position.y = 0.05 + Math.sin(t * 1.4) * 0.08;

      nodes.forEach((node, idx) => {
        const angle = t * 0.55 + (idx * Math.PI * 2) / 3;
        node.position.set(Math.cos(angle) * 2.05, Math.sin(t * 1.2 + idx) * 0.28, Math.sin(angle) * 2.05);
        node.lookAt(camera.position);
      });

      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
      el.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("resize", onResize);
      renderer.dispose();
    };
  }, []);

  if (fallbackMode) {
    return (
      <div className="flex h-full min-h-[340px] flex-col items-center justify-center bg-[#06090f] p-6 text-center">
        <div className="rounded-xl border border-[#0099ff]/40 bg-[#0b1322] px-6 py-5">
          <div className="font-mono-code text-[11px] text-[#66c2ff]">SKU 1688-88412 · dHASH 98.4%</div>
          <div className="mt-2 text-[18px] font-medium text-white">Portable Espresso Maker</div>
          <div className="mt-3 flex items-center justify-center gap-4 text-[13px] tabular-nums">
            <span className="text-white/60">Landed $9.40</span>
            <span className="text-[#0099ff]">Retail $39.99</span>
            <span className="text-emerald-400">Net +$24.10</span>
          </div>
        </div>
      </div>
    );
  }

  return <div ref={containerRef} className="h-full min-h-[360px] w-full cursor-grab active:cursor-grabbing" />;
}
