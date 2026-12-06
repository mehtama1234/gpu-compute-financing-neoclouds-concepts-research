import AbsPoolTerminal from "../../../../components/abs-pool-terminal";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <AbsPoolTerminal id={(await params).id} />;
}
