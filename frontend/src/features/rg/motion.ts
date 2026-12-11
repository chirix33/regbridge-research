/**
 * Shared motion helpers for the RG interface. Owned by the coordinator; build sessions import, never edit.
 * Every animation in the RG UI must respect `prefers-reduced-motion` through these helpers or the
 * equivalent CSS media query.
 */
import { useEffect, useRef, useState, type RefObject } from "react";

const REDUCED_QUERY = "(prefers-reduced-motion: reduce)";

/** True when the user asked the OS to reduce motion. Updates live. */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(REDUCED_QUERY).matches : false,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(REDUCED_QUERY);
    const onChange = () => setReduced(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

/** True once the element has scrolled into view (stays true when `once`). Falls back to true without IntersectionObserver. */
export function useInView<T extends Element>(options: { threshold?: number; once?: boolean; rootMargin?: string } = {}): [
  RefObject<T | null>,
  boolean,
] {
  const { threshold = 0.25, once = true, rootMargin } = options;
  const ref = useRef<T | null>(null);
  const unsupported = typeof IntersectionObserver === "undefined";
  const [inView, setInView] = useState(unsupported);
  useEffect(() => {
    const node = ref.current;
    if (!node || unsupported) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry) return;
        if (entry.isIntersecting) {
          setInView(true);
          if (once) observer.disconnect();
        } else if (!once) {
          setInView(false);
        }
      },
      { threshold, rootMargin },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [threshold, once, rootMargin, unsupported]);
  return [ref, inView];
}

/** Animates 0 → target over `durationMs` once `start` is true; returns the target at once under reduced motion. */
export function useCountUp(target: number, start: boolean, durationMs = 900): number {
  const reduced = usePrefersReducedMotion();
  const animate = start && !reduced && typeof requestAnimationFrame !== "undefined";
  const [progress, setProgress] = useState(0);
  useEffect(() => {
    if (!animate) return;
    let frame = 0;
    const begin = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - begin) / durationMs);
      setProgress(1 - Math.pow(1 - t, 3));
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [animate, durationMs]);
  if (!start) return 0;
  return animate ? target * progress : target;
}
