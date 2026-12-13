import { useState, useMemo, useEffect, useCallback } from "react";
import { ServiceType, SERVICE_CONFIGS } from "../services/TransactionAdapter/types";
import { RuleEngineService, PricingEvaluationResult } from "../services/RuleEngineAdapter";
import { CustomerData } from "../hooks/useCustomer";
import { useWalletSync } from "@/context/WalletSyncProvider";
import apiClient from "@/lib/api";

export interface PayoutTestModeState {
  isTestMode: boolean;
  executionMode: string;
  testWalletBalance: number | null;
  canSelectScenario: boolean;
  scenarios: string[];
}

export function useTransaction(service: ServiceType = "DMT", customer?: CustomerData | null) {
  const config = SERVICE_CONFIGS[service] || SERVICE_CONFIGS.DMT;
  const [amount, setAmount] = useState<number>(0);
  const [activeStep, setActiveStep] = useState<number>(1);
  const [isProcessing, setIsProcessing] = useState(false);
  const [payoutTestMode, setPayoutTestMode] = useState<PayoutTestModeState>({
    isTestMode: false,
    executionMode: "LIVE",
    testWalletBalance: null,
    canSelectScenario: false,
    scenarios: [],
  });

  const refreshTestModeStatus = useCallback(async () => {
    try {
      const res = await apiClient.get("/services/test-mode/status");
      const data = res?.data;
      if (data?.success && Array.isArray(data.services)) {
        const payoutSvc = data.services.find(
          (s: any) => String(s?.service_code || "").toUpperCase() === "PAYOUT"
        );
        const isTest = Boolean(payoutSvc?.test_mode_enabled || payoutSvc?.current_mode === "TEST");
        const bal = typeof data.test_wallet_balance === "number" ? data.test_wallet_balance : null;
        setPayoutTestMode({
          isTestMode: isTest,
          executionMode: String(payoutSvc?.current_mode || (isTest ? "TEST" : "LIVE")),
          testWalletBalance: bal,
          canSelectScenario: Boolean(data.can_select_scenario),
          scenarios: Array.isArray(payoutSvc?.scenarios) ? payoutSvc.scenarios : [],
        });
      }
    } catch {
      // Safe fallback to LIVE mode on network errors
    }
  }, []);

  useEffect(() => {
    void refreshTestModeStatus();
  }, [refreshTestModeStatus]);

  // Live wallet balance from API (when PAYOUT Test Mode is enabled, use isolated Test Wallet balance)
  const { walletData } = useWalletSync();
  const realWalletBal = walletData?.wallet_balance ?? 0;
  const currentBal =
    payoutTestMode.isTestMode && payoutTestMode.testWalletBalance !== null
      ? payoutTestMode.testWalletBalance
      : realWalletBal;

  // Dynamic Rule Engine Evaluation from backend configuration tables
  const pricingResult: PricingEvaluationResult = useMemo(() => {
    return RuleEngineService.evaluatePricing({
      service,
      amount,
      customerId: customer?.id,
      walletBalance: currentBal,
    });
  }, [service, amount, customer, currentBal]);

  return {
    config,
    amount,
    setAmount,
    pricingResult,
    payoutTestMode,
    refreshTestModeStatus,
    charges: pricingResult.convenienceFee,
    fee: pricingResult.convenienceFee,
    gst: pricingResult.gstAmount,
    tds: pricingResult.tdsAmount,
    commission: pricingResult.commission,
    netFee: pricingResult.netFee,
    totalPayable: pricingResult.totalPayable,
    balanceAfter: pricingResult.walletBalanceAfter,
    pricingVersion: pricingResult.pricingVersion,
    ruleId: pricingResult.ruleId,
    slabId: pricingResult.slabId,
    activeStep,
    setActiveStep,
    isProcessing,
    setIsProcessing,
  };
}
