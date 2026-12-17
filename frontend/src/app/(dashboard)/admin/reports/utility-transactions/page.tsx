"use client";

import React from "react";
import { UtilityTransactionReport } from "@/modules/reports/UtilityTransactionReport";

export default function AdminUtilityTransactionsReportPage() {
  return (
    <UtilityTransactionReport
      portalType="admin"
      title="Utility / BBPS Transaction Report"
      subtitle="Company, Domain & Retailer Utility Bill Payment Reconciliation History"
    />
  );
}
