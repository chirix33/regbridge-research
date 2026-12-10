import { InfoCircle, ShieldAlert } from "iconoir-react";

/** Persistent research-prototype disclaimer, shown on every RG screen. */
export function PrototypeBanner() {
  return (
    <aside className="rg-banner" aria-label="Research prototype disclaimer">
      <ShieldAlert aria-hidden="true" width={18} height={18} />
      <p>
        <strong>Research prototype.</strong> RegBridge is a decision-support risk analyzer for reusing text under a new
        reporting-guideline version. It does not certify reporting adequacy, predict journal acceptance, or replace
        expert review. Reference labels are author-adjudicated or annotator-produced, not expert-validated.
      </p>
    </aside>
  );
}

export function MockDataBanner() {
  return (
    <aside className="rg-banner rg-banner-mock" role="status" aria-label="Mock data notice">
      <InfoCircle aria-hidden="true" width={18} height={18} />
      <p>
        <strong>Mock data.</strong> The RegBridge API is not connected, so this page shows invented UI fixtures. They
        are not model outputs or benchmark results.
      </p>
    </aside>
  );
}

/** Data-licence attribution footer (CC BY / CC BY-SA), per AGENTS.md §3. */
export function LicenceFooter() {
  return (
    <footer className="rg-footer" aria-label="Sources and licences">
      <h2 className="rg-footer-title">Sources and licences</h2>
      <ul>
        <li>
          Checklist text and official alignment tables: SPIRIT 2025, CONSORT 2025 (PLOS Medicine, 2025) and PRISMA 2020
          (Page et al., 2021), each used under <abbr title="Creative Commons Attribution 4.0">CC BY 4.0</abbr>. Item
          text is quoted, not modified.
        </li>
        <li>
          Trial protocols and results: SPIRIT-CONSORT-TM corpus, <abbr title="Creative Commons Attribution 4.0">CC BY 4.0</abbr>;
          source articles keep their original licences.
        </li>
        <li>
          Systematic-review item judgements: PRISMA-AI, <abbr title="Creative Commons Attribution-ShareAlike 4.0">CC BY-SA 4.0</abbr>.
          Labels derived from it are shared under the same licence.
        </li>
        <li>Not affiliated with or endorsed by the SPIRIT, CONSORT or PRISMA groups.</li>
      </ul>
    </footer>
  );
}
