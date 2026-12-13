"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Search, ShieldCheck, ShieldAlert, X, CornerDownLeft } from "lucide-react";
import { api, Deal } from "./api";

type PaletteItem = {
  id: string;
  label: string;
  href: string;
  group: "Workspaces" | "Facilities";
  detail: string;
};

const STATIC_WORKSPACES: PaletteItem[] = [
  {
    id: "ws:overview",
    label: "Overview",
    href: "/",
    group: "Workspaces",
    detail: "Portfolio command & active facilities",
  },
  {
    id: "ws:atlas",
    label: "Field atlas",
    href: "/atlas",
    group: "Workspaces",
    detail: "Sense-to-Silicon lifecycle floor, 6 SOTA pillars, 12 Why-Ladders & Zero-GPU labs",
  },
  {
    id: "ws:tabletop",
    label: "Tabletop studio",
    href: "/tabletop",
    group: "Workspaces",
    detail: "Gate 1 & Gate 4 integer-cent Wave 2 draw, waiver, spread & colo step-in rehearsals",
  },
  {
    id: "ws:boards",
    label: "Credit boards",
    href: "/boards",
    group: "Workspaces",
    detail: "Signal Desk close flow, quorum ladder & institutional gates",
  },
  {
    id: "ws:welcome",
    label: "Product overview",
    href: "/welcome",
    group: "Workspaces",
    detail: "Clearinghouse architecture & capabilities",
  },
  {
    id: "ws:collateral",
    label: "Collateral",
    href: "/collateral",
    group: "Workspaces",
    detail: "GPU inventory, haircuts & residual curves",
  },
  {
    id: "ws:radar",
    label: "Credit radar",
    href: "/radar",
    group: "Workspaces",
    detail: "Covenant triggers & early-warning alerts",
  },
  {
    id: "ws:abs-pools",
    label: "ABS pools",
    href: "/portfolio/abs-pools",
    group: "Workspaces",
    detail: "Securitized tranches & pool waterfall",
  },
  {
    id: "ws:oracle",
    label: "Oracle",
    href: "/oracle",
    group: "Workspaces",
    detail: "Telemetry feeds & market mark inputs",
  },
  {
    id: "ws:oracle-rentals",
    label: "Observed rental oracle",
    href: "/oracle/rentals",
    group: "Workspaces",
    detail: "Observed GPU hourly rental benchmarks",
  },
  {
    id: "ws:access-audit",
    label: "Access audit",
    href: "/security/access-audit",
    group: "Workspaces",
    detail: "Write ledger, idempotency & actor trail",
  },
  {
    id: "ws:custody-reviews",
    label: "Custody bundle reviews",
    href: "/security/custody-bundle-reviews",
    group: "Workspaces",
    detail: "Custodian attestation & bundle sign-off",
  },
  {
    id: "ws:verify",
    label: "Offline verifier",
    href: "/security/verify",
    group: "Workspaces",
    detail: "Deterministic evidence & signature verifier",
  },
];

function readWorkspaceAssertion(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return Boolean(window.sessionStorage.getItem("credit.workspace"));
  } catch {
    return false;
  }
}

