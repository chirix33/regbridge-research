import { ArrowRight } from "iconoir-react";
import { Link, NavLink, Outlet, useMatch } from "react-router-dom";

import { LicenceFooter } from "./components/Attribution";
import "./rg.css";

export function RgLayout() {
  // The landing page (/rg) gets a full-bleed main area and a header that floats over the hero.
  // Every other page keeps the original shell unchanged.
  const landing = Boolean(useMatch({ path: "/rg", end: true }));
  return (
    <div className="rg-shell" data-landing={landing ? "true" : undefined}>
      <a className="rg-skip" href="#rg-main">Skip to content</a>
      <header className="rg-header">
        <Link className="rg-brand" to="/rg" aria-label="RegBridge home">
          <img src="/regbridge.svg" alt="" width={28} height={28} />
          <span>RegBridge</span>
        </Link>
        <nav aria-label="RegBridge navigation" className="rg-nav">
          {landing ? null : (
            <NavLink to="/rg" end>
              Home
            </NavLink>
          )}
          <NavLink to="/rg/start">Analyze</NavLink>
          <NavLink to="/rg/evaluation">Evaluation</NavLink>
          <NavLink to="/rg/about">About</NavLink>
          {landing ? (
            <Link className="rg-header-start" to="/rg/start" aria-label="Start an analysis">
              Start <ArrowRight aria-hidden="true" width={16} height={16} />
            </Link>
          ) : null}
        </nav>
      </header>
      <main id="rg-main" className="rg-main" tabIndex={-1}>
        <Outlet />
      </main>
      <LicenceFooter />
    </div>
  );
}
