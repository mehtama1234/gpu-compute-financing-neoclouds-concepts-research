import Terminal from "../../../components/terminal";
export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return <Terminal mode="Deal room" id={(await params).id} />;
}
