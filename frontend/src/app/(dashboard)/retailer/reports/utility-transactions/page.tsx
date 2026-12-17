"use client";

import React from "react";
import { UtilityTransactionReport } from "@/modules/reports/UtilityTransactionReport";

export default function RetailerUtilityTransactionsReportPage() {
  return (
    <UtilityTransactionReport
      portalType="retailer"
      title="Utility / BBPS Transaction Report"
      subtitle="Electricity, FASTag, Insurance, Gas, LPG, Water, Postpaid & DTH Payment History"
    />
  );
}
