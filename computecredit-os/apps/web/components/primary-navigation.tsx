import Link from "next/link";

type Workspace =
  | "Overview"
  | "Deal room"
  | "Draw review"
  | "Collateral"
  | "Monitoring"
  | "Recovery"
  | "ABS pools"
  | "Oracle";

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
    { label: "Deal room", href: dealHref },
    { label: "Draw review", href: drawHref },
    { label: "Collateral", href: "/collateral" },
    { label: "Monitoring", href: "/radar" },
    { label: "Recovery", href: recoveryHref },
    { label: "ABS pools", href: "/portfolio/abs-pools" },
    { label: "Oracle", href: "/oracle" },
  ];

  return (
    <nav className="primary-navigation" aria-label="Primary workspaces">
      {links.map((link) => (
        <Link
          className={current === link.label ? "active" : ""}
          href={link.href}
          key={link.label}
          aria-current={current === link.label ? "page" : undefined}
        >
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
