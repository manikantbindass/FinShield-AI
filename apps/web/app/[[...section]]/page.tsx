import { notFound } from "next/navigation";
import { Workspace } from "@/components/workspace";
import { navigation } from "@/lib/navigation";

export default async function Page({ params }: { params: Promise<{ section?: string[] }> }) {
  const { section = [] } = await params;
  const slug = section[0] || "";
  if (section.length > 1 || !navigation.some((group) => group.items.some((item) => item.slug === slug))) {
    notFound();
  }
  return <Workspace slug={slug} />;
}
