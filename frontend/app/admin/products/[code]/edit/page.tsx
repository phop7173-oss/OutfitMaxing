import { ProductWizard } from "../../../../../components/wizard";

export default async function EditProductPage({
  params,
}: {
  params: Promise<{ code: string }>;
}) {
  const { code } = await params;
  return <ProductWizard code={code} />;
}
