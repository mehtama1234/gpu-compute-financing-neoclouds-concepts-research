import Terminal from "../../../../components/terminal";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Terminal key={id} mode="Draw review" id={id} />;
}
