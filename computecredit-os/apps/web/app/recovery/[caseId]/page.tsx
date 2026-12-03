import Terminal from "../../../components/terminal";
export default async function Page({
  params,
}: {
  params: Promise<{ caseId: string }>;
}) {
  return <Terminal mode="Recovery" id={(await params).caseId} />;
}
