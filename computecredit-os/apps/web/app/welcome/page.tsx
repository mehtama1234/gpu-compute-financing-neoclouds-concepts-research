import Link from "next/link";
import {
  ArrowRight,
  ChartNoAxesCombined,
  CircleDollarSign,
  ClipboardCheck,
  Database,
  Landmark,
  Radar,
  ShieldCheck,
} from "lucide-react";

export const metadata = {
  title: "ComputeCredit OS | GPU infrastructure finance operations",
  description:
    "Follow GPU facility diligence, draw decisions, servicing, recovery, and ABS cash operations in one evidence-linked workflow.",
};

const stages = [
  {
    number: "01",
    title: "Underwrite the facility",
    text: "Connect contracts, equipment schedules, financing terms, and cited findings to a facility record.",
    icon: ClipboardCheck,
  },
  {
    number: "02",
    title: "Control each draw",
    text: "Review rack-level eligibility, evidence, conditions, and independent replay before recording a decision.",
    icon: ShieldCheck,
  },
  {
    number: "03",
    title: "Service and resolve",
    text: "Track receipts, collateral, intervention, recovery, and disposition as linked lifecycle events.",
    icon: Radar,
  },
  {
    number: "04",
    title: "Reconcile capital markets",
    text: "Carry collected cash through pool remittance, waterfall, trustee review, payout, and correction workflows.",
    icon: Landmark,
  },
];

const principles = [
  ["Evidence has a class", "Source records, operator attestations, modeled outputs, and settlement evidence keep separate labels."],
  ["Amounts reconcile exactly", "Cash workflows use integer cents and explicit conservation checks at posting and distribution."],
  ["Decisions leave a trail", "Append-only events, digest-linked artifacts, access records, and independent reviews support replay."],
];

