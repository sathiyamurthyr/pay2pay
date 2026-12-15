import React from "react";
import { AuditPortalShell } from "@/components/audit/AuditPortalShell";

export default function AuditRootLayout({ children }: { children: React.ReactNode }) {
  return <AuditPortalShell>{children}</AuditPortalShell>;
}
