import "./style.css";
import "./welcome/sd-kit/site.css";
import CommandPalette from "../components/command-palette";
export const metadata = {
  title: "ComputeCredit OS | GPU credit clearinghouse",
  description:
    "Evidence-linked GPU financing across underwriting, servicing, collateral, recovery, and ABS operations.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="research-dark">
      <body>
        <CommandPalette />
        {children}
      </body>
    </html>
  );
}
