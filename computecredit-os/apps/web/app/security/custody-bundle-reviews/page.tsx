import Link from "next/link";
import CustodyBundleReviewWorkbench from "../../../components/custody-bundle-review";
import PrimaryNavigation from "../../../components/primary-navigation";

export const metadata = {
  title: "Custody bundle review | ComputeCredit OS",
  description: "Verify and register a signed offline lifecycle custody bundle review.",
};

export default function CustodyBundleReviewPage() {
  return (
    <>
      <header>
        <Link className="brand" href="/">ComputeCredit <small>OS</small></Link>
        <Link className="welcome-text-link terminal-about-link" href="/welcome">Product overview</Link>
      </header>
      <main className="shell">
        <PrimaryNavigation current="Custody review" />
        <p className="eyebrow">Security · lifecycle evidence review</p>
        <h1>Custody bundle review</h1>
        <CustodyBundleReviewWorkbench />
      </main>
    </>
  );
}
