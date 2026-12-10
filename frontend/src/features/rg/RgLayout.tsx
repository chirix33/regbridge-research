import { Link, NavLink, Outlet } from "react-router-dom";

import { LicenceFooter, MockDataBanner, PrototypeBanner } from "./components/Attribution";
import { useDataSource } from "./hooks";
import "./rg.css";

export function RgLayout() {
  const source = useDataSource().data;
  return (
    <div className="rg-shell">
      <a className="rg-skip" href="#rg-main">Skip to content</a>
      <header className="rg-header">
        <Link className="rg-brand" to="/rg" aria-label="RegBridge home">
          <img src="/regbridge.svg" alt="" width={28} height={28} />
          <span>RegBridge</span>
          <span className="rg-brand-sub">reporting-guideline reuse</span>
        </Link>
        <nav aria-label="RegBridge navigation" className="rg-nav">
          <NavLink to="/rg" end>Analyze</NavLink>
          <NavLink to="/rg/evaluation">Evaluation</NavLink>
          <NavLink to="/rg/about">About</NavLink>
        </nav>
      </header>
      <PrototypeBanner />
      {source === "mock" ? <MockDataBanner /> : null}
      <main id="rg-main" className="rg-main" tabIndex={-1}>
        <Outlet />
      </main>
      <LicenceFooter />
    </div>
  );
}
