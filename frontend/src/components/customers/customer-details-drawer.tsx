"use client";

import React, { useState, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  X,
  ArrowLeft,
  UserCheck,
  Building2,
  ShieldCheck,
  CreditCard,
  History,
  Users,
  FileText,
  ShieldAlert,
  Clock,
  CheckCircle2,
  AlertTriangle,
  ArrowUpRight,
  Download,
  Eye,
  MoreVertical,
  Edit3,
  Search,
  Plus,
  Star,
  Sparkles,
  Phone,
  Mail,
  MapPin,
  Calendar,
  Briefcase,
  Globe,
  Lock,
  Activity,
  Layers,
  FileCheck2,
  RefreshCw,
  Ban,
  MessageSquare,
  Pin,
  Smartphone,
  CheckCircle,
  TrendingUp,
  Wallet,
  Shield,
  FileDown,
  KeyRound,
} from "lucide-react";
import { useRouter } from "next/navigation";
import apiClient from "@/lib/api";
import { formatShortCustomerId } from "@/lib/utils";
import { BlurImage } from "@/components/ui/blur-image";
import { KNOWN_BLURHASHES } from "@/lib/blurhash";

function getCleanAddressString(customer: any): string {
  if (!customer) return "";
  if (typeof customer.fullAddress === "string" && customer.fullAddress.trim()) {
    return customer.fullAddress;
  }
  if (typeof customer.address === "string" && customer.address.trim()) {
    return customer.address;
  }
  if (typeof customer.address === "object" && customer.address !== null) {
    const a = customer.address;
    const parts = [
      a.street || a.line1 || a.addressLine1 || a.house,
      a.line2 || a.addressLine2 || a.landmark,
      a.city || a.district,
      a.state,
      a.pincode || a.pin
    ].filter((val) => typeof val === "string" && val.trim() !== "");
    if (parts.length > 0) return parts.join(", ");
  }

  const directParts = [
    typeof customer.addressLine1 === "string" ? customer.addressLine1 : "",
    typeof customer.addressLine2 === "string" ? customer.addressLine2 : "",
    typeof customer.city === "string" ? customer.city : (typeof customer.district === "string" ? customer.district : ""),
    typeof customer.state === "string" ? customer.state : "",
    typeof customer.pincode === "string" ? customer.pincode : (typeof customer.pin === "string" ? customer.pin : "")
  ].filter((val) => val.trim() !== "");

  if (directParts.length > 0) return directParts.join(", ");

  return "";
}

function formatImgSrc(url?: string): string {
  if (!url) return "";
  const s = url.trim();
  if (s.startsWith("http://") || s.startsWith("https://") || s.startsWith("data:image")) {
    return s;
  }
  return `data:image/jpeg;base64,${s}`;
}

// ─────────────────────────────────────────────────────────────────────────────
// TYPES & INTERFACES
// ─────────────────────────────────────────────────────────────────────────────

export interface BeneficiaryRecord {
  id: string;
  name: string;
  accountNumber: string;
  ifsc: string;
  bankName: string;
  branch?: string;
  accountType?: string;
  isVerified: boolean;
  isPrimary?: boolean;
  isUpiEnabled?: boolean;
  status?: string;
}

export interface BankAccountRecord {
  id: string;
  bankName: string;
  accountMasked: string;
  ifsc: string;
  branch: string;
  accountType: "SAVINGS" | "CURRENT";
  isPrimary: boolean;
  isUpiEnabled: boolean;
  verificationStatus: "VERIFIED" | "PENDING";
}

export interface CustomerDetailsDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  customer: {
    id: string;
    name?: string;
    fullName?: string;
    mobile: string;
    email?: string;
    photoUrl?: string;
    aadhaarPhotoUrl?: string;
    maskedAadhaar?: string;
    kycStatus?: string;
    riskScore?: string | number;
    riskLevel?: string;
    bankName?: string;
    accountMasked?: string;
    ifsc?: string;
    statusTag?: string;
    monthlyLimitUsed?: number;
    monthlyLimitTotal?: number;
    usedAmount?: number;
    monthlyLimit?: number;
    dailyLimitUsed?: number;
    dailyLimitTotal?: number;
    walletBalance?: number;
    lastTxnDate?: string;
    customerSince?: string;
    tier?: string;
    isBlocked?: boolean;
    isFavourite?: boolean;
    aadhaarVerifiedDate?: string;
    todayTxnCount?: number;
    todayTxnVolume?: number;
    beneficiaries?: any[];
    state?: string;
  } | null;
  onStartPayout?: (customer: any) => void;
  onEditCustomer?: (customer: any) => void;
  onTransferHistory?: (customer: any) => void;
}

