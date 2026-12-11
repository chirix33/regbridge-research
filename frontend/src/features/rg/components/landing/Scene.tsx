/**
 * One scroll scene of the landing story.
 *
 * - `zoom` scenes: where CSS scroll-driven animations are supported (and the viewport is large enough and
 *   motion is allowed), the scene is a tall wrapper with a sticky stage. The content grows into view, holds,
 *   then zooms toward the reader and fades while the next scene grows in. See `landing.css`.
 * - Everywhere else (no `animation-timeline`, small screens, reduced motion): an ordinary section that
 *   fades up once when it scrolls into view (IntersectionObserver via `useInView`), or appears at once.
 *
 * Focus inside a scene cancels its scroll animation, so keyboard and screen-reader users never land on
 * zoomed or faded content.
 */
import type { ReactNode } from "react";

import { useInView } from "../../motion";

export function Scene({
  id,
  labelledBy,
  zoom = false,
  tone = "page",
  className,
  children,
}: {
  id: string;
  labelledBy: string;
  zoom?: boolean;
  tone?: "page" | "surface" | "ink";
  className?: string;
  children: ReactNode;
}) {
  const [ref, inView] = useInView<HTMLElement>({ threshold: 0.12 });
  return (
    <section
      ref={ref}
      id={id}
      aria-labelledby={labelledBy}
      className={["rl-scene", zoom ? "rl-scene--zoom" : "rl-scene--flow", `rl-tone-${tone}`, className].filter(Boolean).join(" ")}
      data-inview={inView ? "true" : "false"}
    >
      <div className="rl-stage">
        <div className="rl-body">{children}</div>
      </div>
    </section>
  );
}
