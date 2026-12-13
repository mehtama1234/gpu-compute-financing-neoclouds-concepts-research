"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import atlasData from "../data/field-atlas.json";
import PrimaryNavigation from "./primary-navigation";
import { ClaimKey, ClaimMark, FigureRow, StateBanner } from "./sd-finance/finance";
import type { Figure } from "./sd-finance/finance";

type Mode = "breadth" | "depth";
type LayerTab = "l1" | "l2" | "l3";
type MasteryGrade = "strong" | "partial" | "review";

type Pillar = (typeof atlasData.pillars)[number];
type Packet = (typeof atlasData.packets)[number];
type LabRecord = {
  lab_id: string;
  topic: string;
  fundamental_limit: string;
  takeaway: string;
  metrics: Record<string, string | number | boolean>;
};

const LABS = atlasData.labs as Record<string, LabRecord>;
const STORE_KEY = "computecredit.atlas.mastery.v1";

const LIMIT_LABELS: Record<string, string> = {
  information: "Information",
  waiting_or_movement: "Waiting / Movement",
  feedback_or_delay: "Feedback / Delay",
  sample_support: "Sample Support",
  boundary_constraint: "Boundary Wall",
  incentive_or_proxy_gap: "Incentive / Proxy Gap",
};

function formatMetric(v: string | number | boolean): string {
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return String(v);
    if (Number.isInteger(v)) return v.toLocaleString("en-US");
    return v.toFixed(2);
  }
  return v;
}

