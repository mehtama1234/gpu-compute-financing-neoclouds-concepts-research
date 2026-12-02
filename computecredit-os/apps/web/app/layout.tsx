import "./style.css";
export const metadata = {
  title: "ComputeCredit OS | Credit terminal",
  description: "GPU infrastructure credit workspaces",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
