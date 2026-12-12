"use client";

import React from "react";
import { RetailerRechargeReport } from "@/modules/reports/RetailerRechargeReport";

export default function AdminRechargeTransactionsReportPage() {
  return (
    <RetailerRechargeReport
      portalType="admin"
      title="Recharge Transactions Report"
      subtitle="Prepaid Recharge and Postpaid Bill Payment Transaction History"
    />
  );
}
