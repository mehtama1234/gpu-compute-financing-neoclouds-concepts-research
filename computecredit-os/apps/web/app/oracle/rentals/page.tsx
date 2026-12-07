import Link from "next/link";
import PrimaryNavigation from "../../../components/primary-navigation";
import RentalOracleWorkbench from "../../../components/rental-oracle-workbench";

export const metadata = {
  title: "Observed rental oracle | ComputeCredit OS",
  description: "Record, review, publish, and replay permissioned GPU rental evidence.",
};

export default function RentalOraclePage() {
  return <>
    <header>
      <Link className="brand" href="/">ComputeCredit <small>OS</small></Link>
      <Link className="welcome-text-link terminal-about-link" href="/welcome">Product overview</Link>
    </header>
    <main className="shell">
      <PrimaryNavigation current="Oracle" />
      <p className="eyebrow">Oracle · observed rental source lifecycle</p>
      <h1>Permissioned rental observations</h1>
      <RentalOracleWorkbench />
    </main>
  </>;
}