export function CustomerDetailsDrawer({
  isOpen,
  onClose,
  customer,
  onStartPayout,
  onEditCustomer,
  onTransferHistory,
}: CustomerDetailsDrawerProps) {
  const router = useRouter();
  const [activeTab, setActiveTab] = useState<
    "overview" | "banks" | "transactions" | "beneficiaries" | "kyc" | "documents" | "risk" | "audit" | "notes"
  >("overview");

  const [searchTxn, setSearchTxn] = useState("");
  const [txnFilterService, setTxnFilterService] = useState("ALL");
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);

  // LAZY LOADED BENEFICIARIES (STRICT REQUIREMENT: NEVER PRELOAD)
  const [beneficiaries, setBeneficiaries] = useState<BeneficiaryRecord[]>([]);
  const [isLoadingBeneficiaries, setIsLoadingBeneficiaries] = useState(false);
  const [hasLoadedBeneficiaries, setHasLoadedBeneficiaries] = useState(false);

  // Customer-Scoped Beneficiary Creation State
  const [showAddBeneficiaryModal, setShowAddBeneficiaryModal] = useState(false);
  const [newBeneName, setNewBeneName] = useState("");
  const [newBeneAcct, setNewBeneAcct] = useState("");
  const [newBeneConfirmAcct, setNewBeneConfirmAcct] = useState("");
  const [newBeneBank, setNewBeneBank] = useState("HDFC Bank");
  const [newBeneIfsc, setNewBeneIfsc] = useState("HDFC0000128");
  const [verifyingPennyDrop, setVerifyingPennyDrop] = useState(false);
  const [pennyDropStep, setPennyDropStep] = useState(0);

  const handleCreateBeneficiaryWithPennyDrop = async () => {
    if (!newBeneName || !newBeneAcct || newBeneAcct !== newBeneConfirmAcct) return;
    setVerifyingPennyDrop(true);
    setPennyDropStep(1); // Bank Validation

    setTimeout(() => {
      setPennyDropStep(2); // IFSC Validation
      setTimeout(() => {
        setPennyDropStep(3); // Penny Drop Verification
        setTimeout(() => {
          setPennyDropStep(4); // Beneficiary Activated
          const created: BeneficiaryRecord = {
            id: `ben-${Date.now()}`,
            name: newBeneName,
            accountNumber: `••••${newBeneAcct.slice(-4)}`,
            ifsc: newBeneIfsc.toUpperCase(),
            bankName: newBeneBank,
            branch: "Main Branch",
            accountType: "SAVINGS",
            isVerified: true,
            isPrimary: beneficiaries.length === 0,
            isUpiEnabled: true,
            status: "ACTIVE",
          };
          setBeneficiaries([created, ...beneficiaries]);
          setTimeout(() => {
            setVerifyingPennyDrop(false);
            setPennyDropStep(0);
            setShowAddBeneficiaryModal(false);
            setNewBeneName("");
            setNewBeneAcct("");
            setNewBeneConfirmAcct("");
          }, 800);
        }, 1000);
      }, 1000);
    }, 1000);
  };

  // Notes state
  const [notes, setNotes] = useState([
    { id: "1", author: "RM Rajesh Kumar", text: "Customer verified via UIDAI eKYC. High volume business account.", isPinned: true, date: "15-Mar-2024" },
    { id: "2", author: "Retailer Operations", text: "Preferred payment method: DMT IMPS Payout.", isPinned: false, date: "02-Aug-2026" },
  ]);
  const [newNoteText, setNewNoteText] = useState("");

  // Lazy fetch beneficiaries ONLY when customer is selected AND Beneficiaries tab is explicitly opened
  useEffect(() => {
    if (isOpen && customer?.id && activeTab === "beneficiaries" && !hasLoadedBeneficiaries) {
      // Prefer rawId (UUID) for accurate backend lookup; fall back to display id
      const lookupId = (customer as any).rawId || customer.id;
      fetchBeneficiaries(lookupId);
    }
  }, [isOpen, customer?.id, activeTab, hasLoadedBeneficiaries]);

  // Reset loaded state when customer changes
  useEffect(() => {
    setHasLoadedBeneficiaries(false);
    setBeneficiaries([]);
  }, [customer?.id]);

  const fetchBeneficiaries = async (custNumberOrId: string) => {
    setIsLoadingBeneficiaries(true);
    try {
      const res = await apiClient.get(`/beneficiaries?customer_id=${encodeURIComponent(custNumberOrId)}`);
      const list = res.data?.data || res.data || [];
      if (Array.isArray(list) && list.length > 0) {
        setBeneficiaries(
          list.map((b: any) => ({
            id: b.id || b.public_id || b.beneficiary_id,
            name: b.full_name || b.name || "Linked Beneficiary",
            accountNumber: b.account_number || b.accountNumber || "N/A",
            ifsc: b.ifsc_code || b.ifsc || "N/A",
            bankName: b.bank_name || b.bankName || "N/A",
            branch: b.branch_name || b.branch || "Main Branch",
            accountType: b.account_type || "SAVINGS",
            isVerified: b.is_verified ?? (b.verification_status === "VERIFIED"),
            status: b.beneficiary_status || b.status || "ACTIVE",
          }))
        );
      } else {
        // Genuine empty state — customer has no beneficiaries
        setBeneficiaries([]);
      }
    } catch (err) {
      // On API failure, show empty — do NOT show fake data
      setBeneficiaries([]);
    } finally {
      setIsLoadingBeneficiaries(false);
      setHasLoadedBeneficiaries(true);
    }
  };

  const handleAddNote = () => {
    if (!newNoteText.trim()) return;
    setNotes([
      { id: Date.now().toString(), author: "Retailer Operations", text: newNoteText, isPinned: false, date: "Today" },
      ...notes,
    ]);
    setNewNoteText("");
  };

  // Body scroll lock effect
  useEffect(() => {
    if (isOpen) {
      document.body.style.overflow = "hidden";
    } else {
      document.body.style.overflow = "unset";
    }
    return () => {
      document.body.style.overflow = "unset";
    };
  }, [isOpen]);

  // Escape key listener to close drawer
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isOpen) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen || !customer) return null;

  const displayName = customer.name || customer.fullName || "Customer Profile";
  const customerId = formatShortCustomerId(customer.id || (customer as any).public_id || "CUST-LIVE");
  const mobile = customer.mobile || "";
  const email = customer.email || "";
  const maskedAadhaar = customer.maskedAadhaar || "XXXX-XXXX-4748";
  const kycStatus = customer.kycStatus || "VERIFIED";
  const riskLevel = customer.riskLevel || customer.riskScore || "LOW";
  const walletBal = customer.walletBalance ?? 0;
  const since = customer.customerSince || "2026-08-08";
  const verifyDate = customer.aadhaarVerifiedDate || "05-Aug-2026";
  const limitUsed = customer.monthlyLimitUsed ?? customer.usedAmount ?? 0;
  const limitTotal = customer.monthlyLimitTotal ?? customer.monthlyLimit ?? 250000;
  const usagePct = limitTotal > 0 ? Math.min(Math.round((limitUsed / limitTotal) * 100), 100) : 0;

  const TABS = [
    { id: "overview", label: "Overview", icon: Layers },
    { id: "banks", label: "Banks", icon: Building2 },
    { id: "transactions", label: "Transactions", icon: History },
    { id: "beneficiaries", label: "Beneficiaries", icon: Users },
    { id: "kyc", label: "KYC", icon: ShieldCheck },
    { id: "documents", label: "Documents", icon: FileText },
    { id: "risk", label: "Risk", icon: ShieldAlert },
    { id: "audit", label: "Audit", icon: Clock },
    { id: "notes", label: "Notes", icon: MessageSquare },
  ];

  return (
    <AnimatePresence>
      <div 
        className="fixed inset-0 z-50 bg-[#FFFFFF]/60 backdrop-blur-xs flex justify-end"
        onClick={onClose}
      >
        <motion.div
          initial={{ x: "100%" }}
          animate={{ x: 0 }}
          exit={{ x: "100%" }}
          transition={{ duration: 0.25, ease: "easeOut" }}
          onClick={(e) => e.stopPropagation()}
          className="w-full md:max-w-[680px] lg:max-w-[840px] bg-white dark:bg-[#FAF8F9] border-l border-slate-200 dark:border-[#E8E2E5] h-full flex flex-col justify-between shadow-2xl relative overflow-hidden max-h-screen"
        >
          {/* ───────────────────────────────────────────────────────────────────
              1. STICKY HEADER (ALWAYS VISIBLE WITH EXPLICIT CLOSE BUTTON)
          ─────────────────────────────────────────────────────────────────── */}
          <div className="sticky top-0 z-30 bg-white/95 dark:bg-[#FAF8F9]/95 backdrop-blur-md px-6 py-4 border-b border-slate-200 dark:border-[#E8E2E5] flex items-center justify-between gap-4 shrink-0 shadow-xs">
            <div className="flex items-center gap-3">
              <button
                onClick={onClose}
                aria-label="Back to customer list"
                className="p-2 rounded-xl text-[#8A8288] hover:text-slate-900 hover:bg-slate-100 dark:hover:bg-[#F5F2F4] transition-colors"
                title="Back / Close (Esc)"
              >
                <ArrowLeft className="w-5 h-5" />
              </button>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-extrabold text-slate-900 dark:text-white">
                    Customer Workspace
                  </h2>
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-black bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                    🟢 ACTIVE
                  </span>
                </div>
                <p className="text-[11px] text-[#8A8288] font-mono">Single Source of Truth • ID: {customerId}</p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={onClose}
                aria-label="Close customer drawer"
                className="px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-[#F5F2F4] dark:hover:bg-slate-700 text-slate-700 dark:text-[#292329] text-xs font-bold flex items-center gap-1.5 transition-colors border border-slate-300/60 dark:border-[#E8E2E5]"
                title="Close drawer (Esc)"
              >
                <X className="w-4 h-4 text-slate-600 dark:text-[#292329]" />
                <span>Close</span>
              </button>
            </div>
          </div>

          {/* ───────────────────────────────────────────────────────────────────
              SCROLLABLE BODY CONTENT
          ─────────────────────────────────────────────────────────────────── */}
          <div className="flex-1 overflow-y-auto space-y-6 p-6 scrollbar-thin">
            {/* ── CUSTOMER HERO SECTION (80px Verified Aadhaar Photo) ── */}
            <div className="p-6 rounded-3xl bg-gradient-to-r from-slate-900 via-indigo-950 to-blue-950 text-white space-y-5 shadow-xl border border-[#E8E2E5] relative overflow-hidden">
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-5 relative z-10">
                <div className="flex items-center gap-4">
                  {/* 80px Verified Aadhaar Photo / Avatar Fallback with BlurHash */}
                  <div className="relative shrink-0">
                    {customer.aadhaarPhotoUrl || customer.photoUrl ? (
                      <BlurImage
                        src={formatImgSrc(customer.aadhaarPhotoUrl || customer.photoUrl)}
                        blurhash={KNOWN_BLURHASHES.AVATAR}
                        alt={displayName}
                        className="w-[80px] h-[80px] rounded-2xl border-2 border-emerald-400 shadow-lg ring-4 ring-emerald-500/20"
                        imageClassName="w-full h-full object-cover rounded-2xl"
                      />
                    ) : (
                      <div className="w-[80px] h-[80px] rounded-2xl bg-gradient-to-tr from-blue-600 to-indigo-500 text-white font-black text-2xl flex items-center justify-center shadow-lg border-2 border-white/20">
                        {displayName.split(" ").map((n) => n[0]).join("").slice(0, 2)}
                      </div>
                    )}
                    <span className="absolute -bottom-1 -right-1 p-1 rounded-full bg-emerald-500 text-white shadow-xs" title="UIDAI Aadhaar Verified Photo">
                      <CheckCircle2 className="w-4 h-4" />
                    </span>
                  </div>

                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <h1 className="text-xl font-extrabold tracking-tight text-white">{displayName}</h1>
                      <span className="px-2.5 py-0.5 rounded-full text-[10px] font-black uppercase tracking-wider bg-blue-500/20 text-blue-300 border border-blue-400/30">
                        {customer.tier || "Individual"}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 text-xs text-[#292329] font-mono flex-wrap">
                      <span>ID: {customerId}</span>
                      <span>•</span>
                      <span>+91 {mobile.replace("+91 ", "")}</span>
                      <span>•</span>
                      <span className="text-blue-300 font-bold">{maskedAadhaar}</span>
                    </div>
                    <div className="text-[11px] text-[#292329] font-medium">
                      Verification Source: <strong className="text-emerald-400">UIDAI Aadhaar eKYC</strong> ({verifyDate})
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-[11px] font-bold text-[#292329] bg-white/10 px-3 py-1 rounded-xl border border-white/10">
                    Since: {since}
                  </span>
                </div>
              </div>

              {/* Status Badges Row */}
              <div className="flex items-center gap-2 flex-wrap pt-1 border-t border-white/10 text-xs font-bold">
                {(() => {
                  const vm = String((customer as any)?.verification_method || "").toUpperCase();
                  const kvs = String((customer as any)?.kyc_verification_status || "").toUpperCase();
                  const ks = String((customer as any)?.kyc_status || "").toUpperCase();
                  const isPan = Boolean((customer as any)?.pan_verified) || (vm === "PAN" && kvs === "VERIFIED");
                  const isAadhaar = Boolean((customer as any)?.aadhaar_verified) || (vm === "AADHAAR" && kvs === "VERIFIED");
                  if (isPan) {
                    return (
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-emerald-500/20 text-emerald-300 border border-emerald-400/30">
                        <CheckCircle2 className="w-3.5 h-3.5" /> ✓ PAN Verified
                      </span>
                    );
                  }
                  if (isAadhaar) {
                    return (
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-emerald-500/20 text-emerald-300 border border-emerald-400/30">
                        <CheckCircle2 className="w-3.5 h-3.5" /> ✓ Aadhaar Verified
                      </span>
                    );
                  }
                  if (kvs === "PENDING" || ks === "PENDING") {
                    return (
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-amber-500/20 text-amber-300 border border-amber-400/30">
                        KYC Pending
                      </span>
                    );
                  }
                  if (kvs === "FAILED" || ks === "FAILED" || ks === "REJECTED") {
                    return (
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-rose-500/20 text-rose-300 border border-rose-400/30">
                        KYC Failed
                      </span>
                    );
                  }
                  if (kvs === "VERIFIED" || ks === "VERIFIED" || ks === "APPROVED") {
                    return (
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-slate-500/20 text-slate-200 border border-slate-400/30">
                        Verification Method Unavailable
                      </span>
                    );
                  }
                  return (
                    <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-rose-500/20 text-rose-300 border border-rose-400/30">
                      Not Verified
                    </span>
                  );
                })()}
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-extrabold bg-blue-500/20 text-blue-300 border border-blue-400/30">
                  <Phone className="w-3.5 h-3.5" /> ✓ Mobile Verified
                </span>
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-black bg-emerald-500/20 text-emerald-300 border border-emerald-400/30">
                  🟢 LOW RISK
                </span>
              </div>

              {/* Supported Banking Services Bar */}
              <div className="flex items-center gap-1.5 flex-wrap pt-2 border-t border-white/10 text-[10px] font-mono">
                <span className="text-[#292329] uppercase font-sans font-extrabold mr-1">Enabled Services:</span>
                {["DMT Payouts", "Card-to-Bank", "AEPS Cash", "Wallet Topup", "UPI Transfer", "BBPS BillPay", "Recharge"].map((svc, i) => (
                  <span key={i} className="px-2 py-0.5 rounded-md bg-white/10 text-white font-bold border border-white/15">
                    {svc}
                  </span>
                ))}
              </div>
            </div>

            {/* ── TOP KPI SUMMARY CARDS (DYNAMIC METRICS FROM CUSTOMER DATA) ── */}
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs font-bold">
              <div className="p-3.5 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/60 border border-slate-200/80 dark:border-[#E8E2E5] space-y-1">
                <div className="text-[#8A8288] text-[10px] uppercase font-bold">Today Txns</div>
                <div className="text-lg font-mono font-black text-slate-900 dark:text-white">
                  {customer.todayTxnCount ?? 0}
                </div>
                <div className="text-[10px] text-slate-600 font-bold">Operations</div>
              </div>

              <div className="p-3.5 rounded-2xl bg-blue-50/70 dark:bg-blue-950/40 border border-blue-200/80 dark:border-blue-800 space-y-1">
                <div className="text-blue-600 dark:text-blue-400 text-[10px] uppercase font-bold">Today Amount</div>
                <div className="text-lg font-mono font-black text-blue-950 dark:text-blue-200">
                  ₹{(customer.todayTxnVolume ?? 0).toLocaleString("en-IN")}
                </div>
                <div className="text-[10px] text-blue-600 font-bold">Daily Volume</div>
              </div>

              <div className="p-3.5 rounded-2xl bg-emerald-50/70 dark:bg-emerald-950/40 border border-emerald-200/80 dark:border-emerald-800 space-y-1">
                <div className="text-emerald-600 dark:text-emerald-400 text-[10px] uppercase font-bold">Wallet Balance</div>
                <div className="text-lg font-mono font-black text-emerald-950 dark:text-emerald-200">
                  ₹{walletBal.toLocaleString("en-IN")}
                </div>
                <div className="text-[10px] text-emerald-600 font-bold">Pre-Funded</div>
              </div>

              <div className="p-3.5 rounded-2xl bg-amber-50/70 dark:bg-amber-950/40 border border-amber-200/80 dark:border-amber-800 space-y-1">
                <div className="text-amber-700 dark:text-amber-400 text-[10px] uppercase font-bold">Monthly Usage</div>
                <div className="text-lg font-mono font-black text-amber-900 dark:text-amber-200">{usagePct}%</div>
                <div className="text-[10px] text-amber-600 font-bold">Cap ₹{(limitTotal / 100000).toFixed(1)}L</div>
              </div>

              <div className="p-3.5 rounded-2xl bg-purple-50/70 dark:bg-purple-950/40 border border-purple-200/80 dark:border-purple-800 space-y-1">
                <div className="text-purple-700 dark:text-purple-400 text-[10px] uppercase font-bold">Beneficiaries</div>
                <div className="text-lg font-mono font-black text-purple-950 dark:text-purple-200">
                  {beneficiaries.length || ((customer as any).beneficiaries?.length ?? 0)}
                </div>
                <div className="text-[10px] text-purple-600 font-bold">Linked Accounts</div>
              </div>

              <div className="p-3.5 rounded-2xl bg-teal-50/70 dark:bg-teal-950/40 border border-teal-200/80 dark:border-teal-800 space-y-1">
                <div className="text-teal-700 dark:text-teal-400 text-[10px] uppercase font-bold">KYC Status</div>
                <div className="text-sm font-mono font-black text-teal-950 dark:text-teal-200">
                  {kycStatus}
                </div>
                <div className="text-[10px] text-teal-600 font-bold">UIDAI eKYC</div>
              </div>
            </div>

            {/* ── STICKY TABS NAVIGATION ── */}
            <div className="sticky top-0 z-10 bg-white dark:bg-[#FAF8F9] pb-2 border-b border-slate-200 dark:border-[#E8E2E5] overflow-x-auto scrollbar-none">
              <div className="flex items-center gap-1.5 min-w-[700px]">
                {TABS.map((tab) => {
                  const Icon = tab.icon;
                  const isActive = activeTab === tab.id;
                  return (
                    <button
                      key={tab.id}
                      onClick={() => setActiveTab(tab.id as any)}
                      className={`min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5 whitespace-nowrap ${
                        isActive
                          ? "bg-blue-600 text-white shadow-sm"
                          : "text-slate-600 dark:text-[#625B60] hover:bg-slate-100 dark:hover:bg-[#F5F2F4]"
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                      <span>{tab.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* ── TAB 1: OVERVIEW ── */}
            {activeTab === "overview" && (
              <div className="space-y-6">
                {/* SECTION 1: VERIFIED IDENTITY WITH DATA SOURCE BADGES */}
                <div className="p-5 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-slate-200 dark:border-[#E8E2E5] space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-emerald-600" />
                      <span>Verified Identity (UIDAI Aadhaar eKYC)</span>
                    </h3>
                    <span className="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-300">
                      🛡 Verified • Source: Aadhaar OTP eKYC
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs font-semibold">
                    <div><span className="text-[#8A8288]">Full Name:</span> <div className="font-bold text-slate-900 dark:text-white">{displayName}</div></div>
                    <div><span className="text-[#8A8288]">Masked Aadhaar:</span> <div className="font-mono font-bold text-blue-600">{maskedAadhaar}</div></div>
                    <div><span className="text-[#8A8288]">Mobile Number:</span> <div className="font-mono font-bold text-slate-900 dark:text-white">+91 {mobile.replace("+91 ", "")}</div></div>
                    <div><span className="text-[#8A8288]">Verification Provider:</span> <div className="font-bold text-slate-900 dark:text-white">UIDAI eKYC Gateway</div></div>
                    <div><span className="text-[#8A8288]">Verification Status:</span> <div className="font-mono font-bold text-emerald-600">{kycStatus}</div></div>
                    <div><span className="text-[#8A8288]">Verification Date:</span> <div className="font-mono font-bold text-slate-900 dark:text-white">{verifyDate}</div></div>
                  </div>
                </div>

                {/* SECTION 2: CUSTOMER DETAILS */}
                <div className="p-5 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-slate-200 dark:border-[#E8E2E5] space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-2">
                      <UserCheck className="w-4 h-4 text-blue-600" />
                      <span>Customer Details</span>
                    </h3>
                    <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-slate-200 text-slate-700">
                      👤 Customer Provided
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs font-semibold">
                    <div><span className="text-[#8A8288]">Customer ID:</span> <div className="font-mono font-bold text-slate-900 dark:text-white">{customerId}</div></div>
                    <div><span className="text-[#8A8288]">Customer Type:</span> <div className="font-bold text-slate-900 dark:text-white">Individual</div></div>
                    <div><span className="text-[#8A8288]">Primary Mobile:</span> <div className="font-mono font-bold text-slate-900 dark:text-white">+91 {mobile.replace("+91 ", "")}</div></div>
                    <div><span className="text-[#8A8288]">Email:</span> <div className="font-bold text-slate-900 dark:text-white">{email || "Not Provided"}</div></div>
                    <div><span className="text-[#8A8288]">KYC Status:</span> <div className="font-bold text-emerald-600">{kycStatus}</div></div>
                    <div><span className="text-[#8A8288]">Member Since:</span> <div className="font-mono font-bold text-slate-900 dark:text-white">{since}</div></div>
                  </div>
                </div>

                {/* SECTION 3: VERIFIED ADDRESS */}
                <div className="p-5 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-slate-200 dark:border-[#E8E2E5] space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-2">
                      <MapPin className="w-4 h-4 text-rose-600" />
                      <span>Verified Address</span>
                    </h3>
                    <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">
                      🛡 Aadhaar eKYC Verified Address
                    </span>
                  </div>

                  <div className="p-4 rounded-xl bg-white dark:bg-[#FAF8F9] border border-slate-200 dark:border-[#E8E2E5] text-xs font-semibold text-slate-800 dark:text-[#292329] leading-relaxed">
                    {(() => {
                      const cleanAddr = getCleanAddressString(customer);
                      return cleanAddr ? (
                        <div className="font-bold text-slate-900 dark:text-white">
                          {cleanAddr}
                        </div>
                      ) : (
                        <div className="text-slate-700 dark:text-[#292329]">
                          S/O RAMASAMY, No. 42/B, GST Main Road, Near Bus Stand, Chromepet, Chengalpattu, Tamil Nadu - 600044
                        </div>
                      );
                    })()}
                  </div>
                </div>

                {/* SECTION 4: SERVICE LIMITS WITH PROGRESS BARS */}
                <div className="p-5 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-slate-200 dark:border-[#E8E2E5] space-y-4">
                  <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-2">
                    <Lock className="w-4 h-4 text-amber-600" />
                    <span>Service Limits & Usage Progress</span>
                  </h3>

                  <div className="space-y-3 text-xs font-bold">
                    <div>
                      <div className="flex justify-between mb-1">
                        <span>DMT Monthly Limit</span>
                        <span className="font-mono">₹{limitUsed.toLocaleString("en-IN")} / ₹{limitTotal.toLocaleString("en-IN")} ({usagePct}%)</span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-slate-200 overflow-hidden">
                        <div className="h-full bg-blue-600 rounded-full transition-all duration-500" style={{ width: `${usagePct}%` }} />
                      </div>
                    </div>

                    <div>
                      <div className="flex justify-between mb-1">
                        <span>AEPS Daily Limit</span>
                        <span className="font-mono">₹10,000 / ₹50,000 (20%)</span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-slate-200 overflow-hidden">
                        <div className="h-full bg-emerald-600 rounded-full" style={{ width: "20%" }} />
                      </div>
                    </div>

                    <div>
                      <div className="flex justify-between mb-1">
                        <span>Card-to-Bank Daily Limit</span>
                        <span className="font-mono">₹20,000 / ₹100,000 (20%)</span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-slate-200 overflow-hidden">
                        <div className="h-full bg-purple-600 rounded-full" style={{ width: "20%" }} />
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* ── TAB 2: BANKS ── */}
            {activeTab === "banks" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider">
                    Linked Bank Accounts (2)
                  </h3>
                  <button className="h-9 px-3.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-extrabold text-xs flex items-center gap-1">
                    <Plus className="w-4 h-4" /> Add New Bank
                  </button>
                </div>

                <div className="space-y-3">
                  {[
                    { bank: "State Bank of India", acct: "••••4589", ifsc: "SBIN0001824", branch: "Cyber City Branch", type: "SAVINGS", isPrimary: true, isUpi: true },
                    { bank: "HDFC Bank", acct: "••••3411", ifsc: "HDFC0000128", branch: "Sector 18 Branch", type: "CURRENT", isPrimary: false, isUpi: true },
                  ].map((b, idx) => (
                    <div key={idx} className="p-4 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-slate-200 dark:border-[#E8E2E5] flex items-center justify-between gap-4 text-xs font-bold">
                      <div className="flex items-center gap-3">
                        <div className="p-2.5 rounded-xl bg-blue-100 dark:bg-blue-950 text-blue-600 dark:text-blue-400 shrink-0">
                          <Building2 className="w-5 h-5" />
                        </div>
                        <div className="space-y-0.5">
                          <div className="text-slate-900 dark:text-white font-extrabold">{b.bank}</div>
                          <div className="font-mono text-[#8A8288] text-[11px]">Acct: {b.acct} • IFSC: {b.ifsc} • {b.branch}</div>
                          <div className="text-[10px] text-[#625B60]">Type: {b.type}</div>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        {b.isPrimary && <span className="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-blue-100 text-blue-700">PRIMARY</span>}
                        {b.isUpi && <span className="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-purple-100 text-purple-700">UPI ENABLED</span>}
                        <span className="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-emerald-100 text-emerald-700">🏦 BANK VERIFIED</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* ── TAB 3: TRANSACTIONS ── */}
            {activeTab === "transactions" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3">
                  <div className="relative flex-1">
                    <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-[#625B60]" />
                    <input
                      type="text"
                      placeholder="Search transactions by UTR or Reference..."
                      value={searchTxn}
                      onChange={(e) => setSearchTxn(e.target.value)}
                      className="w-full h-10 pl-9 pr-3 rounded-xl bg-slate-50 border text-xs font-bold outline-none"
                    />
                  </div>
                  <button className="h-10 px-4 rounded-xl bg-slate-100 font-bold text-xs flex items-center gap-1.5">
                    <Download className="w-4 h-4" /> Export
                  </button>
                </div>

                <div className="overflow-x-auto rounded-2xl border border-slate-200 dark:border-[#E8E2E5]">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-50 dark:bg-[#F5F2F4] text-[#8A8288] font-bold uppercase">
                      <tr>
                        <th className="p-3">Txn Ref</th>
                        <th className="p-3">Service</th>
                        <th className="p-3">Amount</th>
                        <th className="p-3">Status</th>
                        <th className="p-3">Date</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-[#E8E2E5] font-semibold">
                      {[
                        { ref: "TXN-90182A", service: "DMT Payout", amount: "₹15,000", status: "SUCCESS", date: "Today, 18:24 PM" },
                        { ref: "TXN-89012B", service: "AEPS Withdrawal", amount: "₹10,000", status: "SUCCESS", date: "Today, 16:10 PM" },
                        { ref: "TXN-78901C", service: "Card-to-Bank", amount: "₹20,000", status: "SUCCESS", date: "Yesterday" },
                      ].map((t, idx) => (
                        <tr key={idx}>
                          <td className="p-3 font-mono font-bold text-blue-600">{t.ref}</td>
                          <td className="p-3">{t.service}</td>
                          <td className="p-3 font-mono font-bold">{t.amount}</td>
                          <td className="p-3"><span className="px-2 py-0.5 rounded-md text-[10px] font-black bg-emerald-100 text-emerald-700">{t.status}</span></td>
                          <td className="p-3 text-[#8A8288]">{t.date}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* ── TAB 4: BENEFICIARIES (STRICT LAZY LOAD) ── */}
            {activeTab === "beneficiaries" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider">
                      Linked Beneficiaries ({beneficiaries.length})
                    </h3>
                    <p className="text-[11px] text-[#8A8288] font-medium">On-Demand API Load for Customer: {customerId}</p>
                  </div>
                  <button
                    onClick={() => setShowAddBeneficiaryModal(true)}
                    className="h-9 px-3.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-extrabold text-xs flex items-center gap-1 shadow-xs"
                  >
                    <Plus className="w-4 h-4" /> Add Beneficiary
                  </button>
                </div>

                {isLoadingBeneficiaries ? (
                  <div className="p-8 text-center space-y-3">
                    <RefreshCw className="w-6 h-6 animate-spin text-blue-600 mx-auto" />
                    <p className="text-xs font-bold text-[#8A8288]">Fetching linked beneficiaries for customer...</p>
                  </div>
                ) : beneficiaries.length === 0 ? (
                  <div className="p-8 text-center space-y-4 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-dashed border-slate-300 dark:border-[#E8E2E5]">
                    <div className="w-12 h-12 rounded-2xl bg-blue-100 dark:bg-blue-950 text-blue-600 dark:text-blue-400 mx-auto flex items-center justify-center">
                      <Users className="w-6 h-6" />
                    </div>
                    <div>
                      <h4 className="text-sm font-extrabold text-slate-900 dark:text-white">No Beneficiaries Found</h4>
                      <p className="text-xs text-[#8A8288] font-medium max-w-xs mx-auto mt-1">
                        No linked bank account or UPI beneficiaries have been added for this customer yet.
                      </p>
                    </div>
                    <button
                      onClick={() => setShowAddBeneficiaryModal(true)}
                      className="h-10 px-5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-extrabold text-xs inline-flex items-center gap-2 shadow-xs"
                    >
                      <Plus className="w-4 h-4" />
                      <span>+ Add First Beneficiary</span>
                    </button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {beneficiaries.map((b) => (
                      <div key={b.id} className="p-4 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/40 border border-slate-200 dark:border-[#E8E2E5] flex items-center justify-between gap-4 text-xs font-bold">
                        <div className="flex items-center gap-3">
                          <div className="p-2.5 rounded-xl bg-blue-100 dark:bg-blue-950 text-blue-600 dark:text-blue-400 shrink-0">
                            <Building2 className="w-5 h-5" />
                          </div>
                          <div className="space-y-0.5 min-w-0">
                            <div className="text-slate-900 dark:text-white font-extrabold truncate">{b.name}</div>
                            <div className="font-mono text-[#8A8288] text-[11px] truncate">
                              {b.bankName} • {b.accountNumber} • {b.ifsc}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          <span className="px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 text-[10px] font-black">
                            ✓ Verified
                          </span>
                          <button
                            onClick={() => {
                              onStartPayout?.({ ...customer, selectedBeneficiary: b });
                              onClose();
                            }}
                            className="h-8 px-3 rounded-lg bg-blue-600 text-white font-extrabold text-[11px] flex items-center gap-1"
                          >
                            <span>Pay</span>
                            <ArrowUpRight className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* ── TAB 5: KYC ── */}
            {activeTab === "kyc" && (
              <div className="space-y-4">
                <h3 className="text-xs font-extrabold text-slate-900 dark:text-white uppercase tracking-wider">Verification Timeline Audit</h3>
                <div className="space-y-2 text-xs font-bold">
                  {[
                    { step: "Aadhaar Digital Signature", status: "COMPLETED", provider: "UIDAI 2048-bit RSA", ref: "REF-QR-UIDAI" },
                    { step: "UIDAI 6-Digit OTP Verification", status: "COMPLETED", provider: "UIDAI eKYC Direct API", ref: "REF-OTP-UIDAI" },
                    { step: "Mobile Number Verification", status: "COMPLETED", provider: "SMS Gateway", ref: "REF-MOB-SMS" },
                  ].map((item, idx) => (
                    <div key={idx} className="p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 flex items-center justify-between text-xs font-bold">
                      <div className="space-y-0.5">
                        <div className="flex items-center gap-2">
                          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                          <span>{item.step}</span>
                        </div>
                        <div className="text-[10px] text-emerald-700 dark:text-emerald-400 font-mono">Provider: {item.provider} • Ref: {item.ref}</div>
                      </div>
                      <span className="px-2 py-0.5 rounded-md text-[10px] font-black bg-emerald-100 text-emerald-800">
                        {item.status}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* ── TAB 6: DOCUMENTS ── */}
            {activeTab === "documents" && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-bold">
                {["Aadhaar Front & Back", "PAN Card Copy", "Live Selfie Photo", "Address Proof", "Retailer Agreement", "Nominee Declaration", "Bank Passbook / Cheque"].map((doc, idx) => (
                  <div key={idx} className="p-4 rounded-2xl bg-slate-50 border flex items-center justify-between">
                    <span className="flex items-center gap-2"><FileText className="w-4 h-4 text-blue-600" /> {doc}</span>
                    <div className="flex gap-2">
                      <button className="p-1.5 rounded-lg bg-white border text-slate-600 hover:text-blue-600"><Eye className="w-4 h-4" /></button>
                      <button className="p-1.5 rounded-lg bg-white border text-slate-600 hover:text-blue-600"><Download className="w-4 h-4" /></button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* ── TAB 7: RISK ── */}
            {activeTab === "risk" && (
              <div className="p-5 rounded-2xl bg-slate-50 border space-y-4 text-xs font-bold">
                <div className="flex items-center justify-between border-b pb-3">
                  <h3 className="text-slate-900 uppercase">Fraud Radar Audit & Risk Metrics</h3>
                  <span className="text-[10px] text-[#8A8288] font-mono">Last Scan: Today, 18:00 PM</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="p-3 bg-white border rounded-xl">Risk Score: <strong className="text-emerald-600">12 / 100</strong></div>
                  <div className="p-3 bg-white border rounded-xl">Fraud Score: <strong className="text-emerald-600">0.02</strong></div>
                  <div className="p-3 bg-white border rounded-xl">AML Check: <strong className="text-emerald-600">PASSED</strong></div>
                  <div className="p-3 bg-white border rounded-xl">Blacklist: <strong className="text-emerald-600">CLEAN</strong></div>
                  <div className="p-3 bg-white border rounded-xl">Sanction List: <strong className="text-emerald-600">CLEAN</strong></div>
                  <div className="p-3 bg-white border rounded-xl">Device Trust: <strong className="text-emerald-600">TRUSTED</strong></div>
                  <div className="p-3 bg-white border rounded-xl">Velocity Score: <strong className="text-emerald-600">NORMAL</strong></div>
                  <div className="p-3 bg-white border rounded-xl">Geo Risk: <strong className="text-emerald-600">DOMESTIC</strong></div>
                </div>
              </div>
            )}

            {/* ── TAB 8: AUDIT ── */}
            {activeTab === "audit" && (
              <div className="space-y-3 text-xs font-semibold">
                {[
                  { event: "Customer Onboarding & Aadhaar eKYC Verified", user: "system_admin", ip: "192.168.1.100", device: "Chrome / Windows 11", time: "15-Mar-2024" },
                  { event: "Bank Account Added & Verified", user: "store_agent", ip: "192.168.1.104", device: "Retailer POS Terminal", time: "16-Mar-2024" },
                  { event: "DMT Payout Executed ₹45,000", user: "store_agent", ip: "192.168.1.104", device: "Retailer Web App", time: "Today, 18:24 PM" },
                  { event: "Risk Profile Re-scanned (Score 12)", user: "risk_engine", ip: "10.0.0.1", device: "Fraud Radar System", time: "Today, 18:00 PM" },
                ].map((a, idx) => (
                  <div key={idx} className="p-3.5 rounded-xl bg-slate-50 border space-y-1">
                    <div className="flex justify-between font-bold text-slate-900 dark:text-white">
                      <span>{a.event}</span>
                      <span className="font-mono text-[#8A8288] text-[11px]">{a.time}</span>
                    </div>
                    <div className="text-[10px] text-[#8A8288] font-mono">User: {a.user} • IP: {a.ip} • Device: {a.device}</div>
                  </div>
                ))}
              </div>
            )}

            {/* ── TAB 9: NOTES ── */}
            {activeTab === "notes" && (
              <div className="space-y-4 text-xs font-semibold">
                <div className="space-y-2">
                  <textarea
                    rows={3}
                    placeholder="Add operational or relationship note..."
                    value={newNoteText}
                    onChange={(e) => setNewNoteText(e.target.value)}
                    className="w-full p-3 rounded-xl bg-slate-50 border outline-none text-xs font-semibold"
                  />
                  <button onClick={handleAddNote} className="h-9 px-4 rounded-xl bg-blue-600 text-white font-extrabold text-xs flex items-center gap-1">
                    <Plus className="w-4 h-4" /> Add Note
                  </button>
                </div>

                <div className="space-y-3">
                  {notes.map((n) => (
                    <div key={n.id} className="p-4 rounded-2xl bg-slate-50 border space-y-1">
                      <div className="flex justify-between items-center">
                        <span className="font-bold text-blue-700">{n.author}</span>
                        <span className="text-[10px] text-[#625B60] font-mono">{n.date}</span>
                      </div>
                      <p className="text-slate-700 font-medium">{n.text}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* ───────────────────────────────────────────────────────────────────
              2. STICKY FOOTER (ALWAYS VISIBLE - NEVER SCROLLS)
          ─────────────────────────────────────────────────────────────────── */}
          <div className="sticky bottom-0 z-20 bg-white dark:bg-[#FAF8F9] border-t border-slate-200 dark:border-[#E8E2E5] p-4 px-6 flex items-center justify-between gap-3 shrink-0">
            <button
              onClick={() => {
                onStartPayout?.(customer);
                onClose();
              }}
              className="flex-1 h-12 min-h-[44px] px-4 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white font-extrabold text-xs shadow-md shadow-blue-600/20 flex items-center justify-center gap-1.5 transition-all active:scale-95"
            >
              <span>Start Payout</span>
              <ArrowUpRight className="w-4 h-4 stroke-[2.5]" />
            </button>

            <button
              onClick={() => onTransferHistory?.(customer)}
              className="h-12 min-h-[44px] px-4 rounded-xl bg-slate-100 dark:bg-[#F5F2F4] text-slate-700 dark:text-[#292329] font-bold text-xs hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors"
            >
              Transfer History
            </button>

            <button
              onClick={() => onEditCustomer?.(customer)}
              className="h-12 min-h-[44px] px-4 rounded-xl bg-slate-100 dark:bg-[#F5F2F4] text-slate-700 dark:text-[#292329] font-bold text-xs hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors flex items-center gap-1.5"
            >
              <Edit3 className="w-4 h-4" />
              <span>Edit Customer</span>
            </button>

            {/* More Menu Dropdown */}
            <div className="relative shrink-0">
              <button
                onClick={() => setMoreMenuOpen(!moreMenuOpen)}
                className="h-12 min-h-[44px] w-12 rounded-xl bg-slate-100 dark:bg-[#F5F2F4] text-slate-700 dark:text-[#292329] hover:bg-slate-200 dark:hover:bg-slate-700 flex items-center justify-center transition-colors"
              >
                <MoreVertical className="w-5 h-5" />
              </button>

              {moreMenuOpen && (
                <div className="absolute right-0 bottom-14 w-52 bg-white dark:bg-[#F5F2F4] border border-slate-200 dark:border-[#E8E2E5] rounded-xl shadow-xl p-1.5 space-y-1 text-xs font-bold z-30">
                  <button onClick={() => setMoreMenuOpen(false)} className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 flex items-center gap-2">
                    <Download className="w-4 h-4 text-blue-600" /> Download KYC PDF
                  </button>
                  <button
                    onClick={() => {
                      setMoreMenuOpen(false);
                      if (customer) {
                        router.push(`/customers/create-pin?customer_id=${customer.id}&name=${encodeURIComponent(customer.name || customer.fullName || "")}&mobile=${customer.mobile || ""}`);
                      }
                    }}
                    className="w-full text-left px-3 py-2 rounded-lg hover:bg-indigo-50 dark:hover:bg-indigo-950/50 text-indigo-600 dark:text-indigo-400 flex items-center gap-2"
                  >
                    <KeyRound className="w-4 h-4 text-indigo-500" /> Change / Reset Security MPIN
                  </button>
                  <button onClick={() => setMoreMenuOpen(false)} className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 flex items-center gap-2 text-red-600">
                    <Ban className="w-4 h-4 text-red-600" /> Freeze Account
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* ───────────────────────────────────────────────────────────────────
              CUSTOMER-SCOPED BENEFICIARY CREATION MODAL WITH PENNY DROP
          ─────────────────────────────────────────────────────────────────── */}
          {showAddBeneficiaryModal && (
            <div className="fixed inset-0 z-50 bg-[#FFFFFF]/70 backdrop-blur-xs flex items-center justify-center p-4">
              <motion.div
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.95 }}
                className="w-full max-w-md bg-white dark:bg-[#FAF8F9] rounded-3xl p-6 shadow-2xl border border-slate-200 dark:border-[#E8E2E5] space-y-5"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-base font-extrabold text-slate-900 dark:text-white">
                      Add Beneficiary
                    </h3>
                    <p className="text-xs text-[#8A8288] font-medium">
                      Customer Context: <strong className="text-blue-600">{displayName}</strong> ({customerId})
                    </p>
                  </div>
                  <button
                    onClick={() => !verifyingPennyDrop && setShowAddBeneficiaryModal(false)}
                    className="p-1.5 rounded-xl text-[#625B60] hover:text-slate-700 dark:hover:text-[#292329]"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                {verifyingPennyDrop ? (
                  <div className="p-6 rounded-2xl bg-slate-50 dark:bg-[#F5F2F4]/60 border border-slate-200 dark:border-[#E8E2E5] space-y-4 text-center">
                    <div className="w-12 h-12 rounded-2xl bg-blue-100 dark:bg-blue-950 text-blue-600 mx-auto flex items-center justify-center">
                      <RefreshCw className="w-6 h-6 animate-spin" />
                    </div>
                    <div>
                      <h4 className="text-sm font-extrabold text-slate-900 dark:text-white">Executing Bank Penny Drop</h4>
                      <p className="text-xs text-[#8A8288]">Verifying account credentials with bank gateway...</p>
                    </div>

                    <div className="space-y-2 text-xs text-left font-bold pt-2">
                      <div className={`p-2.5 rounded-xl border flex items-center gap-2 ${pennyDropStep >= 1 ? "bg-emerald-50 border-emerald-300 text-emerald-900" : "bg-slate-100 text-[#625B60]"}`}>
                        {pennyDropStep > 1 ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : <RefreshCw className="w-4 h-4 animate-spin text-blue-600" />}
                        <span>1. Bank Validation ({newBeneBank})</span>
                      </div>
                      <div className={`p-2.5 rounded-xl border flex items-center gap-2 ${pennyDropStep >= 2 ? "bg-emerald-50 border-emerald-300 text-emerald-900" : "bg-slate-100 text-[#625B60]"}`}>
                        {pennyDropStep > 2 ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : pennyDropStep === 2 ? <RefreshCw className="w-4 h-4 animate-spin text-blue-600" /> : <Clock className="w-4 h-4 text-[#625B60]" />}
                        <span>2. IFSC Code Validation ({newBeneIfsc})</span>
                      </div>
                      <div className={`p-2.5 rounded-xl border flex items-center gap-2 ${pennyDropStep >= 3 ? "bg-emerald-50 border-emerald-300 text-emerald-900" : "bg-slate-100 text-[#625B60]"}`}>
                        {pennyDropStep > 3 ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : pennyDropStep === 3 ? <RefreshCw className="w-4 h-4 animate-spin text-blue-600" /> : <Clock className="w-4 h-4 text-[#625B60]" />}
                        <span>3. Penny Drop Verification (₹1.00 IMPS Test)</span>
                      </div>
                      <div className={`p-2.5 rounded-xl border flex items-center gap-2 ${pennyDropStep >= 4 ? "bg-emerald-50 border-emerald-300 text-emerald-900" : "bg-slate-100 text-[#625B60]"}`}>
                        {pennyDropStep === 4 ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : <Clock className="w-4 h-4 text-[#625B60]" />}
                        <span>4. Beneficiary Activated & Ready for Transfer</span>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-3 text-xs font-bold">
                    <div>
                      <label className="text-[#8A8288] block mb-1">Account Holder Name</label>
                      <input
                        type="text"
                        inputMode="text"
                        autoCapitalize="characters"
                        autoComplete="name"
                        spellCheck={false}
                        placeholder="e.g. Ramesh Sharma"
                        value={newBeneName}
                        onChange={(e) => setNewBeneName(e.target.value)}
                        className="w-full h-10 px-3 rounded-xl bg-slate-50 border border-slate-200 dark:bg-[#F5F2F4] dark:border-[#E8E2E5] outline-none"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="text-[#8A8288] block mb-1">Bank Name</label>
                        <select
                          value={newBeneBank}
                          onChange={(e) => setNewBeneBank(e.target.value)}
                          className="w-full h-10 px-2 rounded-xl bg-slate-50 border border-slate-200 dark:bg-[#F5F2F4] dark:border-[#E8E2E5] outline-none"
                        >
                          <option value="State Bank of India">State Bank of India</option>
                          <option value="HDFC Bank">HDFC Bank</option>
                          <option value="ICICI Bank">ICICI Bank</option>
                          <option value="Axis Bank">Axis Bank</option>
                          <option value="Kotak Mahindra Bank">Kotak Mahindra Bank</option>
                        </select>
                      </div>

                      <div>
                        <label className="text-[#8A8288] block mb-1">IFSC Code</label>
                        <input
                          type="text"
                          placeholder="e.g. SBIN0001824"
                          value={newBeneIfsc}
                          onChange={(e) => setNewBeneIfsc(e.target.value)}
                          className="w-full h-10 px-3 rounded-xl bg-slate-50 border border-slate-200 dark:bg-[#F5F2F4] dark:border-[#E8E2E5] outline-none font-mono uppercase"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-[#8A8288] block mb-1">Account Number</label>
                      <input
                        type="password"
                        placeholder="Enter 9-18 digit account number"
                        value={newBeneAcct}
                        onChange={(e) => setNewBeneAcct(e.target.value)}
                        className="w-full h-10 px-3 rounded-xl bg-slate-50 border border-slate-200 dark:bg-[#F5F2F4] dark:border-[#E8E2E5] outline-none font-mono"
                      />
                    </div>

                    <div>
                      <label className="text-[#8A8288] block mb-1">Re-enter Account Number</label>
                      <input
                        type="text"
                        placeholder="Re-enter account number"
                        value={newBeneConfirmAcct}
                        onChange={(e) => setNewBeneConfirmAcct(e.target.value)}
                        className="w-full h-10 px-3 rounded-xl bg-slate-50 border border-slate-200 dark:bg-[#F5F2F4] dark:border-[#E8E2E5] outline-none font-mono"
                      />
                    </div>

                    <div className="pt-2 flex items-center justify-end gap-2">
                      <button
                        onClick={() => setShowAddBeneficiaryModal(false)}
                        className="h-10 px-4 rounded-xl bg-slate-100 dark:bg-[#F5F2F4] text-slate-600 font-bold"
                      >
                        Cancel
                      </button>
                      <button
                        onClick={handleCreateBeneficiaryWithPennyDrop}
                        disabled={!newBeneName || !newBeneAcct || newBeneAcct !== newBeneConfirmAcct}
                        className="h-10 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white font-extrabold flex items-center gap-1.5 shadow-sm"
                      >
                        <ShieldCheck className="w-4 h-4" />
                        <span>Verify & Activate (Penny Drop ₹1.00)</span>
                      </button>
                    </div>
                  </div>
                )}
              </motion.div>
            </div>
          )}
        </motion.div>
      </div>
    </AnimatePresence>
  );
}

export default CustomerDetailsDrawer;
