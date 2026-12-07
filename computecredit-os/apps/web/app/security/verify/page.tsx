import Link from "next/link";
import OfflineVerifierWorkbench from "../../../components/offline-verifier-workbench";
import PrimaryNavigation from "../../../components/primary-navigation";

export const metadata = {
  title: "Offline cryptographic verifier | ComputeCredit OS",
  description:
    "Zero-server-trust browser-local SHA-256 and Ed25519 verifier for exported ComputeCredit artifacts and WORM audit chains.",
};

export default function OfflineVerifierPage() {
  return (
    <>
      <header>
        <Link className="brand" href="/">ComputeCredit <small>OS</small></Link>
        <Link className="welcome-text-link terminal-about-link" href="/welcome">Product overview</Link>
      </header>
      <main className="shell">
        <PrimaryNavigation current="Offline verifier" />
        <p className="eyebrow">Security · zero-server-trust offline verification</p>
        <OfflineVerifierWorkbench />
      </main>
    </>
  );
}
