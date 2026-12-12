import { useState, useEffect, useRef } from "react";
import apiClient from "@/lib/api";
import { retailerApi } from "@/services/retailer-api";
import { CustomerData } from "./useCustomer";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";

export interface TransactionRecord {
  id: string;
  date: string;
  time: string;
  amount: number;
  status: "SUCCESS" | "FAILED" | "PENDING";
  reference: string;
  channel: string;
  settlementTime: string;
}

export interface BeneficiaryData {
  id: string;
  beneficiaryCode?: string;
  name: string;
  relationship?: string;
  accountNumber: string;
  maskedAccountNumber?: string;
  ifsc: string;
  ifscPrefix?: string;
  bankCode?: string;
  bankShortName?: string;
  branchName?: string;
  bankName: string;
  isVerified: boolean;
  verificationStatus?: string;
  isFavorite: boolean;
  lastUsedAt?: string;
  transferCount?: number;
  status?: string;
  preferredGateway?: string;
  dailyUsage?: number;
  monthlyUsage?: number;
  dailyRemaining?: number;
  monthlyRemaining?: number;
  monthlyLimit?: number;
  todayReceived?: number;
  todayRemaining?: number;
  riskScore?: number;
  avgTransfer?: number;
  lastTransferAmount?: number;
  lastTransferDate?: string;
  createdDate?: string;
  recentTransactions?: TransactionRecord[];
  notes?: string;
}

export function deduplicateBeneficiaries(list: BeneficiaryData[]): BeneficiaryData[] {
  if (!Array.isArray(list) || list.length === 0) return [];
  const seenFull = new Set<string>();
  const seenMask = new Set<string>();
  const result: BeneficiaryData[] = [];

  // Pass 1: Prioritize full / unmasked accounts
  for (const b of list) {
    if (!b) continue;
    const cleanDigits = (b.accountNumber || "").replace(/\D/g, "");
    const ifsc = (b.ifsc || "").trim().toUpperCase();
    if (cleanDigits.length >= 8) {
      const fullKey = `${cleanDigits}_${ifsc}`;
      const maskKey = `${cleanDigits.slice(-4)}_${ifsc}`;
      if (!seenFull.has(fullKey)) {
        seenFull.add(fullKey);
        seenMask.add(maskKey);
        result.push(b);
      }
    }
  }

  // Pass 2: Add masked accounts only if not already covered by full account
  for (const b of list) {
    if (!b) continue;
    const cleanDigits = (b.accountNumber || "").replace(/\D/g, "");
    const ifsc = (b.ifsc || "").trim().toUpperCase();
    if (cleanDigits.length < 8 && cleanDigits.length >= 4) {
      const maskKey = `${cleanDigits.slice(-4)}_${ifsc}`;
      if (!seenMask.has(maskKey)) {
        seenMask.add(maskKey);
        result.push(b);
      }
    } else if (cleanDigits.length < 4 && b.accountNumber) {
      const rawKey = `${b.accountNumber.trim()}_${ifsc}`;
      if (!seenFull.has(rawKey)) {
        seenFull.add(rawKey);
        result.push(b);
      }
    }
  }

  return result;
}

