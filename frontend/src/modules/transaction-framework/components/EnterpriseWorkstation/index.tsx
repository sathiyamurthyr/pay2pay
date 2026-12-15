import React, { useState, useEffect } from "react";
import { Box } from "@mui/material";
import { WorkstationStep1 } from "./WorkstationStep1";
import { WorkstationStep2 } from "./WorkstationStep2";
import { WorkstationStep4 } from "./WorkstationStep4";
import { CustomerData } from "../../hooks/useCustomer";
import { BeneficiaryData } from "../../hooks/useBeneficiary";
import { PricingEvaluationResult, RuleEngineService } from "../../services/RuleEngineAdapter";
import { type PayoutTestModeState } from "../../hooks/useTransaction";
import { useRetailerStore } from "@/stores/use-retailer-store";

export interface EnterpriseWorkstationProps {
  amount: number;
  onAmountChange: (val: number) => void;
  charges: number;
  totalPayable: number;
  customer: CustomerData | null;
  beneficiaries: BeneficiaryData[];
  selectedBeneficiary: BeneficiaryData | null;
  onSelectCustomer: (cust: CustomerData) => void;
  onSelectBeneficiary: (b: BeneficiaryData) => void;
  onToggleBeneficiaryFavorite?: (beneficiaryId: string) => Promise<any>;
  onSearchCustomer: (q: string) => void;
  onResetCustomer?: () => void;
  isSearching?: boolean;
  hasSearched?: boolean;
  pricingResult?: PricingEvaluationResult;
  isLoadingBeneficiaries?: boolean;
  payoutTestMode?: PayoutTestModeState;
  onRefreshTestModeStatus?: () => void;
}

export const EnterpriseWorkstationModule: React.FC<EnterpriseWorkstationProps> = ({
  amount,
  onAmountChange,
  charges,
  totalPayable,
  customer,
  beneficiaries,
  selectedBeneficiary,
  onSelectCustomer,
  onSelectBeneficiary,
  onToggleBeneficiaryFavorite,
  onSearchCustomer,
  onResetCustomer,
  isSearching = false,
  hasSearched = false,
  pricingResult: propsPricingResult,
  isLoadingBeneficiaries = false,
  payoutTestMode,
  onRefreshTestModeStatus,
}) => {
  const [currentStep, setCurrentStep] = useState<number>(1);
  const [selectedMode, setSelectedMode] = useState<"IMPS" | "NEFT" | "RTGS" | "UPI">("IMPS");
  const retailerWallet = useRetailerStore((state) => state.wallet);

  // Safely fallback to Step 1 only if customer is completely reset while on later steps
  useEffect(() => {
    if (!customer && currentStep > 1) {
      setCurrentStep(1);
    }
  }, [customer, currentStep]);

  // Dynamic Rule Engine Evaluation with Transaction Mode
  const effectiveWalletBal =
    payoutTestMode?.isTestMode && payoutTestMode.testWalletBalance !== null
      ? payoutTestMode.testWalletBalance
      : (retailerWallet.mainBalance ?? 235750.00);
  const pricingResult =
    propsPricingResult ||
    RuleEngineService.evaluatePricing({
      service: "DMT",
      amount,
      transactionMode: selectedMode,
      customerId: customer?.id,
      walletBalance: effectiveWalletBal,
    });

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "F2") {
        e.preventDefault();
        setCurrentStep(1);
      } else if (e.key === "F3" && customer) {
        e.preventDefault();
        setCurrentStep(2);
      } else if (e.key === "F4" && customer) {
        e.preventDefault();
        setCurrentStep(2);
      } else if (e.ctrlKey && e.key === "Enter") {
        e.preventDefault();
        if (currentStep === 1 && customer) setCurrentStep(2);
        else if (currentStep === 2 && selectedBeneficiary && amount > 0) setCurrentStep(3);
      } else if (e.key === "Escape") {
        if (currentStep > 1) setCurrentStep((prev) => prev - 1);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [currentStep, customer, selectedBeneficiary, amount]);

  return (
    <Box
      sx={{
        width: "100%",
        minHeight: "calc(100vh - 56px)",
        bgcolor: "var(--background-secondary, #F8FAFC)",
        color: "var(--text-primary, #0F172A)",
        overflowY: "auto",
        overflowX: "hidden",
        display: "flex",
        flexDirection: "column",
        p: { xs: 1, sm: 2 },
        pb: { xs: "100px", md: 6 },
        boxSizing: "border-box",
      }}
    >
      {/* WORKSTATION BODY */}
      <Box sx={{ flex: 1, width: "100%", pb: { xs: 2, md: 4 } }}>
        {currentStep === 1 && (
          <WorkstationStep1
            customer={customer}
            onSearchCustomer={onSearchCustomer}
            onSelectCustomer={(c) => {
              onSelectCustomer(c);
              setCurrentStep(2);
            }}
            onContinue={() => setCurrentStep(2)}
            onResetCustomer={onResetCustomer}
            isSearching={isSearching}
            hasSearched={hasSearched}
          />
        )}

        {currentStep === 2 && (
          <WorkstationStep2
            customer={customer}
            beneficiaries={beneficiaries}
            selectedBeneficiary={selectedBeneficiary}
            onSelectBeneficiary={onSelectBeneficiary}
            onToggleBeneficiaryFavorite={onToggleBeneficiaryFavorite}
            amount={amount}
            onAmountChange={onAmountChange}
            pricingResult={pricingResult}
            selectedMode={selectedMode}
            onModeChange={(mode) => setSelectedMode(mode)}
            onBack={() => setCurrentStep(1)}
            onContinue={() => setCurrentStep(3)}
            payoutTestMode={payoutTestMode}
            isLoading={isLoadingBeneficiaries}
          />
        )}

        {currentStep === 3 && (
          <WorkstationStep4
            customer={customer}
            beneficiary={selectedBeneficiary}
            amount={amount}
            charges={pricingResult.convenienceFee}
            gstAmount={pricingResult.gstAmount}
            totalPayable={pricingResult.totalPayable}
            transactionMode={selectedMode}
            payoutTestMode={payoutTestMode}
            onRefreshTestModeStatus={onRefreshTestModeStatus}
            onBack={() => setCurrentStep(2)}
            onAuthorize={() => {
              onAmountChange(0);
              setCurrentStep(1);
            }}
          />
        )}
      </Box>
    </Box>
  );
};