function LimitDiagram({ limit, title }: { limit: string; title: string }) {
  const label = LIMIT_LABELS[limit] ?? limit.replace(/_/g, " ");
  return (
    <figure
      style={{
        margin: 0,
        padding: "14px 16px",
        borderRadius: "10px",
        border: "1px solid var(--border, #d8cfc3)",
        background: "var(--surface-alt, rgba(181, 71, 38, 0.03))",
      }}
    >
      <svg
        viewBox="0 0 640 148"
        style={{ width: "100%", height: "auto", maxHeight: "152px", display: "block" }}
        role="img"
        aria-label={`Architectural diagram of ${label} limit for ${title}`}
      >
        {limit === "information" && (
          <>
            <rect x="24" y="28" width="142" height="90" rx="6" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.5" />
            <text x="95" y="54" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="11" fontFamily="monospace">RAW CLAIMS</text>
            <path d="M44 76 L62 66 L78 86 L96 68 L114 88 L134 72 L146 80" fill="none" stroke="currentColor" strokeOpacity="0.55" strokeWidth="2" />
            <path d="M170 73 L236 73" stroke="currentColor" strokeOpacity="0.4" strokeWidth="2" strokeDasharray="4 3" />
            <polygon points="244,24 316,52 316,96 244,124" fill="rgba(181,71,38,0.12)" stroke="#b54726" strokeWidth="2" />
            <text x="278" y="78" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">CHECK</text>
            <path d="M320 60 L384 60" stroke="currentColor" strokeWidth="2" />
            <rect x="390" y="34" width="112" height="52" rx="6" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeWidth="1.5" />
            <text x="446" y="57" textAnchor="middle" fill="currentColor" fontSize="11" fontWeight="700" fontFamily="monospace">PINNED SIGNAL</text>
            <text x="446" y="73" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">verified bytes</text>
            <rect x="518" y="34" width="100" height="80" rx="6" fill="none" stroke="#b54726" strokeWidth="2" strokeDasharray="6 4" />
            <text x="568" y="68" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">UNOBSERVED</text>
            <text x="568" y="85" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">held out</text>
          </>
        )}
        {limit === "waiting_or_movement" && (
          <>
            <rect x="28" y="36" width="54" height="76" rx="4" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.5" />
            <rect x="92" y="36" width="54" height="76" rx="4" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.5" />
            <rect x="156" y="36" width="54" height="76" rx="4" fill="rgba(44,34,30,0.14)" stroke="currentColor" strokeWidth="1.5" />
            <text x="119" y="130" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="11" fontFamily="monospace">QUEUED WORK / CAPITAL</text>
            <path d="M214 74 L268 74" stroke="#b54726" strokeWidth="2.5" />
            <rect x="272" y="22" width="108" height="30" rx="4" fill="#b54726" />
            <rect x="272" y="96" width="108" height="30" rx="4" fill="#b54726" />
            <rect x="272" y="58" width="108" height="32" rx="4" fill="none" stroke="#b54726" strokeWidth="2" strokeDasharray="5 3" />
            <text x="326" y="78" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">NARROW GATE</text>
            <path d="M386 74 L452 74" stroke="currentColor" strokeWidth="2" />
            <rect x="460" y="48" width="152" height="52" rx="6" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeWidth="1.5" />
            <text x="536" y="71" textAnchor="middle" fill="currentColor" fontSize="11" fontWeight="700" fontFamily="monospace">ACTUAL THROUGHPUT</text>
            <text x="536" y="88" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">paced by slowest move</text>
          </>
        )}
        {limit === "feedback_or_delay" && (
          <>
            <rect x="34" y="32" width="136" height="52" rx="6" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeWidth="1.5" />
            <text x="102" y="62" textAnchor="middle" fill="currentColor" fontSize="11" fontWeight="700" fontFamily="monospace">DECISION (t = 0)</text>
            <path d="M170 58 L276 58" stroke="currentColor" strokeWidth="2" />
            <rect x="280" y="32" width="142" height="52" rx="6" fill="rgba(44,34,30,0.06)" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.5" />
            <text x="351" y="62" textAnchor="middle" fill="currentColor" fontSize="11" fontWeight="700" fontFamily="monospace">REAL-WORLD EFFECT</text>
            <path d="M422 58 L506 58" stroke="currentColor" strokeWidth="2" />
            <rect x="510" y="32" width="102" height="52" rx="6" fill="rgba(181,71,38,0.10)" stroke="#b54726" strokeWidth="2" />
            <text x="561" y="55" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">LATE SIGNAL</text>
            <text x="561" y="71" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">t = +delay</text>
            <path d="M561 84 L561 122 L102 122 L102 86" fill="none" stroke="#b54726" strokeWidth="2" strokeDasharray="6 4" />
            <text x="332" y="115" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">DELAY GAP → DRIFT IF UNCHECKED</text>
          </>
        )}
        {limit === "sample_support" && (
          <>
            <line x1="36" y1="116" x2="604" y2="116" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.5" />
            <rect x="64" y="76" width="48" height="40" rx="3" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.4" />
            <rect x="124" y="40" width="48" height="76" rx="3" fill="rgba(44,34,30,0.14)" stroke="currentColor" />
            <rect x="184" y="26" width="48" height="90" rx="3" fill="rgba(44,34,30,0.14)" stroke="currentColor" />
            <rect x="244" y="46" width="48" height="70" rx="3" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.4" />
            <rect x="304" y="82" width="48" height="34" rx="3" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.4" />
            <rect x="384" y="42" width="198" height="74" rx="6" fill="none" stroke="#b54726" strokeWidth="2" strokeDasharray="6 4" />
            <text x="208" y="136" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="11" fontFamily="monospace">DENSE OBSERVED CASES</text>
            <text x="483" y="75" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">THIN / UNSEEN TAIL</text>
            <text x="483" y="93" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">averages hide rare breaks</text>
          </>
        )}
        {limit === "incentive_or_proxy_gap" && (
          <>
            <line x1="48" y1="120" x2="592" y2="120" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.5" />
            <rect x="96" y="26" width="150" height="94" rx="5" fill="rgba(44,34,30,0.12)" stroke="currentColor" strokeWidth="1.5" />
            <text x="171" y="66" textAnchor="middle" fill="currentColor" fontSize="11" fontWeight="700" fontFamily="monospace">MEASURED PROXY</text>
            <text x="171" y="84" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">what gets paid or voted</text>
            <rect x="394" y="70" width="150" height="50" rx="5" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.5" />
            <text x="469" y="94" textAnchor="middle" fill="currentColor" fontSize="11" fontWeight="700" fontFamily="monospace">REAL OUTCOME</text>
            <text x="469" y="109" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">what owners actually need</text>
            <rect x="394" y="26" width="150" height="40" rx="5" fill="none" stroke="#b54726" strokeWidth="2" strokeDasharray="6 4" />
            <text x="469" y="50" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">UNCOVERED GAP</text>
            <path d="M254 46 L386 46" stroke="#b54726" strokeWidth="2" strokeDasharray="4 3" />
          </>
        )}
        {(limit === "boundary_constraint" ||
          !["information", "waiting_or_movement", "feedback_or_delay", "sample_support", "incentive_or_proxy_gap"].includes(limit)) && (
          <>
            <rect x="36" y="34" width="320" height="84" rx="6" fill="rgba(44,34,30,0.08)" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.5" />
            <text x="196" y="66" textAnchor="middle" fill="currentColor" fontSize="12" fontWeight="700" fontFamily="monospace">FEASIBLE ZONE</text>
            <text x="196" y="86" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">power, access, covenant, or conservation holds</text>
            <line x1="382" y1="20" x2="382" y2="130" stroke="#b54726" strokeWidth="4" />
            <text x="382" y="14" textAnchor="middle" fill="#b54726" fontSize="10" fontWeight="700" fontFamily="monospace">HARD WALL</text>
            <rect x="404" y="34" width="200" height="84" rx="6" fill="none" stroke="#b54726" strokeWidth="2" strokeDasharray="6 4" />
            <text x="504" y="66" textAnchor="middle" fill="#b54726" fontSize="11" fontWeight="700" fontFamily="monospace">BLOCKED / BREACH</text>
            <text x="504" y="86" textAnchor="middle" fill="currentColor" fillOpacity="0.65" fontSize="10" fontFamily="monospace">must hold, reserve, or stop</text>
          </>
        )}
      </svg>
      <figcaption
        style={{
          marginTop: "8px",
          display: "flex",
          justifyContent: "space-between",
          gap: "8px",
          flexWrap: "wrap",
          fontSize: "12px",
          fontFamily: "var(--font-mono, monospace)",
          opacity: 0.78,
        }}
      >
        <span>Architectural limit diagram · {label}</span>
        <span>Rust marks the bottleneck, wall, or uncovered gap</span>
      </figcaption>
    </figure>
  );
}