export function useBeneficiary(selectedCustomer: CustomerData | null) {
  const [beneficiaries, setBeneficiaries] = useState<BeneficiaryData[]>([]);
  const [selectedBeneficiary, setSelectedBeneficiary] = useState<BeneficiaryData | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const togglingFavIdsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    // 1. Immediately clear beneficiary list when customer changes
    setBeneficiaries([]);
    setSelectedBeneficiary(null);
    setError(null);

    const customerLookupId =
      (selectedCustomer as any)?.public_id ||
      (selectedCustomer as any)?.customer_id ||
      selectedCustomer?.id ||
      (selectedCustomer as any)?.customer_number ||
      (selectedCustomer as any)?.mobile_number ||
      selectedCustomer?.mobile ||
      "";

    if (!selectedCustomer || !customerLookupId) {
      setIsLoading(false);
      return;
    }

    let isMounted = true;
    setIsLoading(true);

    const fetchBeneficiaries = async () => {
      try {
        const tenantId = typeof window !== "undefined" ? localStorage.getItem("p2p_tenant_id") || undefined : undefined;
        const companyId = typeof window !== "undefined" ? localStorage.getItem("p2p_company_id") || undefined : undefined;
        const storeId = typeof window !== "undefined" ? localStorage.getItem("p2p_store_id") || undefined : undefined;

        const queryParams: Record<string, any> = {
          customer_id: customerLookupId,
          status: "ACTIVE",
          is_deleted: false,
        };
        if (tenantId) queryParams.tenant_id = tenantId;
        if (companyId) queryParams.company_id = companyId;
        if (storeId) queryParams.store_id = storeId;

        const response = await apiClient.get("/beneficiaries", {
          params: queryParams,
        });

        const resData = response.data?.data || response.data;

        if (isMounted) {
          let customerPreloadedList: BeneficiaryData[] = [];
          if (Array.isArray((selectedCustomer as any)?.beneficiaries) && (selectedCustomer as any).beneficiaries.length > 0) {
            customerPreloadedList = (selectedCustomer as any).beneficiaries.map((b: any, index: number) => {
              const acc = b.accountNumber || b.account_number || b.account_number_masked || b.masked_account_number || "";
              const masked = b.maskedAccountNumber || b.account_number_masked || b.masked_account_number || (acc.length > 4 ? `XXXX-XXXX-${acc.slice(-4)}` : acc);
              const vStatus = String(
                b.verification_status || b.verificationStatus || (b.isVerified === true || b.status === "VERIFIED" ? "VERIFIED" : "PENDING")
              ).toUpperCase();
              return {
                id: String(b.id || b.public_id || `BEN-${index + 1}`),
                beneficiaryCode: b.beneficiaryCode || b.beneficiary_number || b.beneficiary_code || `BEN-00${index + 1}`,
                name: b.name || b.full_name || b.beneficiary_name || "Beneficiary Account",
                relationship: b.relationship || "Family",
                accountNumber: acc,
                maskedAccountNumber: masked,
                ifsc: (b.ifsc || b.ifsc_code || "").trim().toUpperCase(),
                ifscPrefix: b.ifsc_prefix || b.ifscPrefix || "",
                bankCode: b.bank_code || b.bankCode || "",
                bankShortName: b.bank_short_name || b.short_name || b.bankShortName || "",
                branchName: b.branchName || b.branch_name || "Main Branch",
                bankName: (b.bankName && b.bankName !== "Bank Account") ? b.bankName : (b.bank_name && b.bank_name !== "Bank Account") ? b.bank_name : "Partner Bank",
                isVerified: vStatus === "VERIFIED",
                verificationStatus: vStatus,
                isFavorite: Boolean(b.isFavorite ?? b.is_favourite ?? false),
                lastUsedAt: b.lastUsedAt || b.last_used_at || "Active",
                transferCount: b.transferCount ?? b.transfer_count ?? 0,
                status: b.status || b.beneficiary_status || "ACTIVE",
                preferredGateway: b.preferredGateway || "DirectGateway",
                dailyUsage: b.dailyUsage ?? 0,
                monthlyUsage: b.monthlyUsage ?? 0,
                dailyRemaining: b.dailyRemaining ?? 50000,
                monthlyRemaining: b.monthlyRemaining ?? 200000,
                notes: b.notes || "",
              };
            });
          }

          let mapped: BeneficiaryData[] = [];
          if (Array.isArray(resData) && resData.length > 0) {
            mapped = resData.map((b: any, index: number) => {
              const acc = b.account_number || b.accountNumber || b.account_number_masked || b.masked_account_number || "";
              const masked = b.account_number_masked || b.masked_account_number || b.maskedAccountNumber || (acc.length > 4 ? `XXXX-XXXX-${acc.slice(-4)}` : acc);
              const vStatus = String(
                b.verification_status || b.verificationStatus || (b.is_verified === true || b.status === "VERIFIED" ? "VERIFIED" : "PENDING")
              ).toUpperCase();
              return {
                id: String(b.public_id || b.id || `BEN-${index + 1}`),
                beneficiaryCode: b.beneficiary_number || b.beneficiary_code || `BEN-00${index + 1}`,
                name: b.full_name || b.name || b.beneficiary_name || b.account_holder_name || "Beneficiary Account",
                relationship: b.relationship || "Family",
                accountNumber: acc,
                maskedAccountNumber: masked,
                ifsc: (b.ifsc || b.ifsc_code || "").trim().toUpperCase(),
                ifscPrefix: b.ifsc_prefix || b.ifscPrefix || "",
                bankCode: b.bank_code || b.bankCode || "",
                bankShortName: b.bank_short_name || b.short_name || b.bankShortName || "",
                branchName: b.branch_name || b.branch || "Main Branch",
                bankName: (b.bank_name && b.bank_name !== "Bank Account") ? b.bank_name : (b.bankName && b.bankName !== "Bank Account") ? b.bankName : "Partner Bank",
                isVerified: vStatus === "VERIFIED",
                verificationStatus: vStatus,
                isFavorite: Boolean(b.is_favourite ?? b.is_favorite ?? false),
                lastUsedAt: b.last_used_at || b.registration_date || "Active",
                transferCount: b.transfer_count ?? 0,
                status: b.beneficiary_status || b.status || "ACTIVE",
                preferredGateway: b.preferred_gateway || "DirectGateway",
                dailyUsage: b.daily_usage ?? 0,
                monthlyUsage: b.monthly_usage ?? 0,
                dailyRemaining: b.daily_remaining ?? 50000,
                monthlyRemaining: b.monthly_remaining ?? 200000,
                notes: b.notes || "",
              };
            });
          }

          // Combine and deduplicate beneficiaries, prioritizing authoritative /beneficiaries DB payload
          const combinedRaw = [...mapped, ...customerPreloadedList];
          const dedupedList = deduplicateBeneficiaries(combinedRaw);

          // Sort Favourite DESC, Transfer Count DESC
          dedupedList.sort((a, b) => {
            if (a.isFavorite !== b.isFavorite) return a.isFavorite ? -1 : 1;
            return (b.transferCount || 0) - (a.transferCount || 0);
          });

          setBeneficiaries(dedupedList);

          const memorySelected = useTransactionMemoryStore.getState().selectedBeneficiary;
          const sessionSelectedAcc = typeof window !== "undefined" ? sessionStorage.getItem("selectedBeneficiaryAccount") : null;

          let matchedBene: BeneficiaryData | null = null;

          if (sessionSelectedAcc) {
            const cleanSessionDigits = sessionSelectedAcc.replace(/\D/g, "");
            matchedBene = dedupedList.find((b) => {
              const bDigits = (b.accountNumber || "").replace(/\D/g, "");
              return (
                b.accountNumber === sessionSelectedAcc ||
                (cleanSessionDigits && bDigits === cleanSessionDigits) ||
                (cleanSessionDigits.length >= 4 && bDigits.slice(-4) === cleanSessionDigits.slice(-4))
              );
            }) || null;
          }

          if (!matchedBene && memorySelected) {
            const cleanMemDigits = (memorySelected.accountNumber || "").replace(/\D/g, "");
            matchedBene = dedupedList.find((b) => {
              const bDigits = (b.accountNumber || "").replace(/\D/g, "");
              return (
                b.id === memorySelected.id ||
                b.accountNumber === memorySelected.accountNumber ||
                (cleanMemDigits && bDigits === cleanMemDigits) ||
                (cleanMemDigits.length >= 4 && bDigits.slice(-4) === cleanMemDigits.slice(-4))
              );
            }) || null;
          }

          if (matchedBene) {
            setSelectedBeneficiary(matchedBene);
            useTransactionMemoryStore.getState().setSelectedBeneficiary(matchedBene);
          } else if (dedupedList.length > 0) {
            setSelectedBeneficiary(dedupedList[0]);
          } else {
            setSelectedBeneficiary(null);
          }
        }
      } catch (err: any) {
        console.warn("Multi-tenant Beneficiary API fetch error:", err);
        if (isMounted) {
          setError(err?.message || "Failed to load beneficiaries from server.");
          setSelectedBeneficiary(null);
        }
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    };

    fetchBeneficiaries();

    return () => {
      isMounted = false;
    };
  }, [
    selectedCustomer?.id,
    (selectedCustomer as any)?.public_id,
    (selectedCustomer as any)?.customer_number,
    (selectedCustomer as any)?.mobile_number,
    selectedCustomer?.mobile,
  ]);

  const deleteBeneficiary = async (beneficiaryId: string, reason?: string) => {
    try {
      const custId = selectedCustomer?.id || (selectedCustomer as any)?.public_id;
      const res = await retailerApi.softDeleteBeneficiary(beneficiaryId, custId, reason);

      setBeneficiaries((prev) => {
        const nextList = prev.filter((b) => b.id !== beneficiaryId && b.beneficiaryCode !== beneficiaryId);
        if (selectedBeneficiary?.id === beneficiaryId || selectedBeneficiary?.beneficiaryCode === beneficiaryId) {
          const newSelected = nextList.length > 0 ? nextList[0] : null;
          setSelectedBeneficiary(newSelected);
          useTransactionMemoryStore.getState().setSelectedBeneficiary(newSelected);
        }
        return nextList;
      });

      return res;
    } catch (err: any) {
      console.error("Failed to delete beneficiary:", err);
      throw err;
    }
  };

  const fetchBeneficiaryLimits = async (beneficiaryId: string) => {
    if (!beneficiaryId) return null;
    try {
      const response = await apiClient.get(`/beneficiaries/${beneficiaryId}/limits`);
      const limitData = response.data?.data || response.data;
      if (limitData) {
        const freshDailyRem = Number(limitData.daily_remaining ?? 50000);
        const freshMonthlyRem = Number(limitData.monthly_remaining ?? 200000);
        const isActive = Boolean(limitData.is_active ?? true);
        const isVerified = Boolean(limitData.is_verified ?? true);

        const logPayload = {
          beneficiary_id: beneficiaryId,
          daily_limit: Number(limitData.daily_limit ?? 50000),
          daily_used: Number(limitData.daily_used ?? 0),
          daily_remaining: freshDailyRem,
          monthly_limit: Number(limitData.monthly_limit ?? 200000),
          monthly_used: Number(limitData.monthly_used ?? 0),
          monthly_remaining: freshMonthlyRem,
          is_active: isActive,
          is_verified: isVerified,
        };

        if (process.env.NODE_ENV !== "production") {
          console.log("[Beneficiary Limit Validation]", logPayload);
        }

        setSelectedBeneficiary((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            dailyUsage: logPayload.daily_used,
            monthlyUsage: logPayload.monthly_used,
            dailyRemaining: freshDailyRem,
            monthlyRemaining: freshMonthlyRem,
            status: isActive ? "ACTIVE" : "INACTIVE",
            isVerified: isVerified,
          };
        });

        return logPayload;
      }
    } catch (err) {
      console.warn("Failed to fetch beneficiary limits from backend, using fallback limits:", err);
      return {
        beneficiary_id: beneficiaryId,
        daily_limit: 50000,
        daily_used: 0,
        daily_remaining: 50000,
        monthly_limit: 200000,
        monthly_used: 0,
        monthly_remaining: 200000,
        is_active: true,
        is_verified: true,
      };
    }
    return null;
  };

  const syncFavoriteInState = (beneficiaryId: string, favValue: boolean) => {
    setBeneficiaries((prev) =>
      prev.map((b) => (b.id === beneficiaryId || b.beneficiaryCode === beneficiaryId ? { ...b, isFavorite: favValue } : b))
    );
    setSelectedBeneficiary((prev) =>
      prev && (prev.id === beneficiaryId || prev.beneficiaryCode === beneficiaryId)
        ? { ...prev, isFavorite: favValue }
        : prev
    );
    const memSelected = useTransactionMemoryStore.getState().selectedBeneficiary;
    if (memSelected && (memSelected.id === beneficiaryId || memSelected.beneficiaryCode === beneficiaryId)) {
      useTransactionMemoryStore.getState().setSelectedBeneficiary({ ...memSelected, isFavorite: favValue });
    }
  };

  const toggleFavoriteBeneficiary = async (beneficiaryId: string) => {
    if (!beneficiaryId || togglingFavIdsRef.current.has(beneficiaryId)) return null;
    const currentItem = beneficiaries.find(
      (b) => b.id === beneficiaryId || b.beneficiaryCode === beneficiaryId
    );
    const previousFav = Boolean(currentItem?.isFavorite);
    togglingFavIdsRef.current.add(beneficiaryId);
    syncFavoriteInState(beneficiaryId, !previousFav);
    try {
      const res = await retailerApi.toggleBeneficiaryFavorite(beneficiaryId);
      if (res?.status === "ERROR" || res?.success === false) {
        throw new Error(res?.message || "Failed to update beneficiary favorite state");
      }
      const rawFav = res?.data?.is_favourite ?? res?.data?.is_favorite;
      const finalFav = typeof rawFav === "boolean" ? rawFav : !previousFav;
      syncFavoriteInState(beneficiaryId, finalFav);
      return res;
    } catch (err) {
      console.error("Failed to toggle beneficiary favorite in DB:", err);
      syncFavoriteInState(beneficiaryId, previousFav);
      throw err;
    } finally {
      togglingFavIdsRef.current.delete(beneficiaryId);
    }
  };

  return { beneficiaries, setBeneficiaries, selectedBeneficiary, setSelectedBeneficiary, deleteBeneficiary, fetchBeneficiaryLimits, toggleFavoriteBeneficiary, toggleFavorite: toggleFavoriteBeneficiary, isLoading, error };
}