export default function WelcomePage() {
  return (
    <main className="welcome-page">
      <header className="welcome-header">
        <Link className="brand" href="/welcome" aria-label="ComputeCredit OS home">
          <ChartNoAxesCombined size={26} />
          ComputeCredit <small>OS</small>
        </Link>
        <nav aria-label="Product navigation" className="welcome-nav">
          <a href="#lifecycle">Lifecycle</a>
          <a href="#controls">Controls</a>
          <Link href="/atlas">Field Atlas (SOTA)</Link>
          <Link className="sd-btn sd-btn--secondary" href="/">Open workspace <ArrowRight size={15} /></Link>
        </nav>
      </header>

      <section className="welcome-hero">
        <div className="welcome-hero-copy">
          <p className="eyebrow">GPU infrastructure finance · lifecycle operations</p>
          <h1>Carry compute credit from evidence to cash.</h1>
          <p className="welcome-lede">
            ComputeCredit OS brings facility diligence, rack-level funding, servicing,
            collateral recovery, and ABS cash operations into one evidence-linked workflow.
          </p>
          <div className="row welcome-actions">
            <Link className="sd-btn sd-btn--primary" href="/">Explore the operations workspace <ArrowRight size={16} /></Link>
            <a className="welcome-text-link" href="#lifecycle">See the lifecycle</a>
          </div>
          <p className="welcome-caption">A software workflow and review surface. Institutional readiness depends on external evidence and authorized use.</p>
        </div>
        <div className="welcome-board" aria-label="Product lifecycle diagram">
          <div className="welcome-board-top"><span>FACILITY LIFECYCLE</span><span className="sd-badge sd-badge--status welcome-workspace-badge">CONNECTED WORKSPACES</span></div>
          <div className="welcome-board-flow">
            <div><span>01</span><b>Facility</b><small>terms + evidence</small></div>
            <i aria-hidden="true" />
            <div><span>02</span><b>Draw</b><small>decision + release</small></div>
            <i aria-hidden="true" />
            <div><span>03</span><b>Servicing</b><small>receipts + events</small></div>
            <i aria-hidden="true" />
            <div><span>04</span><b>Capital</b><small>collection + payout</small></div>
          </div>
          <div className="welcome-board-foot"><Database size={16} /><span>Each stage links back to its supporting record and review state.</span></div>
        </div>
      </section>

      <section className="welcome-lifecycle" aria-label="Start here in 30 seconds">
        <div className="sd-card" style={{ padding: "20px 24px", borderLeft: "4px solid #b54726" }}>
          <p className="eyebrow" style={{ marginBottom: 6 }}>Start Here in 30 Seconds · No Background Needed</p>
          <h2 style={{ margin: "0 0 8px", fontSize: "1.35rem" }}>What does ComputeCredit OS actually do?</h2>
          <p style={{ margin: "0 0 14px", maxWidth: "78ch" }}>
            A room of AI computer chips costs <strong>$10M to $100M</strong>. A cloud company borrows most of that cash from banks and pays it back out of monthly customer rent.
            <strong> ComputeCredit OS</strong> keeps every contract check, serial number, monthly rent bill, and room-handover step in one exact-cent record—so a second officer can verify every dollar offline.
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 10 }}>
            <Link className="sd-card" href="/tabletop" style={{ padding: "12px 14px", textDecoration: "none", display: "block" }}>
              <strong style={{ display: "block", marginBottom: 4 }}>1. Try Rehearsal Studio →</strong>
              <small>Run a labeled synthetic 6-step loan handover &amp; export a signed handoff file.</small>
            </Link>
            <Link className="sd-card" href="/security/verify" style={{ padding: "12px 14px", textDecoration: "none", display: "block" }}>
              <strong style={{ display: "block", marginBottom: 4 }}>2. Offline Browser Check →</strong>
              <small>Verify any exported custody bundle or manifest locally—zero bytes uploaded.</small>
            </Link>
            <Link className="sd-card" href="/atlas" style={{ padding: "12px 14px", textDecoration: "none", display: "block" }}>
              <strong style={{ display: "block", marginBottom: 4 }}>3. Explore Field Atlas →</strong>
              <small>Browse all 6 physical/legal walls and 12 repeatable math checks.</small>
            </Link>
            <Link className="sd-card" href="/" style={{ padding: "12px 14px", textDecoration: "none", display: "block" }}>
              <strong style={{ display: "block", marginBottom: 4 }}>4. Open Live Workspace →</strong>
              <small>Inspect sample facilities, rack-level draw holds, and whole-cent cash logs.</small>
            </Link>
          </div>
          <p className="welcome-caption" style={{ marginTop: 10, marginBottom: 0 }}>
            Public walkthrough uses clearly labeled synthetic scenarios. Real institutional readiness remains gated on the 5 open real-world checks.
          </p>
        </div>
      </section>

      <section className="welcome-lifecycle" id="lifecycle">
        <div className="welcome-section-heading">
          <p className="eyebrow">One facility record, connected workbenches</p>
          <h2>Follow the asset through its financing lifecycle.</h2>
          <p>Move between specialized workspaces while keeping facility, collateral, recovery, and pool references in view.</p>
        </div>
        <div className="welcome-stage-grid">
          {stages.map(({ number, title, text, icon: Icon }) => (
            <article className="welcome-stage sd-card" key={number}>
              <div className="welcome-stage-top"><span>{number}</span><Icon size={20} /></div>
              <h3>{title}</h3>
              <p>{text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="welcome-controls" id="controls">
        <div className="welcome-controls-intro">
          <p className="eyebrow">Built for review</p>
          <h2>Make the state of evidence visible.</h2>
          <p>The interface distinguishes an artifact match from source verification, an internal approval from legal authority, and a planned payment from settled cash.</p>
          <Link href="/" className="welcome-text-link">Open the portfolio workspace <ArrowRight size={15} /></Link>
        </div>
        <div className="welcome-principles">
          {principles.map(([title, text], index) => (
            <article key={title}>
              <span>0{index + 1}</span><div><h3>{title}</h3><p>{text}</p></div>
            </article>
          ))}
        </div>
      </section>

      <section className="welcome-final-cta">
        <div><p className="eyebrow">Start in the product</p><h2>Review the connected workflow.</h2><p>Open the portfolio overview to enter an existing facility or start a local review record.</p></div>
        <Link href="/" className="sd-btn sd-btn--primary">Open ComputeCredit OS <ArrowRight size={16} /></Link>
      </section>
      <footer className="welcome-footer"><Link className="brand" href="/welcome"><CircleDollarSign size={20} />ComputeCredit <small>OS</small></Link><span>Local demo data and modeled scenarios are labeled in the product. They are not lender outcomes.</span></footer>
    </main>
  );
}
