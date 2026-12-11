/**
 * Large, crisp thinking orb for the hero. `<ThinkingOrb>` ships two tuned sizes (64 and 20 px) and sizes
 * its canvas to them, so scaling it up with CSS blurs the dots. This paints the same 64-px design through
 * the package's own exported engine (`resolvePreset` + `MODE_DRAWS`) at the displayed size instead.
 * Same behaviour as the package: static frame under reduced motion, paused offscreen and in hidden tabs.
 */
import { useEffect, useRef } from "react";
import { MODE_DRAWS, resolvePreset, type OrbState } from "thinking-orbs";

import { usePrefersReducedMotion } from "../../motion";

const DESIGN = 64 as const;

export function HeroOrb({ state = "connecting", className }: { state?: OrbState; className?: string }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const reduced = usePrefersReducedMotion();

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const { mode, speed, opts } = resolvePreset(state, DESIGN);
    const draw = MODE_DRAWS[mode];
    let cssSize = 0;
    let scale = 1;

    const resize = () => {
      cssSize = canvas.clientWidth || 320;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.width = Math.round(cssSize * dpr);
      canvas.height = Math.round(cssSize * dpr);
      scale = (cssSize * dpr) / DESIGN;
    };
    const paint = (t: number) => {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      draw(ctx, DESIGN, t, false, opts);
    };

    resize();
    if (reduced) {
      paint(0.6);
      const onResize = () => {
        resize();
        paint(0.6);
      };
      window.addEventListener("resize", onResize);
      return () => window.removeEventListener("resize", onResize);
    }

    let frame = 0;
    let running = false;
    let visible = true;
    const tick = () => {
      paint((performance.now() / 1000) * speed * 0.8);
      if (running) frame = requestAnimationFrame(tick);
    };
    const start = () => {
      if (running || !visible || document.visibilityState === "hidden") return;
      running = true;
      frame = requestAnimationFrame(tick);
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(frame);
    };
    const observer =
      typeof IntersectionObserver !== "undefined"
        ? new IntersectionObserver(([entry]) => {
            visible = Boolean(entry?.isIntersecting);
            if (visible) start();
            else stop();
          })
        : null;
    observer?.observe(canvas);
    const onVisibility = () => (document.visibilityState === "hidden" ? stop() : start());
    const onResize = () => resize();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("resize", onResize);
    paint((performance.now() / 1000) * speed * 0.8);
    start();
    return () => {
      stop();
      observer?.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("resize", onResize);
    };
  }, [state, reduced]);

  // Decorative: the hero headline carries the meaning.
  return <canvas ref={canvasRef} className={className} aria-hidden="true" />;
}