export default function FieldAtlasStudio() {
  const [mode, setMode] = useState<Mode>("breadth");
  const [query, setQuery] = useState("");
  const [limitFilter, setLimitFilter] = useState<string>("all");
  const [activePillarId, setActivePillarId] = useState<string>(atlasData.pillars[0].id);
  const [activeSlug, setActiveSlug] = useState<string>(atlasData.packets[0].slug);
  const [layer, setLayer] = useState<LayerTab>("l1");
  const [attempt, setAttempt] = useState("");
  const [rubricOpen, setRubricOpen] = useState(false);
  const [mastery, setMastery] = useState<Record<string, MasteryGrade>>({});

  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORE_KEY);
      if (saved) setMastery(JSON.parse(saved));
    } catch {
      // Ignore storage errors
    }
  }, []);

  function recordGrade(slug: string, grade: MasteryGrade) {
    setMastery((prev) => {
      const next = { ...prev, [slug]: grade };
      try {
        localStorage.setItem(STORE_KEY, JSON.stringify(next));
      } catch {
        // Ignore
      }
      return next;
    });
  }

  const filteredPillars = useMemo(() => {
    const q = query.trim().toLowerCase();
    return atlasData.pillars.filter((p) => {
      if (limitFilter !== "all" && p.limit !== limitFilter) return false;
      if (!q) return true;
      return [p.title, p.plain_summary, ...p.subtopics, ...p.open_problems, ...p.solution_approaches]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [query, limitFilter]);

  const activePacket: Packet = useMemo(() => {
    return atlasData.packets.find((p) => p.slug === activeSlug) ?? atlasData.packets[0];
  }, [activeSlug]);

  const pairedLab: LabRecord | null = useMemo(() => {
    const ownerPillar = atlasData.pillars.find((p) => p.packet_slugs.includes(activePacket.slug));
    if (!ownerPillar) return null;
    const idx = ownerPillar.packet_slugs.indexOf(activePacket.slug);
    const labId = ownerPillar.lab_ids[idx] ?? ownerPillar.lab_ids[0];
    return LABS[labId] ?? null;
  }, [activePacket]);

  function openPacketInDepth(slug: string) {
    setActiveSlug(slug);
    setLayer("l1");
    setAttempt("");
    setRubricOpen(false);
    setMode("depth");
  }

  const figures: Figure[] = [
    { label: "Field pillars", value: String(atlasData.summary.pillars) },
    { label: "Subtopics mapped", value: String(atlasData.summary.subtopics) },
    { label: "Open research problems", value: String(atlasData.summary.open_problems) },
    { label: "Verified solutions", value: String(atlasData.summary.solution_approaches) },
    { label: "Validated MML briefs", value: String(atlasData.summary.mml_packets) },
    { label: "Zero-GPU labs", value: String(atlasData.summary.labs) },
    { label: "Open external gates", value: String(atlasData.summary.open_external_gates), hold: true },
  ];

  return (
    <main className="page-shell" style={{ maxWidth: "1240px", margin: "0 auto", padding: "20px 24px 64px" }}>
      <PrimaryNavigation current="Field atlas" />

      <section
        style={{
          marginTop: "18px",
          padding: "24px 26px",
          borderRadius: "12px",
          border: "1.5px solid var(--border, #d8cfc3)",
          borderTop: "4px solid #b54726",
          background: "var(--surface, #ffffff)",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "16px", flexWrap: "wrap" }}>
          <div style={{ maxWidth: "74ch" }}>
            <p style={{ margin: 0, font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", letterSpacing: "0.08em", color: "#b54726" }}>
              Sheet 00 · Sense-to-Silicon Lifecycle Floor · Breadth &amp; Depth Research Studio
            </p>
            <h1 style={{ margin: "8px 0 6px", fontFamily: "Georgia, serif", fontSize: "clamp(1.65rem, 2.8vw, 2.3rem)", lineHeight: 1.18 }}>
              GPU Compute Financing — <em>Every Topic, Open Problem, and Verified Solution</em>
            </h1>
            <p style={{ margin: 0, opacity: 0.85, fontSize: "1rem", lineHeight: 1.55 }}>
              One plain-language drawing sheet linking all 6 financing pillars, 24 subtopics, 12 open research problems, 12 validated Why-Ladder briefs, and 12 deterministic Zero-GPU labs directly to ComputeCredit OS’s live operational workspaces.
            </p>
          </div>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              onClick={() => setMode("breadth")}
              aria-pressed={mode === "breadth"}
              style={{
                padding: "9px 15px",
                borderRadius: "8px",
                border: "1.5px solid #2c221e",
                background: mode === "breadth" ? "#2c221e" : "transparent",
                color: mode === "breadth" ? "#faf7f2" : "inherit",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Breadth · 6-Pillar SOTA Map
            </button>
            <button
              type="button"
              onClick={() => setMode("depth")}
              aria-pressed={mode === "depth"}
              style={{
                padding: "9px 15px",
                borderRadius: "8px",
                border: "1.5px solid #b54726",
                background: mode === "depth" ? "#b54726" : "transparent",
                color: mode === "depth" ? "#ffffff" : "inherit",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Depth · 12 Why-Ladders &amp; Labs
            </button>
          </div>
        </div>

        {/* Sense-to-Silicon 2.5D Isometric Lifecycle Floor Sheet */}
        <figure
          style={{
            margin: "20px 0 16px",
            padding: "16px 18px 12px",
            borderRadius: "10px",
            border: "1px solid var(--border, #d8cfc3)",
            background: "#faf7f2",
            color: "#1f1916",
          }}
        >
          <svg
            viewBox="0 0 980 236"
            style={{ width: "100%", height: "auto", display: "block" }}
            role="img"
            aria-label="Sense-to-Silicon 2.5D lifecycle floor diagram with six clickable stations from Origination to Bankruptcy Recovery plus a dashed rust ghost block for five open external institutional gates."
          >
            <line x1="48" y1="22" x2="770" y2="22" stroke="#c8bbae" strokeWidth="2" strokeDasharray="6 4" />
            <text x="410" y="14" textAnchor="middle" fill="#b54726" fontSize="10.5" fontWeight="700" fontFamily="monospace">
              CLICK ANY STATION TO INSPECT ITS SUBTOPICS, RESEARCH PROBLEMS &amp; LABS
            </text>

            {atlasData.pillars.map((p: Pillar, idx: number) => {
              const x = 18 + idx * 124;
              const isSelected = activePillarId === p.id;
              return (
                <g
                  key={p.id}
                  onClick={() => {
                    setActivePillarId(p.id);
                    setMode("breadth");
                  }}
                  style={{ cursor: "pointer" }}
                >
                  {/* 2.5D isometric base slab */}
                  <polygon
                    points={`${x + 8},188 ${x + 114},188 ${x + 120},196 ${x + 14},196`}
                    fill={isSelected ? "#b54726" : "#d8cfc3"}
                  />
                  <rect
                    x={x}
                    y="38"
                    width="114"
                    height="150"
                    rx="7"
                    fill={isSelected ? "#fff8f4" : "#ffffff"}
                    stroke={isSelected ? "#b54726" : "#2c221e"}
                    strokeWidth={isSelected ? "2.4" : "1.4"}
                  />
                  <text x={x + 10} y="58" fill="#b54726" fontSize="10.5" fontWeight="700" fontFamily="monospace">
                    STN {p.station}
                  </text>
                  <text x={x + 10} y="78" fill="#1f1916" fontSize="12" fontWeight="700">
                    {p.short_title}
                  </text>
                  <text x={x + 10} y="102" fill="#655952" fontSize="10" fontFamily="monospace">
                    4 subtopics
                  </text>
                  <text x={x + 10} y="118" fill="#655952" fontSize="10" fontFamily="monospace">
                    2 open problems
                  </text>
                  <text x={x + 10} y="134" fill="#655952" fontSize="10" fontFamily="monospace">
                    2 verified labs
                  </text>
                  <rect x={x + 10} y="150" width="94" height="24" rx="4" fill={isSelected ? "#b54726" : "#2c221e"} />
                  <text x={x + 57} y="166" textAnchor="middle" fill="#faf7f2" fontSize="9.5" fontFamily="monospace">
                    {p.lab_ids.map((id) => id.slice(0, 5)).join(" · ")}
                  </text>
                </g>
              );
            })}

            {/* Ghost Station: 5 Open Institutional Gates */}
            <rect
              x="772"
              y="38"
              width="192"
              height="150"
              rx="7"
              fill="none"
              stroke="#b54726"
              strokeWidth="2"
              strokeDasharray="6 4"
            />
            <text x="786" y="60" fill="#b54726" fontSize="10.5" fontWeight="700" fontFamily="monospace">
              GHOST GATE · EXTERNAL
            </text>
            <text x="786" y="82" fill="#1f1916" fontSize="12.5" fontWeight="700">
              5 Open Institution Gates
            </text>
            <text x="786" y="106" fill="#655952" fontSize="10.5">
              • 6 historical replays
            </text>
            <text x="786" y="122" fill="#655952" fontSize="10.5">
              • Live lender shadow run
            </text>
            <text x="786" y="138" fill="#655952" fontSize="10.5">
              • Security &amp; recovery drill
            </text>
            <text x="786" y="154" fill="#655952" fontSize="10.5">
              • Permissioned arm’s-length oracle
            </text>
            <text x="786" y="176" fill="#b54726" fontSize="9.5" fontWeight="700" fontFamily="monospace">
              Cannot be closed by synthetic tests
            </text>
          </svg>
          <figcaption
            style={{
              marginTop: "10px",
              paddingTop: "8px",
              borderTop: "1px solid #e2d8cc",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "10px",
              fontSize: "12px",
              color: "#54493f",
            }}
          >
            <span>FIG. 1 — ComputeCredit OS lifecycle floor: 6 evidence-pinned stations and 1 dashed ghost gate for external institutional acceptance.</span>
            <span style={{ fontFamily: "var(--font-mono, monospace)", fontWeight: 700, padding: "2px 8px", border: "1px solid #c8bbae", borderRadius: "4px" }}>
              CCOS-000 FLOOR · DRAFT · REV A
            </span>
          </figcaption>
        </figure>

        <FigureRow figures={figures} />
        <div style={{ marginTop: "12px" }}>
          <ClaimKey />
        </div>
      </section>

      <div style={{ marginTop: "16px" }}>
        <StateBanner
          label="Evidence boundary"
          meaning="Digest pinning proves byte equality, not institutional acceptance."
          head="Evidence discipline preserved across Breadth and Depth"
          line="All 12 MML concept packets remain draft_awaiting_meaning_review (claims_allowed: false) and all 5 external institutional gates remain explicitly open."
          tone="hold"
        />
      </div>

      {/* BREADTH MODE: 6-PILLAR SOTA FIELD MAP */}
      {mode === "breadth" && (
        <section style={{ marginTop: "18px", display: "grid", gap: "16px" }}>
          <div
            style={{
              padding: "14px 16px",
              borderRadius: "10px",
              border: "1px solid var(--border, #d8cfc3)",
              background: "var(--surface, #ffffff)",
              display: "flex",
              flexWrap: "wrap",
              gap: "8px",
              alignItems: "center",
            }}
          >
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search any topic, subtopic, open research problem, or solution approach..."
              aria-label="Search SOTA Field Map"
              style={{
                flex: "1 1 260px",
                padding: "8px 12px",
                borderRadius: "8px",
                border: "1.5px solid var(--border, #c8bbae)",
                font: "inherit",
              }}
            />
            <button
              type="button"
              onClick={() => setLimitFilter("all")}
              aria-pressed={limitFilter === "all"}
              style={{
                padding: "6px 11px",
                borderRadius: "999px",
                border: "1px solid #c8bbae",
                background: limitFilter === "all" ? "#b54726" : "transparent",
                color: limitFilter === "all" ? "#fff" : "inherit",
                fontWeight: 600,
                fontSize: "12px",
                cursor: "pointer",
              }}
            >
              All 6 Pillars
            </button>
            {Object.entries(LIMIT_LABELS).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setLimitFilter(k)}
                aria-pressed={limitFilter === k}
                style={{
                  padding: "6px 11px",
                  borderRadius: "999px",
                  border: "1px solid #c8bbae",
                  background: limitFilter === k ? "#b54726" : "transparent",
                  color: limitFilter === k ? "#fff" : "inherit",
                  fontWeight: 600,
                  fontSize: "12px",
                  cursor: "pointer",
                }}
              >
                {lbl}
              </button>
            ))}
          </div>

          {filteredPillars.map((pillar) => (
            <article
              key={pillar.id}
              style={{
                padding: "20px 22px",
                borderRadius: "12px",
                border: activePillarId === pillar.id ? "2px solid #b54726" : "1.5px solid var(--border, #d8cfc3)",
                background: "var(--surface, #ffffff)",
                display: "grid",
                gap: "12px",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "12px", flexWrap: "wrap" }}>
                <div>
                  <p style={{ margin: 0, font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                    Station {pillar.station} · Limit: {LIMIT_LABELS[pillar.limit] ?? pillar.limit}
                  </p>
                  <h2 style={{ margin: "4px 0 0", fontFamily: "Georgia, serif", fontSize: "1.35rem" }}>
                    {pillar.title}
                  </h2>
                </div>
                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
                  <ClaimMark claim="VERIFIED">2 Deterministic Labs</ClaimMark>
                  <Link
                    href={pillar.operational_route}
                    style={{
                      padding: "6px 12px",
                      borderRadius: "8px",
                      border: "1.5px solid #2c221e",
                      textDecoration: "none",
                      fontWeight: 600,
                      fontSize: "12px",
                      color: "inherit",
                    }}
                  >
                    {pillar.operational_label} →
                  </Link>
                </div>
              </div>

              <p style={{ margin: 0, fontSize: "0.98rem", lineHeight: 1.6 }}>{pillar.plain_summary}</p>

              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "12px" }}>
                <div style={{ padding: "12px 14px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                  <strong style={{ fontSize: "12px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase" }}>
                    Subtopics ({pillar.subtopics.length})
                  </strong>
                  <ul style={{ margin: "8px 0 0", paddingLeft: "18px", fontSize: "0.9rem", lineHeight: 1.5 }}>
                    {pillar.subtopics.map((s) => (
                      <li key={s} style={{ marginBottom: "5px" }}>{s}</li>
                    ))}
                  </ul>
                </div>

                <div style={{ padding: "12px 14px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)", borderLeft: "3.5px solid #b54726" }}>
                  <strong style={{ fontSize: "12px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                    Open Research Problems ({pillar.open_problems.length})
                  </strong>
                  <ul style={{ margin: "8px 0 0", paddingLeft: "18px", fontSize: "0.9rem", lineHeight: 1.5 }}>
                    {pillar.open_problems.map((prob) => (
                      <li key={prob} style={{ marginBottom: "5px" }}>{prob}</li>
                    ))}
                  </ul>
                </div>

                <div style={{ padding: "12px 14px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)", borderLeft: "3.5px solid #2c221e" }}>
                  <strong style={{ fontSize: "12px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase" }}>
                    Verified Solution Approaches ({pillar.solution_approaches.length})
                  </strong>
                  <ul style={{ margin: "8px 0 0", paddingLeft: "18px", fontSize: "0.9rem", lineHeight: 1.5 }}>
                    {pillar.solution_approaches.map((sol) => (
                      <li key={sol} style={{ marginBottom: "5px" }}>{sol}</li>
                    ))}
                  </ul>
                </div>
              </div>

              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center", paddingTop: "4px" }}>
                <span style={{ fontSize: "12px", fontFamily: "var(--font-mono, monospace)", opacity: 0.75 }}>
                  Dive deep into Why-Ladders:
                </span>
                {pillar.packet_slugs.map((slug) => {
                  const pkt = atlasData.packets.find((x) => x.slug === slug);
                  return (
                    <button
                      key={slug}
                      type="button"
                      onClick={() => openPacketInDepth(slug)}
                      style={{
                        padding: "6px 11px",
                        borderRadius: "6px",
                        border: "1px solid #b54726",
                        background: "rgba(181,71,38,0.08)",
                        color: "inherit",
                        fontWeight: 600,
                        fontSize: "12px",
                        cursor: "pointer",
                      }}
                    >
                      Open Depth Brief: {pkt ? pkt.slug.replace(/-/g, " ") : slug} →
                    </button>
                  );
                })}
              </div>
            </article>
          ))}
        </section>
      )}

      {/* DEPTH MODE: 12 MML + 5-RUNG WHY-LADDER READER & ZERO-GPU LABS */}
      {mode === "depth" && (
        <section
          style={{
            marginTop: "18px",
            display: "grid",
            gridTemplateColumns: "minmax(250px, 310px) minmax(0, 1fr)",
            gap: "18px",
            alignItems: "start",
          }}
        >
          <aside
            aria-label="12 Validated MML Concept Packets"
            style={{ display: "flex", flexDirection: "column", gap: "8px" }}
          >
            {atlasData.packets.map((p) => {
              const isCurrent = p.slug === activePacket.slug;
              return (
                <button
                  key={p.slug}
                  type="button"
                  onClick={() => openPacketInDepth(p.slug)}
                  aria-current={isCurrent ? "true" : undefined}
                  style={{
                    textAlign: "left",
                    padding: "10px 12px",
                    borderRadius: "9px",
                    border: isCurrent ? "2px solid #b54726" : "1px solid var(--border, #d8cfc3)",
                    background: isCurrent ? "rgba(181, 71, 38, 0.08)" : "var(--surface, #ffffff)",
                    color: "inherit",
                    cursor: "pointer",
                  }}
                >
                  <div style={{ fontWeight: 600, fontSize: "0.9rem", lineHeight: 1.3 }}>{p.title}</div>
                  <div style={{ marginTop: "4px", fontSize: "11px", fontFamily: "var(--font-mono, monospace)", opacity: 0.72 }}>
                    {p.why_ladder.fundamental_limit.replace(/_/g, " ")}
                    {mastery[p.slug] ? ` · ${mastery[p.slug]}` : ""}
                  </div>
                </button>
              );
            })}
          </aside>

          <article
            style={{
              padding: "22px 24px",
              borderRadius: "12px",
              border: "1.5px solid var(--border, #d8cfc3)",
              borderTop: "4px solid #b54726",
              background: "var(--surface, #ffffff)",
              display: "grid",
              gap: "16px",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "12px", flexWrap: "wrap" }}>
              <div>
                <p style={{ margin: 0, font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                  Limit: {activePacket.why_ladder.fundamental_limit.replace(/_/g, " ")} · {activePacket.review_status}
                </p>
                <h2 style={{ margin: "6px 0 0", fontFamily: "Georgia, serif", fontSize: "1.5rem" }}>
                  {activePacket.title}
                </h2>
              </div>
              <ClaimMark claim={activePacket.claims_allowed ? "VERIFIED" : "OBSERVED"}>
                {activePacket.claims_allowed ? "Meaning accepted" : "Draft awaiting review"}
              </ClaimMark>
            </div>

            <div role="tablist" style={{ display: "flex", gap: "8px", flexWrap: "wrap", borderBottom: "1px solid var(--border, #e2d8cc)", paddingBottom: "10px" }}>
              {(
                [
                  ["l1", "Layer 1 · Plain Words & 5-Rung Why-Ladder"],
                  ["l2", "Layer 2 · Analogy & Transfer Puzzle"],
                  ["l3", "Layer 3 · Formal Terms, Provenance & Lab Proof"],
                ] as [LayerTab, string][]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={layer === id}
                  onClick={() => setLayer(id)}
                  style={{
                    padding: "7px 13px",
                    borderRadius: "8px",
                    border: "1.5px solid #2c221e",
                    background: layer === id ? "#2c221e" : "transparent",
                    color: layer === id ? "#faf7f2" : "inherit",
                    fontWeight: 600,
                    fontSize: "12px",
                    cursor: "pointer",
                  }}
                >
                  {label}
                </button>
              ))}
            </div>

            {layer === "l1" && (
              <div style={{ display: "grid", gap: "14px" }}>
                <LimitDiagram limit={activePacket.why_ladder.fundamental_limit} title={activePacket.title} />

                <p style={{ margin: 0, fontSize: "1.02rem" }}>
                  <strong>Everyday puzzle:</strong> {activePacket.question_and_purpose}
                </p>

                {activePacket.everyday_words.length > 0 && (
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" }}>
                    <span style={{ fontSize: "12px", opacity: 0.72 }}>Declared everyday words:</span>
                    {activePacket.everyday_words.map((w) => (
                      <span
                        key={w}
                        style={{
                          padding: "3px 9px",
                          borderRadius: "999px",
                          border: "1px solid #b54726",
                          background: "rgba(181,71,38,0.08)",
                          fontSize: "12px",
                          fontFamily: "var(--font-mono, monospace)",
                        }}
                      >
                        {w}
                      </span>
                    ))}
                  </div>
                )}

                <p style={{ margin: 0, fontSize: "1.02rem", lineHeight: 1.65 }}>
                  {activePacket.layer_1_plain_answer}
                </p>

                {activePacket.answer_changing_condition && (
                  <div style={{ padding: "11px 14px", borderRadius: "8px", background: "rgba(181,71,38,0.08)", borderLeft: "3.5px solid #b54726" }}>
                    <strong>When the answer changes:</strong> {activePacket.answer_changing_condition}
                  </div>
                )}

                <div>
                  <p style={{ margin: "0 0 8px", font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                    Deep Why-Ladder (5 questions down to the fundamental limit)
                  </p>
                  <ol style={{ margin: 0, padding: 0, listStyle: "none", display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "10px" }}>
                    {[
                      ["1 · What actually changed?", activePacket.why_ladder.what_changed],
                      ["2 · Why does that help?", activePacket.why_ladder.why_it_helps],
                      ["3 · Why does that matter?", activePacket.why_ladder.why_that_matters],
                      ["4 · What simple picture shows it?", activePacket.why_ladder.simple_picture],
                      ["5 · What test would prove this wrong?", activePacket.why_ladder.disproof_test],
                    ].map(([q, ans]) => (
                      <li
                        key={q}
                        style={{
                          padding: "11px 13px",
                          borderRadius: "8px",
                          border: "1px solid var(--border, #e2d8cc)",
                          borderTop: "3px solid #b54726",
                          fontSize: "0.9rem",
                          lineHeight: 1.5,
                        }}
                      >
                        <strong style={{ display: "block", fontSize: "11px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726", marginBottom: "5px" }}>
                          {q}
                        </strong>
                        {ans}
                      </li>
                    ))}
                  </ol>
                </div>
              </div>
            )}

            {layer === "l2" && (
              <div style={{ display: "grid", gap: "14px" }}>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: "12px" }}>
                  <div style={{ padding: "12px 14px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                    <strong style={{ fontSize: "11px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                      Familiar analogy
                    </strong>
                    <p style={{ margin: "6px 0 0" }}>{activePacket.familiar_situation.example}</p>
                  </div>
                  <div style={{ padding: "12px 14px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)", borderLeft: "3.5px solid #b54726" }}>
                    <strong style={{ fontSize: "11px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                      Where the analogy breaks
                    </strong>
                    <p style={{ margin: "6px 0 0" }}>{activePacket.familiar_situation.what_analogy_does_not_preserve}</p>
                  </div>
                </div>

                <div style={{ padding: "14px 16px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)", display: "grid", gap: "8px" }}>
                  <strong style={{ fontSize: "11px", fontFamily: "var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                    Recall-first transfer puzzle
                  </strong>
                  <p style={{ margin: 0 }}>{activePacket.transfer.scenario}</p>
                  <p style={{ margin: 0, fontStyle: "italic", fontWeight: 600 }}>{activePacket.transfer.question}</p>
                  <textarea
                    value={attempt}
                    onChange={(e) => setAttempt(e.target.value)}
                    placeholder="Write your plain-language transfer answer before revealing the rubric..."
                    style={{ width: "100%", minHeight: "76px", padding: "10px", borderRadius: "8px", border: "1.5px solid var(--border, #c8bbae)", font: "inherit" }}
                  />
                  <div>
                    <button
                      type="button"
                      onClick={() => setRubricOpen((v) => !v)}
                      style={{ padding: "7px 13px", borderRadius: "8px", border: "1.5px solid #2c221e", fontWeight: 600, cursor: "pointer" }}
                    >
                      {rubricOpen ? "Hide Grading Rubric" : "Reveal Strong / Partial / Misconception Rubric"}
                    </button>
                  </div>
                  {rubricOpen && (
                    <div style={{ display: "grid", gap: "10px", marginTop: "6px" }}>
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "10px" }}>
                        <div style={{ padding: "10px 12px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                          <strong>Strong:</strong> {activePacket.rubric.strong}
                        </div>
                        <div style={{ padding: "10px 12px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                          <strong>Partial:</strong> {activePacket.rubric.partial}
                        </div>
                        <div style={{ padding: "10px 12px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                          <strong>Misconception:</strong> {activePacket.rubric.misconception}
                        </div>
                      </div>
                      <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                        <span style={{ fontSize: "12px", opacity: 0.75 }}>Self-grade recall:</span>
                        {(["strong", "partial", "review"] as MasteryGrade[]).map((g) => (
                          <button
                            key={g}
                            type="button"
                            onClick={() => recordGrade(activePacket.slug, g)}
                            style={{
                              padding: "5px 11px",
                              borderRadius: "999px",
                              border: "1px solid #b54726",
                              background: mastery[activePacket.slug] === g ? "#b54726" : "transparent",
                              color: mastery[activePacket.slug] === g ? "#fff" : "inherit",
                              fontWeight: 600,
                              fontSize: "12px",
                              cursor: "pointer",
                            }}
                          >
                            {g}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {layer === "l3" && (
              <div style={{ display: "grid", gap: "14px" }}>
                <div>
                  <p style={{ margin: "0 0 8px", font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                    Formal terms anchored to plain meanings
                  </p>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: "10px" }}>
                    {activePacket.precise_terms.map((t) => (
                      <div key={t.term} style={{ padding: "10px 12px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                        <strong style={{ display: "block", fontFamily: "Georgia, serif" }}>{t.term}</strong>
                        <span style={{ fontSize: "0.88rem", opacity: 0.78 }}>{t.plain_anchor}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div style={{ padding: "12px 14px", borderRadius: "8px", border: "1px solid var(--border, #e2d8cc)" }}>
                  <p style={{ margin: "0 0 8px", font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                    Pinned source provenance &amp; evidence boundary
                  </p>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "8px", fontSize: "12px", fontFamily: "var(--font-mono, monospace)" }}>
                    <div><strong>Source:</strong> {activePacket.evidence.source}</div>
                    <div title={activePacket.evidence.source_sha256}>
                      <strong>SHA-256:</strong> {activePacket.evidence.source_sha256 ? `${activePacket.evidence.source_sha256.slice(0, 16)}…` : "Unpinned"}
                    </div>
                    <div><strong>Scope:</strong> {activePacket.evidence.inspection_scope}</div>
                    <div><strong>Claims allowed:</strong> {String(activePacket.claims_allowed)}</div>
                  </div>
                  {activePacket.evidence.what_proof_does_not_establish && (
                    <p style={{ margin: "10px 0 0", fontSize: "0.9rem", opacity: 0.85 }}>
                      <strong>What this source does not prove:</strong> {activePacket.evidence.what_proof_does_not_establish}
                    </p>
                  )}
                </div>

                {pairedLab && (
                  <div style={{ padding: "14px 16px", borderRadius: "8px", border: "1.5px solid #2c221e" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                      <div>
                        <p style={{ margin: 0, font: "600 11px/1.2 var(--font-mono, monospace)", textTransform: "uppercase", color: "#b54726" }}>
                          Paired Deterministic Zero-GPU Lab · {pairedLab.lab_id}.py
                        </p>
                        <h3 style={{ margin: "4px 0 0", fontSize: "1.05rem" }}>{pairedLab.topic}</h3>
                      </div>
                      <ClaimMark claim="VERIFIED">Deterministic</ClaimMark>
                    </div>
                    {pairedLab.takeaway && <p style={{ margin: "8px 0 10px", fontSize: "0.92rem" }}>{pairedLab.takeaway}</p>}
                    {(() => {
                      const entries = Object.entries(pairedLab.metrics).slice(0, 8);
                      const maxNum = Math.max(
                        ...entries.map(([, v]) => (typeof v === "number" && Number.isFinite(v) ? Math.abs(v) : 0)),
                        1,
                      );
                      return (
                        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: "8px" }}>
                          {entries.map(([k, v]) => {
                            const pct =
                              typeof v === "number" && Number.isFinite(v)
                                ? Math.max(6, Math.round((Math.abs(v) / maxNum) * 100))
                                : 0;
                            return (
                              <div
                                key={k}
                                style={{
                                  padding: "8px 10px",
                                  borderRadius: "6px",
                                  border: "1px solid var(--border, #e2d8cc)",
                                  fontFamily: "var(--font-mono, monospace)",
                                  fontSize: "11px",
                                }}
                              >
                                <div style={{ opacity: 0.72 }}>{k.replace(/_/g, " ")}</div>
                                <strong style={{ display: "block", fontSize: "13px", marginTop: "2px" }}>
                                  {formatMetric(v)}
                                </strong>
                                {pct > 0 && (
                                  <div style={{ height: "4px", borderRadius: "999px", background: "rgba(44,34,30,0.12)", marginTop: "5px", overflow: "hidden" }}>
                                    <div style={{ height: "100%", width: `${pct}%`, background: "#b54726" }} />
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      );
                    })()}
                  </div>
                )}
              </div>
            )}
          </article>
        </section>
      )}
    </main>
  );
}
