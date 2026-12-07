import Link from "next/link";
import Terminal from "../../components/terminal";
export default function Page() {
  return <>
    <div className="shell oracle-rentals-link">
      <Link className="button" href="/oracle/rentals">Observed rental source workbench →</Link>
    </div>
    <Terminal mode="Oracle" />
  </>;
}
