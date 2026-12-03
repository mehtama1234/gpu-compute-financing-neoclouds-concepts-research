type Claim = {
  id: string;
  label: string;
  claim: string;
  excerpt: string;
  issuer: string;
  recorded_by?: string;
  issued_on: string;
};
export type Conflict = {
  subject: string;
  rule: string;
  governing: Claim[];
  competing: Claim[];
};
const rules: Record<string, string> = {
  same_issue_unresolved:
    "Equal issue dates and inconsistent facts. Obtain clarification before funding.",
  latest_issue_governs: "The later issue of the same evidence type governs.",
  executed_cutoff_governs:
    "The executed cutoff governs. Correspondence cannot amend the order.",
  executed_amendment_governs:
    "The executed amendment changes the original cutoff.",
  actual_acceptance_governs:
    "Actual customer acceptance takes precedence over the site forecast.",
  ledger_governs_over_borrower:
    "The facility ledger governs until the encumbrance is released or repaid.",
};
function Claims({ items }: { items: Claim[] }) {
  return (
    <>
      {items.length
        ? items.map((c) => (
            <details key={c.id}>
              <summary>
                {c.label} · {c.claim}
              </summary>
              <blockquote>{c.excerpt}</blockquote>
              <small>
                {[c.issuer, c.recorded_by && "Recorded by " + c.recorded_by, c.issued_on, c.id].filter(Boolean).join(" · ")}
              </small>
            </details>
          ))
        : "Unresolved"}
    </>
  );
}
export function SourceConflicts({ items }: { items?: Conflict[] }) {
  if (!items?.length) return null;
  return (
    <table>
      <caption>Source conflicts</caption>
      <thead>
        <tr>
          <th>Governing claim</th>
          <th>Competing claims</th>
          <th>Decision rule</th>
        </tr>
      </thead>
      <tbody>
        {items.map((c, i) => (
          <tr key={i}>
            <td>
              <Claims items={c.governing} />
            </td>
            <td>
              <Claims items={c.competing} />
            </td>
            <td>{rules[c.rule]}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
