import Link from "next/link";

type Workspace =
  | "Overview"
  | "Field atlas"
  | "Tabletop"
  | "Credit boards"
  | "Deal room"
  | "Draw review"
  | "Collateral"
  | "Radar"
  | "Recovery"
  | "ABS pools"
  | "Oracle"
  | "Access audit"
  | "Custody review"
  | "Offline verifier";

export default function PrimaryNavigation({
  current,
  dealId,
  caseId,
}: {
  current: Workspace;
  dealId?: string;
  caseId?: string;
}) {
  const dealHref = dealId ? `/deals/${encodeURIComponent(dealId)}` : "/";
  const drawHref = dealId ? `${dealHref}/draws` : "/";
  const recoveryHref = caseId
    ? `/recovery/${encodeURIComponent(caseId)}`
    : dealHref;
  const links: { label: Workspace; href: string }[] = [
    { label: "Overview", href: "/" },
    { label: "Field atlas", href: "/atlas" },
    { label: "Tabletop", href: "/tabletop" },
    { label: "Credit boards", href: "/boards" },
    { label: "Deal room", href: dealHref },
    { label: "Draw review", href: drawHref },
    { label: "Collateral", href: "/collateral" },
    { label: "Radar", href: "/radar" },
    { label: "Recovery", href: recoveryHref },
    { label: "ABS pools", href: "/portfolio/abs-pools" },
    { label: "Oracle", href: "/oracle" },
    { label: "Access audit", href: "/security/access-audit" },
    { label: "Custody review", href: "/security/custody-bundle-reviews" },
    { label: "Offline verifier", href: "/security/verify" },
  ];

  return (
    <div className="sd-seg primary-navigation-shell">
      <nav className="primary-navigation sd-seg__row" aria-label="Primary workspaces">
        {links.map((link) => (
          <Link
            className="sd-seg__btn"
            href={link.href}
            key={link.label}
            aria-current={current === link.label ? "page" : undefined}
          >
            {link.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