export default function CommandPalette() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [hasAssertion, setHasAssertion] = useState(false);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [dealsLoaded, setDealsLoaded] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const syncSession = () => setHasAssertion(readWorkspaceAssertion());
    syncSession();
    window.addEventListener("focus", syncSession);
    window.addEventListener("storage", syncSession);
    return () => {
      window.removeEventListener("focus", syncSession);
      window.removeEventListener("storage", syncSession);
    };
  }, []);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((prev) => !prev);
      } else if (event.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    setHasAssertion(readWorkspaceAssertion());

    const focusTimer = window.setTimeout(() => {
      inputRef.current?.focus();
    }, 0);

    let cancelled = false;
    if (!dealsLoaded) {
      void api("/deals")
        .then((result) => {
          if (cancelled) return;
          if (Array.isArray(result)) {
            setDeals(result as Deal[]);
          }
          setDealsLoaded(true);
        })
        .catch(() => {
          // Silently tolerate 401/offline states so local/unauthenticated mode stays clean.
          if (!cancelled) {
            setDeals([]);
          }
        });
    }

    return () => {
      cancelled = true;
      window.clearTimeout(focusTimer);
    };
  }, [open, dealsLoaded]);

  const items = useMemo<PaletteItem[]>(() => {
    const facilityItems: PaletteItem[] = deals.flatMap((deal) => {
      const encodedId = encodeURIComponent(deal.id);
      return [
        {
          id: `deal:${deal.id}:room`,
          label: `${deal.name} · Deal room`,
          href: `/deals/${encodedId}`,
          group: "Facilities",
          detail: `Facility ${deal.id}`,
        },
        {
          id: `deal:${deal.id}:draws`,
          label: `${deal.name} · Draw review`,
          href: `/deals/${encodedId}/draws`,
          group: "Facilities",
          detail: `Draw requests for ${deal.id}`,
        },
      ];
    });
    return [...STATIC_WORKSPACES, ...facilityItems];
  }, [deals]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.href.toLowerCase().includes(q) ||
        item.detail.toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [items, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  function navigateTo(item: PaletteItem) {
    setOpen(false);
    router.push(item.href);
  }

  function handleInputKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (filtered.length > 0) {
        setActiveIndex((prev) => (prev + 1) % filtered.length);
      }
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (filtered.length > 0) {
        setActiveIndex((prev) => (prev - 1 + filtered.length) % filtered.length);
      }
    } else if (event.key === "Enter") {
      event.preventDefault();
      const target = filtered[activeIndex];
      if (target) {
        navigateTo(target);
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
    }
  }

  function clearSession() {
    try {
      window.sessionStorage.removeItem("credit.workspace");
    } catch {
      // Ignore storage access errors.
    }
    setHasAssertion(false);
    setDeals([]);
    setDealsLoaded(false);
  }

  const activeItem = filtered[activeIndex];

  return (
    <>
      <div
        role="region"
        aria-label="Workspace status and quick navigation"
        style={{
          borderBottom: "1px solid var(--line)",
          background: "var(--sand)",
          padding: "8px clamp(18px, 4vw, 64px)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "12px",
          flexWrap: "wrap",
          fontSize: "12px",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "6px",
              padding: "3px 10px",
              borderRadius: "var(--radius-inner, 6px)",
              border: "1px solid var(--line-strong, var(--line))",
              background: hasAssertion ? "var(--paper)" : "var(--peach-soft, var(--paper))",
              color: hasAssertion ? "var(--primary, var(--ink))" : "var(--rust-dark, var(--rust, var(--ink)))",
              fontWeight: 600,
              letterSpacing: "0.06em",
              fontFamily: "var(--font-label, sans-serif)",
            }}
          >
            {hasAssertion ? (
              <ShieldCheck size={14} aria-hidden="true" />
            ) : (
              <ShieldAlert size={14} aria-hidden="true" />
            )}
            {hasAssertion ? "AUTHENTICATED WORKSPACE" : "SYNTHETIC / LOCAL MODE"}
          </span>

          {hasAssertion && (
            <button
              type="button"
              onClick={clearSession}
              style={{
                background: "transparent",
                color: "var(--quiet, var(--muted))",
                border: "1px solid var(--line)",
                borderRadius: "var(--radius-inner, 6px)",
                padding: "3px 10px",
                fontSize: "12px",
                cursor: "pointer",
                fontFamily: "var(--font-label, sans-serif)",
              }}
            >
              Clear session
            </button>
          )}
        </div>

        <button
          type="button"
          onClick={() => setOpen(true)}
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: "8px",
            background: "var(--paper)",
            color: "var(--ink)",
            border: "1px solid var(--control-border, var(--line))",
            borderRadius: "var(--radius-inner, 6px)",
            padding: "4px 12px",
            fontSize: "12px",
            fontWeight: 500,
            cursor: "pointer",
            fontFamily: "var(--font-label, sans-serif)",
          }}
        >
          <Search size={13} aria-hidden="true" />
          <span>Command palette (⌘K)</span>
        </button>
      </div>

      {open && (
        <div
          onClick={(event) => {
            if (event.target === event.currentTarget) setOpen(false);
          }}
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 1000,
            background: "rgba(5, 8, 14, 0.72)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "flex-start",
            justifyContent: "center",
            padding: "min(12vh, 96px) 16px 24px",
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Command palette"
            style={{
              width: "100%",
              maxWidth: "620px",
              background: "var(--paper)",
              border: "1px solid var(--line-strong, var(--line))",
              borderRadius: "var(--radius, 10px)",
              boxShadow: "0 24px 64px rgba(0, 0, 0, 0.48)",
              overflow: "hidden",
              color: "var(--ink)",
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: "10px",
                padding: "12px 14px",
                borderBottom: "1px solid var(--line)",
                background: "var(--sand)",
              }}
            >
              <Search size={16} aria-hidden="true" style={{ color: "var(--quiet)", flexShrink: 0 }} />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={handleInputKeyDown}
                aria-label="Filter workspaces and facilities"
                aria-controls="command-palette-listbox"
                aria-activedescendant={activeItem ? activeItem.id : undefined}
                placeholder="Jump to workspace, facility, or verifier..."
                autoComplete="off"
                spellCheck={false}
                style={{
                  flex: 1,
                  border: "none",
                  background: "transparent",
                  color: "var(--ink)",
                  padding: "4px 2px",
                  outline: "none",
                  fontSize: "15px",
                }}
              />
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close command palette"
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  background: "transparent",
                  color: "var(--quiet)",
                  border: "1px solid var(--line)",
                  borderRadius: "6px",
                  padding: "4px 8px",
                  fontSize: "11px",
                  cursor: "pointer",
                  gap: "4px",
                }}
              >
                <X size={13} aria-hidden="true" />
                <span>Esc</span>
              </button>
            </div>

            <div
              id="command-palette-listbox"
              role="listbox"
              aria-label="Workspaces and facilities"
              style={{
                maxHeight: "min(56vh, 420px)",
                overflowY: "auto",
                padding: "8px",
              }}
            >
              {filtered.length === 0 ? (
                <p style={{ padding: "16px 12px", margin: 0, fontSize: "13px", color: "var(--quiet)" }}>
                  No matching workspace or facility for &ldquo;{query}&rdquo;.
                </p>
              ) : (
                filtered.map((item, index) => {
                  const isActive = index === activeIndex;
                  return (
                    <button
                      key={item.id}
                      id={item.id}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      onMouseEnter={() => setActiveIndex(index)}
                      onClick={() => navigateTo(item)}
                      style={{
                        width: "100%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "12px",
                        textAlign: "left",
                        padding: "10px 12px",
                        borderRadius: "var(--radius-inner, 6px)",
                        border: isActive
                          ? "1px solid var(--primary)"
                          : "1px solid transparent",
                        background: isActive ? "var(--sand)" : "transparent",
                        color: "var(--ink)",
                        cursor: "pointer",
                      }}
                    >
                      <span style={{ display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 }}>
                        <span style={{ fontSize: "14px", fontWeight: 600 }}>
                          {item.label}
                        </span>
                        <span style={{ fontSize: "12px", color: "var(--quiet)" }}>
                          {item.group} · {item.detail}
                        </span>
                      </span>
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "6px",
                          fontSize: "11px",
                          color: "var(--quiet)",
                          fontFamily: "Consolas, monospace",
                          flexShrink: 0,
                        }}
                      >
                        <span>{item.href}</span>
                        {isActive && <CornerDownLeft size={13} aria-hidden="true" />}
                      </span>
                    </button>
                  );
                })
              )}
            </div>

            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "12px",
                padding: "8px 14px",
                borderTop: "1px solid var(--line)",
                background: "var(--sand)",
                fontSize: "11px",
                color: "var(--quiet)",
              }}
            >
              <span>↑↓ Navigate · ↵ Open · Esc Close</span>
              <span>{filtered.length} destinations</span>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
