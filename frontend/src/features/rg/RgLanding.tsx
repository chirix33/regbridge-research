/**
 * Landing page at /rg: the product story in six scroll scenes, leading into /rg/start.
 * Scroll motion lives in landing.css (CSS scroll-driven animations with an IntersectionObserver reveal
 * fallback); every number comes from the frozen evaluation API or the encoded crosswalks.
 */
import { ArrowRight } from "iconoir-react";
import { Link } from "react-router-dom";

import { Closing } from "./components/landing/Closing";
import { DecisionPreview } from "./components/landing/DecisionPreview";
import { EvaluationHighlights } from "./components/landing/EvaluationHighlights";
import { HeroOrb } from "./components/landing/HeroOrb";
import { HowItWorks } from "./components/landing/HowItWorks";
import { ProblemSection } from "./components/landing/ProblemSection";
import { Scene } from "./components/landing/Scene";
import "./landing.css";

export function RgLanding() {
  return (
    <div className="rl-page">
      <Scene id="rl-hero" labelledBy="rg-landing-title" zoom className="rl-hero-scene">
        <div className="rl-hero">
          <div className="rl-hero-copy">
            <h1 id="rg-landing-title" className="rl-h1">
              When a reporting guideline changes version, what in your old document still holds?
            </h1>
            <p className="rl-hero-lede">
              RegBridge reads a trial protocol, results report or systematic review written for SPIRIT 2013, CONSORT
              2010 or PRISMA 2009. For every item of the new checklist it decides whether the text can be reused,
              needs a repair, is missing, or needs a person to look, and cites the evidence.
            </p>
            <div className="rl-actions">
              <Link className="rl-cta rl-cta-primary" to="/rg/start">
                Start an analysis <ArrowRight aria-hidden="true" width={18} height={18} />
              </Link>
              <Link className="rl-cta" to="/rg/evaluation">
                See the evaluation
              </Link>
            </div>
            <p className="rl-hero-note">
              Research prototype for decision support. It does not certify reporting adequacy or predict journal
              acceptance.
            </p>
          </div>
          <div className="rl-hero-visual">
            <HeroOrb className="rl-orb" />
            <ul className="rl-hero-pairs" aria-label="Supported version pairs">
              <li>SPIRIT 2013 → 2025</li>
              <li>CONSORT 2010 → 2025</li>
              <li>PRISMA 2009 → 2020</li>
            </ul>
          </div>
        </div>
      </Scene>

      <Scene id="rl-problem" labelledBy="rl-problem-title" zoom>
        <ProblemSection />
      </Scene>

      <Scene id="rl-how" labelledBy="rl-how-title" zoom>
        <HowItWorks />
      </Scene>

      <Scene id="rl-preview" labelledBy="rl-preview-title" tone="surface">
        <DecisionPreview />
      </Scene>

      <Scene id="rl-evaluation" labelledBy="rl-eval-title">
        <EvaluationHighlights />
      </Scene>

      <Scene id="rl-closing" labelledBy="rl-closing-title" tone="ink">
        <Closing />
      </Scene>
    </div>
  );
}
