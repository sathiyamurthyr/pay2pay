"use client";

import { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { EntityDirectoryWorkspace } from "@/components/admin/EntityDirectoryWorkspace";

function RetailersPageInner() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const tab = searchParams.get("tab");

  useEffect(() => {
    if (tab === "sd") router.replace("/admin/super-distributors");
    else if (tab === "distributors") router.replace("/admin/distributors");
  }, [tab, router]);

  if (tab === "sd" || tab === "distributors") return null;
  return <EntityDirectoryWorkspace entityType="retailers" />;
}

export default function RetailersDirectoryPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-gray-500">Loading Retailers Directory...</div>}>
      <RetailersPageInner />
    </Suspense>
  );
}
