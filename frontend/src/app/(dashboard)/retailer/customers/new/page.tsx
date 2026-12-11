"use client";

import React, { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import {
  Box,
  Typography,
  IconButton,
  Stack,
  Chip,
  Alert,
  CircularProgress,
  Divider,
  Paper,
  Avatar,
  LinearProgress,
  Grid,
  Button,
  TextField,
  InputAdornment,
  Tooltip,
  Dialog,
} from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import CloseIcon from "@mui/icons-material/Close";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ShieldIcon from "@mui/icons-material/Shield";
import VerifiedIcon from "@mui/icons-material/Verified";
import VerifiedUserIcon from "@mui/icons-material/VerifiedUser";
import ReplayIcon from "@mui/icons-material/Replay";
import SaveIcon from "@mui/icons-material/Save";
import AccessTimeIcon from "@mui/icons-material/AccessTime";
import PersonIcon from "@mui/icons-material/Person";
import PersonAddIcon from "@mui/icons-material/PersonAdd";
import VisibilityIcon from "@mui/icons-material/Visibility";
import MenuIcon from "@mui/icons-material/Menu";
import RefreshIcon from "@mui/icons-material/Refresh";
import NotificationsIcon from "@mui/icons-material/Notifications";
import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import PhoneIphoneIcon from "@mui/icons-material/PhoneIphone";
import SearchIcon from "@mui/icons-material/Search";
import SpeedIcon from "@mui/icons-material/Speed";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import CloseRoundedIcon from "@mui/icons-material/CloseRounded";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import { motion, AnimatePresence } from "framer-motion";

import { retailerApi, apiClient } from "@/services/retailer-api";
import { notificationEngine } from "@/services/notification-engine";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { MobileBottomNav } from "@/components/layout/mobile-bottom-nav";
import { CustomerIdentityCard } from "@/components/customers/CustomerIdentityCard";

// Stepper labels: Mobile → OTP → Aadhaar eKYC → Verified Profile (PIN removed)
const STEPS = [
  { label: "Mobile", est: "10s" },
  { label: "OTP", est: "30s" },
  { label: "Aadhaar eKYC", est: "45s" },
  { label: "Verified Profile", est: "Done" },
];

export default function NewCustomerWorkspacePage() {
  const router = useRouter();
  const { setSelectedCustomer, referrerUrl } = useTransactionMemoryStore();
  const { wallet, syncBalance, refreshBalances, outlet } = useRetailerStore();

  const [activeStep, setActiveStep] = useState(0);

  // Customer State
  const [mobileNumber, setMobileNumber] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [aadhaarNumber, setAadhaarNumber] = useState("");
  const [otpValue, setOtpValue] = useState("");
  const [aadhaarOtp, setAadhaarOtp] = useState("");

  // Validation & Lookup States
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupError, setLookupError] = useState("");
  const [existingCustomer, setExistingCustomer] = useState<any | null>(null);
  const [serviceHealth, setServiceHealth] = useState<{ healthy: boolean; message: string; api_status?: string; db_status?: string } | null>({
    healthy: true,
    message: "Online",
    api_status: "Online",
    db_status: "Healthy",
  });
  const [otpSent, setOtpSent] = useState(false);
  const [otpLoading, setOtpLoading] = useState(false);
  const [otpError, setOtpError] = useState("");
  const [otpVerified, setOtpVerified] = useState(false);
  const [resendTimer, setResendTimer] = useState(0);
  const [canResend, setCanResend] = useState(true);
  const [otpChannel, setOtpChannel] = useState<"WHATSAPP" | "SMS">("WHATSAPP");
  const [aadhaarOtpSent, setAadhaarOtpSent] = useState(false);
  const [aadhaarVerified, setAadhaarVerified] = useState(false);
  const [aadhaarLoading, setAadhaarLoading] = useState(false);
  const [aadhaarError, setAadhaarError] = useState("");
  const [aadhaarRefId, setAadhaarRefId] = useState("");
  const [createdCustomer, setCreatedCustomer] = useState<any | null>(null);
  const [aadhaarProfile, setAadhaarProfile] = useState<any | null>(null);
  const [verificationMethod, setVerificationMethod] = useState<"PAN" | "AADHAAR">("PAN");
  const [verificationCharge, setVerificationCharge] = useState<number>(4.0);
  const [verificationEnabled, setVerificationEnabled] = useState<boolean>(true);
  const [panNumber, setPanNumber] = useState("");
  const [panLoading, setPanLoading] = useState(false);
  const [panError, setPanError] = useState("");
  const [panProfile, setPanProfile] = useState<any | null>(null);
  const [panIdempotencyKey, setPanIdempotencyKey] = useState("");
  const [regSubmitting, setRegSubmitting] = useState(false);
  const [regError, setRegError] = useState("");
  const [showDebitConfirmModal, setShowDebitConfirmModal] = useState(false);
  const [chargePreview, setChargePreview] = useState<{
    service_charge: number;
    tax_rate: number;
    cgst: number;
    sgst: number;
    tax_amount: number;
    total_amount: number;
    is_chargeable: boolean;
    message?: string;
  }>({
    service_charge: 5.0,
    tax_rate: 0.18,
    cgst: 0.45,
    sgst: 0.45,
    tax_amount: 0.90,
    total_amount: 5.90,
    is_chargeable: true,
  });
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isInputFocused, setIsInputFocused] = useState(false);

  // Auto-Save Draft Timestamp
  const [lastSaved, setLastSaved] = useState<string>("Just now");

  // OTP Countdown Timer
  useEffect(() => {
    let timer: any;
    if (resendTimer > 0) {
      timer = setInterval(() => {
        setResendTimer((prev) => {
          if (prev <= 1) {
            setCanResend(true);
            return 0;
          }
          return prev - 1;
        });
      }, 1000);
    }
    return () => clearInterval(timer);
  }, [resendTimer]);

  // Initial Health Check on page load
  useEffect(() => {
    retailerApi.checkPayoutWorkflowHealth().then((res) => {
      if (res) setServiceHealth(res);
    });
  }, []);

  const handleRefreshClick = async () => {
    setIsRefreshing(true);
    try {
      if (typeof refreshBalances === "function") await refreshBalances();
      const health = await retailerApi.checkPayoutWorkflowHealth();
      if (health) setServiceHealth(health);
    } catch {
      // Ignore
    } finally {
      setTimeout(() => setIsRefreshing(false), 500);
    }
  };

  // Numeric-only input & Automatic duplicate search after 10 digits
  const handleMobileChange = (val: string) => {
    const clean = val.replace(/\D/g, "").slice(0, 10);
    setMobileNumber(clean);

    if (clean.length > 0 && !/^[6789]/.test(clean)) {
      setLookupError("Mobile number must start with 6, 7, 8, or 9");
      setExistingCustomer(null);
      return;
    }
    if (clean.length > 0 && clean.length < 10) {
      setLookupError("");
      setExistingCustomer(null);
      return;
    }

    setLookupError("");
    if (clean.length < 10) {
      setExistingCustomer(null);
    }
  };

  useEffect(() => {
    const fetchVerificationConfigAndPreview = async () => {
      try {
        const cfgRes = await apiClient.get("/payout-workflow/customer-verification/config");
        const cfgData = cfgRes.data?.data || cfgRes.data;
        if (cfgData && typeof cfgData === "object") {
          const method = cfgData.verification_method === "AADHAAR" ? "AADHAAR" : "PAN";
          const charge = Number(cfgData.verification_charge ?? 4.0);
          setVerificationMethod(method);
          setVerificationCharge(charge);
          setVerificationEnabled(cfgData.is_enabled !== false);
          if (method === "AADHAAR") {
            setChargePreview({
              service_charge: charge,
              tax_rate: 0,
              cgst: 0,
              sgst: 0,
              tax_amount: 0,
              total_amount: charge,
              is_chargeable: charge > 0,
              message: `Aadhaar verification charge: ₹${charge.toFixed(2)}.`,
            });
            return;
          }
        }
      } catch (err) {
        console.warn("Using default PAN verification config:", err);
      }
      try {
        const res = await apiClient.get("/payout-workflow/aadhaar/charge-preview?verification_context=CUSTOMER_VERIFICATION");
        const data = res.data?.data || res.data;
        if (data && typeof data === "object") {
          const serviceCharge = Number(data.service_charge ?? 5.0);
          const taxRate = Number(data.tax_rate ?? 0.18);
          const cgst = Number(data.cgst ?? (serviceCharge * (taxRate / 2)));
          const sgst = Number(data.sgst ?? (serviceCharge * (taxRate / 2)));
          const taxAmount = Number(data.tax_amount ?? (cgst + sgst));
          const totalAmount = Number(data.total_amount ?? (serviceCharge + taxAmount));
          setChargePreview({
            service_charge: serviceCharge,
            tax_rate: taxRate,
            cgst: cgst,
            sgst: sgst,
            tax_amount: taxAmount,
            total_amount: totalAmount,
            is_chargeable: true,
            message: data.message,
          });
        }
      } catch (err) {
        console.warn("Dynamic fallback charge preview applied:", err);
        const serviceCharge = 5.0;
        const taxRate = 0.18;
        const cgst = serviceCharge * 0.09;
        const sgst = serviceCharge * 0.09;
        const taxAmount = cgst + sgst;
        const totalAmount = serviceCharge + taxAmount;
        setChargePreview({
          service_charge: serviceCharge,
          tax_rate: taxRate,
          cgst: cgst,
          sgst: sgst,
          tax_amount: taxAmount,
          total_amount: totalAmount,
          is_chargeable: true,
        });
      }
    };
    fetchVerificationConfigAndPreview();
  }, []);

  useEffect(() => {
    if (mobileNumber.length === 10 && /^[6789]/.test(mobileNumber)) {
      handleSearchCustomer(mobileNumber);
    } else if (mobileNumber.length === 0) {
      setExistingCustomer(null);
      setLookupError("");
    }
  }, [mobileNumber]);

  const handleSearchCustomer = async (num: string) => {
    setLookupLoading(true);
    setLookupError("");
    setExistingCustomer(null);

    // 1. Health check before customer search
    const health = await retailerApi.checkPayoutWorkflowHealth();
    if (health) setServiceHealth(health);

    if (health && !health.healthy) {
      setLookupLoading(false);
      setLookupError(health.message || "Customer service is currently offline.");
      return;
    }

    // 2. Perform Customer Search API call
    try {
      const res = await retailerApi.searchPayoutCustomer(num);
      setLookupLoading(false);

      if (res && res.status === "SUCCESS" && Array.isArray(res.data) && res.data.length > 0) {
        const match = res.data.find((c: any) => c.mobile_number === num) || res.data[0];
        const resolvedName =
          match.full_name ||
          match.name ||
          match.registered_name ||
          `${match.first_name || ""} ${match.last_name || ""}`.trim() ||
          "";
        const verifiedMatch = {
          ...match,
          mobile_number: match.mobile_number || num,
          full_name: resolvedName || "Not available",
          customer_number: match.customer_number || match.public_id || `CUST-${num}`,
          kyc_status: match.kyc_status || match.kyc_level || "Not available",
          risk_score: match.risk_score ?? null,
          monthly_limit: match.monthly_limit ?? null,
        };
        setExistingCustomer(verifiedMatch);
        notificationEngine.notify("CUSTOMER_VERIFIED", `Existing customer found: ${verifiedMatch.full_name}`);
      } else {
        setExistingCustomer(null);
      }
    } catch (err) {
      setLookupLoading(false);
      setLookupError("Customer search failed due to a server error.");
      setExistingCustomer(null);
    }
  };

  const handleClear = () => {
    setMobileNumber("");
    setExistingCustomer(null);
    setLookupError("");
  };

  const saveDraft = () => {
    try {
      localStorage.setItem(
        "pay2pay_customer_workspace_draft",
        JSON.stringify({ mobileNumber, firstName, lastName, email, activeStep })
      );
      setLastSaved(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      notificationEngine.notify("CUSTOMER_VERIFIED", "Customer Registration Draft Saved");
    } catch {
      // Ignore
    }
  };

  const handleResendMobileOtp = async (channel: "WHATSAPP" | "SMS" = "WHATSAPP") => {
    if (!canResend && resendTimer > 0) return;
    setOtpLoading(true);
    setOtpError("");
    setOtpChannel(channel);
    try {
      const res = await retailerApi.generateMobileOtp(mobileNumber, channel);
      setOtpLoading(false);
      if (res && (res.status === "SUCCESS" || res.data)) {
        setCanResend(false);
        setResendTimer(30);
        notificationEngine.notify("OTP_RECEIVED", `OTP Resent via ${channel === "WHATSAPP" ? "WhatsApp" : "SMS"} to +91 ${mobileNumber}`);
      } else {
        const errMsg = res?.detail || res?.error || res?.message || "Failed to resend OTP code";
        setOtpError(errMsg);
        notificationEngine.notify("TRANSACTION_FAILED", errMsg);
      }
    } catch (err: any) {
      setOtpLoading(false);
      const errMsg = err?.response?.data?.detail || err?.message || "Failed to resend OTP";
      setOtpError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleSendMobileOtp = async () => {
    if (mobileNumber.length !== 10) return;
    setOtpLoading(true);
    setOtpError("");
    setLookupError("");

    let cust = createdCustomer;
    if (!cust && firstName && lastName) {
      cust = {
        first_name: firstName,
        last_name: lastName,
        mobile_number: mobileNumber,
        email: email || undefined,
        kyc_status: "PENDING_VERIFICATION",
      };
      setCreatedCustomer(cust);
    }

    try {
      const res = await retailerApi.generateMobileOtp(mobileNumber, "WHATSAPP");
      setOtpLoading(false);
      if (res && (res.status === "SUCCESS" || res.data)) {
        setOtpSent(true);
        setCanResend(false);
        setResendTimer(30);
        if (verificationMethod !== "PAN") {
          setActiveStep(1);
        }
        notificationEngine.notify("OTP_RECEIVED", `WhatsApp OTP Dispatched to +91 ${mobileNumber}`);
      } else {
        const errMsg = res?.detail || res?.error || res?.message || "Failed to dispatch WhatsApp OTP. Please check mobile number.";
        setOtpError(errMsg);
        notificationEngine.notify("TRANSACTION_FAILED", errMsg);
      }
    } catch (err: any) {
      setOtpLoading(false);
      const errMsg = err?.response?.data?.detail || err?.message || "Failed to dispatch WhatsApp OTP";
      setOtpError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleVerifyMobileOtp = async () => {
    const cleanOtp = otpValue.replace(/\D/g, "").slice(0, 6);
    if (cleanOtp.length !== 6) {
      setOtpError("Please enter the complete 6-digit OTP code received on WhatsApp");
      return;
    }
    setOtpLoading(true);
    setOtpError("");

    try {
      const res = await retailerApi.verifyMobileOtp(mobileNumber, cleanOtp);
      setOtpLoading(false);
      if (res && res.status === "SUCCESS") {
        setOtpVerified(true);
        setOtpError("");
        notificationEngine.notify(
          "CUSTOMER_VERIFIED",
          verificationMethod === "PAN"
            ? "✓ WhatsApp OTP Verified Successfully!"
            : "✓ WhatsApp OTP Verified Successfully! Proceeding to Step 2 — Aadhaar eKYC"
        );
        if (verificationMethod !== "PAN") {
          setActiveStep(2);
        }
      } else {
        const errMsg = res?.detail || res?.error || res?.message || "Invalid WhatsApp OTP code. Please check your WhatsApp message and try again.";
        setOtpError(errMsg);
        notificationEngine.notify("TRANSACTION_FAILED", errMsg);
      }
    } catch (err: any) {
      setOtpLoading(false);
      const errMsg = err?.response?.data?.detail || err?.response?.data?.message || err?.message || "Invalid OTP code. Please try again.";
      setOtpError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleVerifyPan = async () => {
    const cleanPan = panNumber.trim().toUpperCase();
    if (!/^[A-Z]{5}[0-9]{4}[A-Z]$/.test(cleanPan)) {
      setPanError("Please enter a valid 10-character PAN number (e.g. ABCDE1234F)");
      return;
    }
    const currentBalance = wallet?.mainBalance ?? 0;
    if (verificationCharge > 0 && currentBalance < verificationCharge) {
      setPanError(
        `Insufficient wallet balance for PAN verification. Available: ₹${currentBalance.toFixed(2)}, Required: ₹${verificationCharge.toFixed(2)}.`
      );
      return;
    }

    setPanLoading(true);
    setPanError("");
    try {
      const idemKey = `PAN-${mobileNumber}-${cleanPan}-${Date.now()}`;
      const res = await apiClient.post("/payout-workflow/pan/verify", {
        pan_number: cleanPan,
        mobile_number: mobileNumber,
        retailer_id: outlet?.id || outlet?.code || undefined,
        idempotency_key: idemKey,
        create_customer: false,
        require_mobile_otp: true,
      });
      setPanLoading(false);
      const data = res.data?.data || res.data;
      if (data && data.status === "VERIFIED") {
        setPanProfile(data);
        setPanIdempotencyKey(data.idempotency_key || idemKey);
        if (data.name_parts) {
          setFirstName(data.name_parts.first_name || "");
          setLastName(data.name_parts.last_name || "");
        } else if (data.registered_name) {
          setFirstName(data.registered_name);
        }
        try {
          if (typeof refreshBalances === "function") await refreshBalances();
          else if (typeof syncBalance === "function") await syncBalance();
        } catch { }
        notificationEngine.notify(
          "CUSTOMER_VERIFIED",
          `PAN Verified Successfully for ${data.registered_name || "Customer"}!`
        );
      } else {
        setPanError(data?.message || "PAN verification failed");
      }
    } catch (err: any) {
      setPanLoading(false);
      const rawDetail = err?.response?.data?.detail || err?.response?.data?.message || err?.message;
      const errMsg = typeof rawDetail === "object" ? (rawDetail.message || JSON.stringify(rawDetail)) : rawDetail || "Failed to verify PAN";
      setPanError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleCompletePanRegistration = async () => {
    const cleanEmail = email.trim();
    if (cleanEmail && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(cleanEmail)) {
      setRegError("Please enter a valid email address.");
      return;
    }
    setRegSubmitting(true);
    setRegError("");
    try {
      const res = await apiClient.post("/payout-workflow/customer/complete-pan-registration", {
        mobile_number: mobileNumber,
        idempotency_key: panIdempotencyKey,
        email: cleanEmail || undefined,
      });
      setRegSubmitting(false);
      const data = res.data?.data || res.data;
      if (data?.customer) {
        setCreatedCustomer(data.customer);
        notificationEngine.notify(
          "CUSTOMER_VERIFIED",
          `Registration completed for ${data.customer.full_name || "Customer"}!`
        );
        setActiveStep(3);
      } else {
        setRegError(data?.message || "Failed to complete registration.");
      }
    } catch (err: any) {
      setRegSubmitting(false);
      const rawDetail = err?.response?.data?.detail || err?.response?.data?.message || err?.message;
      const errMsg = typeof rawDetail === "object" ? (rawDetail.message || JSON.stringify(rawDetail)) : rawDetail || "Registration failed";
      setRegError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleOpenDebitConfirmation = () => {
    if (aadhaarNumber.length !== 12) {
      setAadhaarError("Aadhaar Number must be exactly 12 digits");
      return;
    }
    setAadhaarError("");
    setShowDebitConfirmModal(true);
  };

  const handleConfirmAndSendAadhaarOtp = async () => {
    const totalRequired = chargePreview.total_amount;
    const currentBalance = wallet?.mainBalance ?? 0;
    if (currentBalance < totalRequired) {
      setAadhaarError(
        `Insufficient wallet balance for Aadhaar verification. Available: ₹${currentBalance.toFixed(2)}, Required: ₹${totalRequired.toFixed(2)}. Please top up your wallet to proceed.`
      );
      notificationEngine.notify(
        "TRANSACTION_FAILED",
        `Insufficient wallet balance (₹${currentBalance.toFixed(2)}) for Aadhaar verification (₹${totalRequired.toFixed(2)}).`
      );
      return;
    }

    setAadhaarLoading(true);
    setAadhaarError("");
    try {
      const res = await apiClient.post("/payout-workflow/aadhaar-otp/generate", {
        aadhaar_number: aadhaarNumber,
        customer_id: existingCustomer?.public_id || createdCustomer?.public_id,
        mobile_number: mobileNumber,
        retailer_id: outlet?.id || outlet?.code || undefined,
        verification_context: "CUSTOMER_VERIFICATION",
      });
      const data = res.data;
      setAadhaarLoading(false);
      if (data && (data.status === "SUCCESS" || data.status === "OTP_SENT" || data.data?.status === "OTP_SENT")) {
        setShowDebitConfirmModal(false);
        setAadhaarOtpSent(true);
        const refId = data.data?.ref_id || data.data?.ref_number || data.ref_id || data.ref_number || "";
        setAadhaarRefId(refId);
        const totalCharged = data.data?.fee_debited ?? totalRequired;
        notificationEngine.notify(
          "OTP_RECEIVED",
          `Aadhaar eKYC OTP Dispatched via UIDAI. Wallet debited: ₹${totalCharged.toFixed(2)}`
        );
        try {
          if (typeof refreshBalances === "function") await refreshBalances();
          else if (typeof syncBalance === "function") await syncBalance();
        } catch { }
      } else {
        const errMsg = data?.detail || data?.error || data?.message || "Failed to generate Aadhaar OTP";
        const cleanMsg = typeof errMsg === "object" ? (errMsg.message || JSON.stringify(errMsg)) : errMsg;
        setAadhaarError(cleanMsg);
        setShowDebitConfirmModal(false);
        notificationEngine.notify("TRANSACTION_FAILED", cleanMsg);
      }
    } catch (err: any) {
      setAadhaarLoading(false);
      setShowDebitConfirmModal(false);
      const rawDetail = err?.response?.data?.detail || err?.response?.data?.message || err?.message;
      let errMsg = typeof rawDetail === "object" ? (rawDetail.message || JSON.stringify(rawDetail)) : rawDetail || "Failed to generate Aadhaar OTP";
      if (typeof errMsg === "string" && (errMsg.includes("is not a function") || errMsg.includes("Cannot read propert"))) {
        errMsg = "Failed to generate Aadhaar OTP. Please check your details and try again.";
      }
      setAadhaarError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleVerifyAadhaarOtp = async () => {
    const cleanOtp = aadhaarOtp.replace(/\D/g, "").slice(0, 6);
    if (cleanOtp.length !== 6) {
      setAadhaarError("Aadhaar OTP must be exactly 6 digits");
      return;
    }
    setAadhaarLoading(true);
    setAadhaarError("");
    try {
      const res = await apiClient.post("/payout-workflow/aadhaar-otp/verify", {
        customer_id: existingCustomer?.public_id || createdCustomer?.public_id || undefined,
        mobile_number: mobileNumber,
        ref_number: aadhaarRefId,
        ref_id: aadhaarRefId,
        otp_code: cleanOtp,
        masked_aadhaar: `XXXX-XXXX-${aadhaarNumber.slice(-4)}`,
        aadhaar_number: aadhaarNumber,
        retailer_id: outlet?.id || outlet?.code || undefined,
        verification_context: "CUSTOMER_VERIFICATION",
      });
      const data = res.data;
      setAadhaarLoading(false);
      if (data && data.status === "SUCCESS") {
        const profile = data.data || data.profile || data;
        setAadhaarVerified(true);
        setAadhaarProfile(profile);

        const updatedCust = {
          public_id: profile.customer_id || createdCustomer?.public_id,
          id: profile.customer_number || createdCustomer?.customer_number,
          customer_number: profile.customer_number || createdCustomer?.customer_number,
          full_name: profile.full_name || `${firstName} ${lastName}`.trim(),
          name: profile.full_name || `${firstName} ${lastName}`.trim(),
          mobile: mobileNumber,
          mobile_number: mobileNumber,
          photo_url: profile.photo_url || profile.photo_avatar || profile.photo_base64 || "",
          photo_avatar: profile.photo_url || profile.photo_avatar || profile.photo_base64 || "",
          masked_aadhaar: profile.masked_aadhaar || `XXXX-XXXX-${aadhaarNumber.slice(-4)}`,
          dob: profile.dob || "",
          gender: profile.gender || "",
          care_of: profile.care_of || "",
          address: profile.full_address || profile.address || "",
          full_address: profile.full_address || profile.address || "",
          kyc_status: profile.kyc_status || (profile.verification_status === "VERIFIED" ? "APPROVED" : "PENDING"),
          aadhaar_verified: true,
          monthly_limit: profile.monthly_limit ?? (createdCustomer?.monthly_limit ?? 200000),
          risk_score: profile.risk_score ?? (createdCustomer?.risk_score ?? 0),
        };
        setCreatedCustomer(updatedCust);

        notificationEngine.notify(
          "CUSTOMER_VERIFIED",
          `Aadhaar eKYC Verified Successfully for ${profile.full_name || "Customer"}!`
        );
        try {
          if (typeof refreshBalances === "function") refreshBalances();
          else if (typeof syncBalance === "function") syncBalance();
        } catch { }
        // Skip PIN completely — jump directly to Verified Profile (Step 3)
        setActiveStep(3);
      } else {
        const errMsg = res?.detail || res?.error || res?.message || "Invalid Aadhaar OTP code";
        setAadhaarError(errMsg);
        notificationEngine.notify("TRANSACTION_FAILED", errMsg);
      }
    } catch (err: any) {
      setAadhaarLoading(false);
      const rawDetail = err?.response?.data?.detail || err?.response?.data?.message || err?.message;
      let errMsg = typeof rawDetail === "object" ? (rawDetail.message || JSON.stringify(rawDetail)) : rawDetail || "Failed to verify Aadhaar OTP";
      if (typeof errMsg === "string" && (errMsg.includes("is not a function") || errMsg.includes("Cannot read propert"))) {
        errMsg = "Failed to verify Aadhaar OTP. Please check your OTP and try again.";
      }
      setAadhaarError(errMsg);
      notificationEngine.notify("TRANSACTION_FAILED", errMsg);
    }
  };

  const handleCompleteAndReturn = (custToSelect?: any) => {
    const target = custToSelect || createdCustomer || aadhaarProfile;
    const formatted = {
      ...target,
      id: target?.customer_number || target?.public_id || target?.id || `CUST-${mobileNumber}`,
      public_id: target?.public_id || target?.customer_id || target?.id,
      name: target?.full_name || target?.name || `${firstName} ${lastName}`.trim() || "Customer",
      full_name: target?.full_name || target?.name || `${firstName} ${lastName}`.trim() || "Customer",
      mobile: target?.mobile_number || target?.mobile || mobileNumber,
      mobile_number: target?.mobile_number || target?.mobile || mobileNumber,
      kyc_status: target?.kyc_status || "VERIFIED",
      photo_url: target?.photo_url || target?.photo_avatar || aadhaarProfile?.photo_url || "",
    };
    setSelectedCustomer(formatted);
    localStorage.removeItem("pay2pay_customer_workspace_draft");
    router.push(referrerUrl || "/retailer/dmt");
  };

  const handleCancel = () => {
    router.push(referrerUrl || "/retailer/dmt");
  };

  const activeSteps = React.useMemo(
    () =>
      verificationMethod === "PAN"
        ? [
            { label: "WhatsApp Verification", est: "15s" },
            { label: "PAN Verification", est: "10s" },
            { label: "Email & Registration", est: "5s" },
            { label: "Verified Profile", est: "Done" },
          ]
        : STEPS,
    [verificationMethod]
  );
  const isFormValid = mobileNumber.length === 10 && firstName.trim() !== "" && lastName.trim() !== "" && !lookupLoading && !existingCustomer;
  const completionPercentage = Math.round(((activeStep + 1) / activeSteps.length) * 100);

  const mainBalanceFormatted = wallet?.mainBalance != null
    ? Number(wallet.mainBalance).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
    : "0.00";

  return (
    <Box
      sx={{
        minHeight: "100vh",
        bgcolor: "var(--app-background)",
        color: "var(--company-text)",
        display: "flex",
        flexDirection: "column",
        overflowX: "hidden",
        position: "relative",
        // CRITICAL SAFE AREA FIX: ensure bottom nav never collides with content
        pb: { xs: 14, sm: 10, md: 6 },
      }}
    >
      {/* ── 1. COMPANY-THEMED HEADER ── */}
      <Paper
        elevation={0}
        sx={{
          position: "sticky",
          top: 0,
          zIndex: 1100,
          px: { xs: 1.5, sm: 3 },
          py: 1.25,
          bgcolor: "var(--header-background)",
          borderBottom: "1px solid var(--company-border)",
          boxShadow: "0 2px 10px rgba(15, 23, 42, 0.05)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        {/* Left: Back/Menu & Title */}
        <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
          <IconButton
            onClick={handleCancel}
            aria-label="Back to dashboard"
            sx={{
              color: "var(--company-primary)",
              bgcolor: "var(--brand-surface)",
              border: "1px solid var(--brand-border)",
              p: 1,
              "&:hover": { bgcolor: "var(--company-primary)", color: "var(--company-button-text)" },
            }}
          >
            <MenuIcon sx={{ fontSize: 20 }} />
          </IconButton>

          <Box>
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "17px", sm: "19px" },
                letterSpacing: "-0.3px",
                color: "var(--company-primary)",
              }}
            >
              Customers
            </Typography>
            <Typography sx={{ color: "var(--text-muted)", fontSize: "11px", fontWeight: 600, display: { xs: "none", sm: "block" } }}>
              Duplicate Check &amp; Identification Terminal
            </Typography>
          </Box>
        </Stack>

        {/* Right: Wallet Pill, Refresh, Notification, Profile Avatar */}
        <Stack direction="row" spacing={1.25} sx={{ alignItems: "center" }}>
          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 0.75,
              px: 1.5,
              py: 0.6,
              borderRadius: "10px",
              bgcolor: "var(--brand-surface)",
              border: "1px solid var(--brand-border)",
            }}
          >
            <AccountBalanceWalletIcon sx={{ fontSize: 16, color: "var(--company-primary)" }} />
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "12.5px", sm: "14px" },
                fontFamily: "monospace",
                color: "var(--company-primary)",
              }}
            >
              ₹{mainBalanceFormatted}
            </Typography>
          </Box>

          <IconButton
            onClick={handleRefreshClick}
            size="small"
            aria-label="Refresh balances"
            sx={{
              color: "var(--company-text)",
              bgcolor: "var(--app-background)",
              border: "1px solid var(--company-border)",
              p: 0.75,
              transition: "transform 0.3s ease",
              transform: isRefreshing ? "rotate(180deg)" : "none",
              "&:hover": { bgcolor: "var(--brand-surface)", borderColor: "var(--company-primary)", color: "var(--company-primary)" },
            }}
          >
            <RefreshIcon sx={{ fontSize: 18 }} />
          </IconButton>

          <IconButton
            onClick={() => router.push("/retailer/notifications")}
            size="small"
            aria-label="Notifications"
            sx={{
              color: "var(--company-text)",
              bgcolor: "var(--app-background)",
              border: "1px solid var(--company-border)",
              p: 0.75,
              "&:hover": { bgcolor: "var(--brand-surface)", borderColor: "var(--company-primary)", color: "var(--company-primary)" },
            }}
          >
            <NotificationsIcon sx={{ fontSize: 18 }} />
          </IconButton>

          <Avatar
            onClick={() => router.push("/retailer/profile")}
            sx={{
              width: 32,
              height: 32,
              cursor: "pointer",
              bgcolor: "var(--company-primary)",
              color: "var(--company-button-text)",
              fontWeight: 900,
              fontSize: "12px",
              transition: "transform 0.2s",
              "&:hover": { transform: "scale(1.05)" },
            }}
          >
            S
          </Avatar>
        </Stack>
      </Paper>

      {/* ── 2. MAIN SCROLLABLE CONTENT BODY ── */}
      <Box sx={{ maxWidth: 880, width: "100%", mx: "auto", px: { xs: 1.5, sm: 3 }, pt: { xs: 2, sm: 3 } }}>
        {/* ── CUSTOMER SEARCH & IDENTIFICATION CARD (GLASSMORPHISM) ── */}
        <Paper
          elevation={0}
          sx={{
            p: { xs: 2, sm: 3 },
            borderRadius: "16px",
            bgcolor: "var(--surface-background)",
            border: "1px solid var(--company-border)",
            boxShadow: "0 4px 16px rgba(15, 23, 42, 0.06)",
            mb: 2.5,
            position: "relative",
            overflow: "hidden",
          }}
        >
          {/* Top Brand Accent Line */}
          <Box
            sx={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: "3px",
              background: "var(--brand-gradient)",
            }}
          />

          {/* Header Row: Title & Online Status Badge */}
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ justifyContent: "space-between", alignItems: { xs: "flex-start", sm: "center" }, mb: 1.5 }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
              <Box
                sx={{
                  width: 30,
                  height: 30,
                  borderRadius: "8px",
                  bgcolor: "var(--brand-surface)",
                  border: "1px solid var(--brand-border)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <SearchIcon sx={{ color: "var(--company-primary)", fontSize: 17 }} />
              </Box>
              <Typography
                sx={{
                  fontWeight: 800,
                  fontSize: { xs: "13.5px", sm: "14.5px" },
                  letterSpacing: "0.04em",
                  textTransform: "uppercase",
                  color: "var(--company-primary)",
                }}
              >
                Customer Search &amp; Identification
              </Typography>
            </Stack>

            <Chip
              icon={
                <Box
                  sx={{
                    width: 7,
                    height: 7,
                    borderRadius: "50%",
                    bgcolor: "#16A34A",
                  }}
                />
              }
              label="Backend: Online | DB: Healthy"
              size="small"
              sx={{
                bgcolor: "#DCFCE7",
                border: "1px solid #86EFAC",
                color: "#166534",
                fontWeight: 700,
                fontSize: "11px",
                height: 26,
              }}
            />
          </Stack>

          <Typography sx={{ color: "var(--text-muted)", fontSize: "13px", mb: 2 }}>
            Enter 10-digit mobile number for real-time duplicate check and customer identification.
          </Typography>

          {/* ── MOBILE NUMBER INPUT FIELD ── */}
          <Box sx={{ mb: 1.25 }}>
            <Typography sx={{ color: "var(--company-text)", fontSize: "12px", fontWeight: 700, letterSpacing: "0.03em", mb: 0.75, textTransform: "uppercase" }}>
              Mobile Number *
            </Typography>

            <TextField
              fullWidth
              autoFocus
              value={mobileNumber}
              onChange={(e) => handleMobileChange(e.target.value)}
              placeholder="Enter 10-digit mobile number"
              autoComplete="off"
              slotProps={{
                htmlInput: {
                  maxLength: 10,
                  inputMode: "numeric",
                  onFocus: () => setIsInputFocused(true),
                  onBlur: () => setIsInputFocused(false),
                },
                input: {
                  startAdornment: (
                    <InputAdornment position="start">
                      <PhoneIphoneIcon sx={{ color: isInputFocused ? "var(--company-primary)" : "var(--text-muted)", fontSize: 20, transition: "color 0.2s" }} />
                    </InputAdornment>
                  ),
                  endAdornment: (
                    <InputAdornment position="end" sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                      {lookupLoading && <CircularProgress size={18} sx={{ color: "var(--company-primary)" }} />}

                      {mobileNumber.length > 0 && !lookupLoading && (
                        <Chip
                          label={
                            existingCustomer
                              ? "✔ 10/10 · Identified"
                              : mobileNumber.length === 10
                                ? "✔ 10/10 Digits"
                                : `${mobileNumber.length}/10`
                          }
                          size="small"
                          sx={{
                            height: 24,
                            fontSize: "11px",
                            fontWeight: 800,
                            fontFamily: "monospace",
                            bgcolor: existingCustomer ? "#DCFCE7" : "var(--brand-surface)",
                            color: existingCustomer ? "#166534" : "var(--company-primary)",
                            border: existingCustomer ? "1px solid #86EFAC" : "1px solid var(--brand-border)",
                          }}
                        />
                      )}

                      {mobileNumber && (
                        <IconButton
                          size="small"
                          aria-label="Clear mobile number"
                          onClick={handleClear}
                          sx={{
                            p: 0.5,
                            color: "var(--text-muted)",
                            "&:hover": { color: "var(--company-primary)", bgcolor: "var(--brand-surface)" },
                          }}
                        >
                          <CloseRoundedIcon sx={{ fontSize: 18 }} />
                        </IconButton>
                      )}
                    </InputAdornment>
                  ),
                  sx: {
                    height: { xs: 48, sm: 52 },
                    fontSize: "15px",
                    fontWeight: 700,
                    letterSpacing: "0.04em",
                    fontFamily: "monospace",
                    color: "var(--input-text)",
                    bgcolor: "var(--input-background)",
                    borderRadius: "12px",
                    border: isInputFocused
                      ? "1.5px solid var(--input-focus-border)"
                      : existingCustomer
                        ? "1.5px solid #16A34A"
                        : "1px solid var(--input-border)",
                    boxShadow: isInputFocused ? "0 0 0 3px var(--brand-surface)" : "none",
                    transition: "all 0.2s ease-in-out",
                    "& input::placeholder": {
                      color: "var(--input-placeholder)",
                      opacity: 1,
                    },
                    "& .MuiOutlinedInput-notchedOutline": {
                      border: "none",
                    },
                  },
                },
              }}
            />
          </Box>

          {/* Validation Status Message */}
          <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", px: 0.5 }}>
            <Typography
              sx={{
                fontSize: "11.5px",
                fontWeight: 700,
                color: lookupError
                  ? "#EF4444"
                  : existingCustomer
                    ? "#4ADE80"
                    : mobileNumber.length === 10
                      ? "#FBBF24"
                      : "rgba(255, 255, 255, 0.5)",
                display: "flex",
                alignItems: "center",
                gap: 0.5,
              }}
            >
              {lookupLoading
                ? "Searching customer duplicate database..."
                : lookupError
                  ? `⚠ ${lookupError}`
                  : existingCustomer
                    ? "✓ Existing customer identified"
                    : mobileNumber.length === 10
                      ? "No existing record found · Ready for new onboarding"
                      : "Numeric 10 digits starting with 6, 7, 8, or 9"}
            </Typography>
          </Box>

          {/* Error Banner with Retry Button */}
          {lookupError && (
            <Alert
              severity="error"
              action={
                <Button
                  color="inherit"
                  size="small"
                  startIcon={<ReplayIcon />}
                  onClick={() => handleSearchCustomer(mobileNumber)}
                  sx={{ fontWeight: 800, textTransform: "none", color: "#FCA5A5" }}
                >
                  Retry
                </Button>
              }
              sx={{
                mt: 2,
                borderRadius: "12px",
                fontWeight: 700,
                bgcolor: "rgba(239, 68, 68, 0.15) !important",
                color: "#FCA5A5 !important",
                border: "1px solid rgba(239, 68, 68, 0.4) !important",
                "& .MuiAlert-icon": { color: "#EF4444 !important" },
              }}
            >
              {lookupError}
            </Alert>
          )}
        </Paper>

        {/* ── 3. EXISTING CUSTOMER FOUND CARD (LUXURY GLASSMORPHISM) ── */}
        <AnimatePresence>
          {existingCustomer && (
            <motion.div
              initial={{ opacity: 0, y: 20, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -20, scale: 0.98 }}
              transition={{ duration: 0.3 }}
            >
              <Paper
                elevation={0}
                sx={{
                  p: { xs: 2, sm: 3 },
                  borderRadius: "16px",
                  bgcolor: "var(--surface-background)",
                  border: "1px solid #86EFAC",
                  boxShadow: "0 4px 16px rgba(15, 23, 42, 0.06)",
                  mb: 3,
                  position: "relative",
                  overflow: "hidden",
                }}
              >
                {/* Top Green Specular Sheen */}
                <Box
                  sx={{
                    position: "absolute",
                    top: 0,
                    left: "10%",
                    right: "10%",
                    height: "1px",
                    background: "linear-gradient(90deg, transparent 0%, rgba(74, 222, 128, 0.6) 50%, transparent 100%)",
                    boxShadow: "0 0 12px rgba(74, 222, 128, 0.5)",
                  }}
                />

                {/* Header: Verified Shield Avatar & Match Confirmed */}
                <Stack direction="row" spacing={2} sx={{ alignItems: "center", mb: 2.5 }}>
                  <Avatar
                    sx={{
                      width: 50,
                      height: 50,
                      bgcolor: "#DCFCE7",
                      border: "1.5px solid #16A34A",
                      color: "#15803D",
                    }}
                  >
                    <VerifiedUserIcon sx={{ fontSize: 26 }} />
                  </Avatar>

                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Stack direction="row" spacing={1.25} sx={{ alignItems: "center", mb: 0.25, flexWrap: "wrap", gap: 0.75 }}>
                      <Typography
                        sx={{
                          fontWeight: 900,
                          fontSize: { xs: "17px", sm: "19px" },
                          color: "#166534",
                          letterSpacing: "-0.2px",
                        }}
                      >
                        Existing Customer Found
                      </Typography>

                      <Chip
                        label="Match Confirmed"
                        size="small"
                        sx={{
                          bgcolor: "#DCFCE7",
                          border: "1px solid #86EFAC",
                          color: "#166534",
                          fontWeight: 800,
                          fontSize: "11px",
                          height: 22,
                        }}
                      />
                    </Stack>

                    <Typography sx={{ color: "var(--text-muted)", fontSize: "12.5px", fontWeight: 600 }}>
                      Verified customer profile in database
                    </Typography>
                  </Box>
                </Stack>

                {/* 6 HIGH-CONTRAST INFORMATION TILES */}
                {(() => {
                  const kycRaw = String(existingCustomer.kyc_status || "Not available").toUpperCase();
                  const isKycOk = kycRaw === "APPROVED" || kycRaw === "VERIFIED" || kycRaw === "FULL_KYC";
                  const isKycFailed = kycRaw === "FAILED" || kycRaw === "REJECTED";
                  const kycBg = isKycOk ? "#F0FDF4" : isKycFailed ? "#FEF2F2" : "#FFFBEB";
                  const kycBorder = isKycOk ? "#BBF7D0" : isKycFailed ? "#FECACA" : "#FDE68A";
                  const kycColor = isKycOk ? "#166534" : isKycFailed ? "#991B1B" : "#92400E";

                  const hasRisk = existingCustomer.risk_score !== null && existingCustomer.risk_score !== undefined;
                  const riskVal = hasRisk ? Number(existingCustomer.risk_score) : null;
                  const riskLabel =
                    riskVal === null ? "" : riskVal <= 30 ? "Low Risk" : riskVal <= 70 ? "Medium Risk" : "High Risk";
                  const riskColor =
                    riskVal === null ? "var(--text-muted)" : riskVal <= 30 ? "#166534" : riskVal <= 70 ? "#92400E" : "#991B1B";

                  const hasLimit = existingCustomer.monthly_limit !== null && existingCustomer.monthly_limit !== undefined;

                  return (
                    <Box
                      sx={{
                        display: "grid",
                        gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", md: "repeat(3, 1fr)" },
                        gap: 1.5,
                        mb: 3,
                      }}
                    >
                      {/* 1. Customer Name */}
                      <Box
                        sx={{
                          p: 1.5,
                          borderRadius: "12px",
                          bgcolor: "var(--surface-background)",
                          border: "1px solid var(--company-border)",
                        }}
                      >
                        <Typography sx={{ color: "var(--text-muted)", fontSize: "10.5px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", mb: 0.35 }}>
                          Customer Name
                        </Typography>
                        <Typography sx={{ fontWeight: 800, color: "var(--company-text)", fontSize: { xs: "14px", sm: "15px" }, wordBreak: "break-word", lineHeight: 1.35 }}>
                          {existingCustomer.full_name || "Not available"}
                        </Typography>
                      </Box>

                      {/* 2. Mobile Number */}
                      <Box
                        sx={{
                          p: 1.5,
                          borderRadius: "12px",
                          bgcolor: "var(--surface-background)",
                          border: "1px solid var(--company-border)",
                        }}
                      >
                        <Typography sx={{ color: "var(--text-muted)", fontSize: "10.5px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", mb: 0.35 }}>
                          Mobile Number
                        </Typography>
                        <Typography sx={{ fontWeight: 800, color: "var(--company-text)", fontSize: { xs: "14px", sm: "15px" }, fontFamily: "monospace" }}>
                          {existingCustomer.mobile_number ? `+91 ${existingCustomer.mobile_number}` : "Not available"}
                        </Typography>
                      </Box>

                      {/* 3. Customer ID */}
                      <Box
                        sx={{
                          p: 1.5,
                          borderRadius: "12px",
                          bgcolor: "var(--brand-surface)",
                          border: "1px solid var(--brand-border)",
                        }}
                      >
                        <Typography sx={{ color: "var(--text-muted)", fontSize: "10.5px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", mb: 0.35 }}>
                          Customer ID
                        </Typography>
                        <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", justifyContent: "space-between" }}>
                          <Typography sx={{ fontWeight: 800, color: "var(--company-primary)", fontSize: { xs: "13px", sm: "14px" }, fontFamily: "monospace", wordBreak: "break-all" }}>
                            {existingCustomer.customer_number || existingCustomer.public_id || "Not available"}
                          </Typography>
                          {(existingCustomer.customer_number || existingCustomer.public_id) && (
                            <Button
                              size="small"
                              onClick={() => {
                                try {
                                  navigator.clipboard?.writeText(String(existingCustomer.customer_number || existingCustomer.public_id));
                                } catch {}
                              }}
                              sx={{
                                minWidth: "auto",
                                px: 1,
                                py: 0.25,
                                fontSize: "11px",
                                fontWeight: 700,
                                color: "var(--company-primary)",
                                textTransform: "none",
                              }}
                            >
                              Copy
                            </Button>
                          )}
                        </Stack>
                      </Box>

                      {/* 4. KYC Status */}
                      <Box
                        sx={{
                          p: 1.5,
                          borderRadius: "12px",
                          bgcolor: kycBg,
                          border: `1px solid ${kycBorder}`,
                        }}
                      >
                        <Typography sx={{ color: "var(--text-muted)", fontSize: "10.5px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", mb: 0.35 }}>
                          KYC Status
                        </Typography>
                        <Typography sx={{ fontWeight: 800, color: kycColor, fontSize: { xs: "13.5px", sm: "14.5px" }, display: "flex", alignItems: "center", gap: 0.5 }}>
                          {isKycOk ? "✓ " : ""}{existingCustomer.kyc_status || "Not available"}
                        </Typography>
                      </Box>

                      {/* 5. Risk Score */}
                      <Box
                        sx={{
                          p: 1.5,
                          borderRadius: "12px",
                          bgcolor: "var(--surface-background)",
                          border: "1px solid var(--company-border)",
                        }}
                      >
                        <Typography sx={{ color: "var(--text-muted)", fontSize: "10.5px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", mb: 0.35 }}>
                          Risk Score
                        </Typography>
                        <Typography sx={{ fontWeight: 800, color: riskColor, fontSize: { xs: "13.5px", sm: "14.5px" } }}>
                          {riskVal !== null ? `${riskVal} / 100 (${riskLabel})` : "Not available"}
                        </Typography>
                      </Box>

                      {/* 6. Monthly Limit */}
                      <Box
                        sx={{
                          p: 1.5,
                          borderRadius: "12px",
                          bgcolor: "#FFFBEB",
                          border: "1px solid #FDE68A",
                        }}
                      >
                        <Typography sx={{ color: "var(--text-muted)", fontSize: "10.5px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", mb: 0.35 }}>
                          Monthly Limit
                        </Typography>
                        <Typography
                          sx={{
                            fontWeight: 900,
                            fontSize: { xs: "15px", sm: "16px" },
                            fontFamily: "monospace",
                            color: "#92400E",
                          }}
                        >
                          {hasLimit ? `₹${Number(existingCustomer.monthly_limit).toLocaleString("en-IN")}` : "Not available"}
                        </Typography>
                      </Box>
                    </Box>
                  );
                })()}

                {/* ── ACTION BUTTONS ROW (100% VISIBLE & ELEVATED) ── */}
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ width: "100%" }}>
                  {/* Primary CTA: "Use Customer" */}
                  <Button
                    variant="contained"
                    onClick={() => handleCompleteAndReturn(existingCustomer)}
                    endIcon={<ArrowForwardIcon />}
                    sx={{
                      flex: 1.4,
                      height: { xs: 46, sm: 48 },
                      borderRadius: "12px",
                      fontWeight: 800,
                      fontSize: { xs: "14px", sm: "15px" },
                      background: "var(--brand-gradient)",
                      color: "var(--company-button-text)",
                      textTransform: "none",
                      letterSpacing: "-0.2px",
                      boxShadow: "0 4px 14px var(--brand-surface)",
                      transition: "all 0.2s ease-in-out",
                      "&:hover": {
                        opacity: 0.92,
                        transform: "translateY(-1px)",
                      },
                    }}
                  >
                    Use Customer
                  </Button>

                  {/* Secondary CTA: "View Profile" */}
                  <Button
                    variant="outlined"
                    startIcon={<VisibilityIcon sx={{ color: "var(--company-primary)" }} />}
                    onClick={() => router.push(`/customers/customer-360?id=${existingCustomer.public_id || existingCustomer.id}`)}
                    sx={{
                      flex: 1,
                      height: { xs: 46, sm: 48 },
                      borderRadius: "12px",
                      fontWeight: 800,
                      fontSize: { xs: "13.5px", sm: "14.5px" },
                      color: "var(--company-primary)",
                      borderColor: "var(--brand-border)",
                      bgcolor: "var(--brand-surface)",
                      textTransform: "none",
                      "&:hover": {
                        bgcolor: "var(--company-primary)",
                        color: "var(--company-button-text)",
                      },
                    }}
                  >
                    View Profile
                  </Button>

                  {/* Neutral Action: "Cancel" */}
                  <Button
                    variant="outlined"
                    onClick={handleClear}
                    sx={{
                      flex: 0.8,
                      height: { xs: 46, sm: 48 },
                      borderRadius: "12px",
                      fontWeight: 800,
                      fontSize: { xs: "13.5px", sm: "14.5px" },
                      color: "var(--company-text)",
                      borderColor: "var(--company-border)",
                      bgcolor: "var(--surface-background)",
                      textTransform: "none",
                      "&:hover": {
                        bgcolor: "var(--app-background)",
                        borderColor: "var(--text-muted)",
                      },
                    }}
                  >
                    Cancel
                  </Button>
                </Stack>
              </Paper>
            </motion.div>
          )}
        </AnimatePresence>

        {/* ── 4A. SINGLE-PAGE CUSTOMER REGISTRATION (PAN FLOW) ── */}
        {!existingCustomer && mobileNumber.length === 10 && verificationMethod === "PAN" && (
          <Paper
            elevation={0}
            sx={{
              p: { xs: 2, sm: 3 },
              borderRadius: "16px",
              bgcolor: "var(--surface-background)",
              border: "1px solid var(--company-border)",
              boxShadow: "0 4px 16px rgba(15, 23, 42, 0.06)",
              mb: 3,
            }}
          >
            {createdCustomer ? (
              <Stack spacing={2.5} sx={{ textAlign: "center", py: 1 }}>
                <Box
                  sx={{
                    width: 60,
                    height: 60,
                    borderRadius: "50%",
                    bgcolor: "#DCFCE7",
                    border: "2px solid #16A34A",
                    color: "#16A34A",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    mx: "auto",
                  }}
                >
                  <CheckCircleIcon sx={{ fontSize: 34 }} />
                </Box>
                <Box>
                  <Typography sx={{ fontWeight: 900, fontSize: "19px", color: "#166534" }}>
                    Customer Registered Successfully ✓
                  </Typography>
                  <Typography sx={{ color: "var(--text-muted)", fontSize: "13px", mt: 0.5 }}>
                    Registration Reference:{" "}
                    <strong style={{ color: "var(--company-primary)" }}>
                      {createdCustomer.customer_number || createdCustomer.id}
                    </strong>
                  </Typography>
                </Box>

                <CustomerIdentityCard
                  customerName={createdCustomer.full_name || panProfile?.registered_name || "Verified Customer"}
                  customerNumber={createdCustomer.customer_number || createdCustomer.id || `CUST-${mobileNumber}`}
                  maskedMobile={createdCustomer.masked_mobile || `XXXXXX${mobileNumber.slice(-4)}`}
                  registrationDate={createdCustomer.registration_date}
                  verificationMethod="PAN"
                  verificationStatus="VERIFIED"
                  qrToken={createdCustomer.qr_token || panProfile?.qr_token}
                />

                <Stack
                  direction={{ xs: "column", sm: "row" }}
                  spacing={1.5}
                  sx={{ pt: 1, maxWidth: 680, width: "100%", mx: "auto" }}
                >
                  <Button
                    variant="contained"
                    onClick={() => handleCompleteAndReturn(createdCustomer)}
                    endIcon={<ArrowForwardIcon />}
                    sx={{
                      flex: 1,
                      minHeight: 46,
                      borderRadius: "12px",
                      fontWeight: 800,
                      whiteSpace: "nowrap",
                      background: "var(--brand-gradient)",
                      color: "var(--company-button-text)",
                      textTransform: "none",
                    }}
                  >
                    Use Customer
                  </Button>
                  <Button
                    variant="outlined"
                    onClick={() => {
                      setCreatedCustomer(null);
                      setPanProfile(null);
                      setPanNumber("");
                      setPanIdempotencyKey("");
                      setOtpSent(false);
                      setOtpVerified(false);
                      setOtpValue("");
                      setEmail("");
                      handleClear();
                    }}
                    sx={{
                      flex: 1,
                      minHeight: 46,
                      borderRadius: "12px",
                      fontWeight: 800,
                      whiteSpace: "nowrap",
                      color: "var(--company-primary)",
                      borderColor: "var(--brand-border)",
                      textTransform: "none",
                    }}
                  >
                    Register Another Customer
                  </Button>
                </Stack>
              </Stack>
            ) : (
              <Stack spacing={2.5}>
                {/* Header */}
                <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", pb: 1.5, borderBottom: "1px solid var(--company-border)" }}>
                  <Avatar
                    sx={{
                      width: 40,
                      height: 40,
                      bgcolor: "var(--brand-surface)",
                      border: "1px solid var(--brand-border)",
                      color: "var(--company-primary)",
                    }}
                  >
                    <PersonAddIcon sx={{ fontSize: 22 }} />
                  </Avatar>
                  <Box sx={{ flex: 1 }}>
                    <Typography sx={{ fontWeight: 800, fontSize: "16px", color: "var(--company-primary)" }}>
                      New Customer Registration
                    </Typography>
                    <Typography sx={{ color: "var(--text-muted)", fontSize: "12px" }}>
                      Complete WhatsApp OTP, PAN Verification &amp; optional Email on this page.
                    </Typography>
                  </Box>
                </Stack>

                {/* SECTION A: WHATSAPP MOBILE VERIFICATION */}
                <Box sx={{ p: 2, borderRadius: "12px", bgcolor: "var(--app-background)", border: "1px solid var(--company-border)" }}>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.25 }}>
                    <Typography sx={{ fontWeight: 800, fontSize: "13.5px", color: "var(--company-text)" }}>
                      1. WhatsApp Mobile Verification
                    </Typography>
                    {otpVerified ? (
                      <Chip
                        label="✓ WhatsApp Verified"
                        size="small"
                        sx={{ bgcolor: "#DCFCE7", color: "#166534", border: "1px solid #86EFAC", fontWeight: 800, fontSize: "11px" }}
                      />
                    ) : otpSent ? (
                      <Chip
                        label={canResend ? "OTP Sent" : `Resend in ${resendTimer}s`}
                        size="small"
                        sx={{ bgcolor: "var(--brand-surface)", color: "var(--company-primary)", fontWeight: 700, fontSize: "11px" }}
                      />
                    ) : null}
                  </Stack>

                  <Typography sx={{ color: "var(--text-muted)", fontSize: "12.5px", mb: 1.5 }}>
                    Mobile Number: <strong style={{ color: "var(--company-text)" }}>+91 {mobileNumber}</strong>
                  </Typography>

                  {otpError && (
                    <Alert severity="error" sx={{ mb: 1.5, borderRadius: "10px", fontWeight: 600 }}>
                      {otpError}
                    </Alert>
                  )}

                  {!otpVerified && (
                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.25} alignItems={{ xs: "stretch", sm: "center" }}>
                      {!otpSent ? (
                        <Button
                          variant="contained"
                          disabled={otpLoading}
                          onClick={handleSendMobileOtp}
                          sx={{
                            height: 44,
                            px: 3,
                            borderRadius: "10px",
                            fontWeight: 800,
                            background: "var(--brand-gradient)",
                            color: "var(--company-button-text)",
                            textTransform: "none",
                          }}
                        >
                          {otpLoading ? "Sending WhatsApp OTP..." : "Send WhatsApp OTP"}
                        </Button>
                      ) : (
                        <>
                          <TextField
                            value={otpValue}
                            onChange={(e) => {
                              setOtpValue(e.target.value.replace(/\D/g, "").slice(0, 6));
                              if (otpError) setOtpError("");
                            }}
                            placeholder="Enter 6-digit OTP"
                            size="small"
                            sx={{ flex: 1 }}
                            slotProps={{
                              input: {
                                sx: {
                                  height: 44,
                                  bgcolor: "var(--input-background)",
                                  color: "var(--input-text)",
                                  borderRadius: "10px",
                                  border: "1px solid var(--input-border)",
                                  fontFamily: "monospace",
                                  fontWeight: 800,
                                  letterSpacing: "0.2em",
                                  "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1, letterSpacing: "normal" },
                                },
                              },
                            }}
                          />
                          <Button
                            variant="contained"
                            disabled={otpValue.length !== 6 || otpLoading}
                            onClick={handleVerifyMobileOtp}
                            sx={{
                              height: 44,
                              px: 3,
                              borderRadius: "10px",
                              fontWeight: 800,
                              background: "var(--brand-gradient)",
                              color: "var(--company-button-text)",
                              textTransform: "none",
                            }}
                          >
                            {otpLoading ? "Verifying..." : "Verify OTP"}
                          </Button>
                          <Button
                            size="small"
                            disabled={!canResend || otpLoading}
                            onClick={() => handleResendMobileOtp("WHATSAPP")}
                            sx={{ color: canResend ? "var(--company-primary)" : "var(--text-muted)", fontWeight: 700, textTransform: "none" }}
                          >
                            {canResend ? "Resend" : `${resendTimer}s`}
                          </Button>
                        </>
                      )}
                    </Stack>
                  )}
                </Box>

                {/* SECTION B: PAN CARD VERIFICATION (ALWAYS VISIBLE) */}
                <Box sx={{ p: 2, borderRadius: "12px", bgcolor: "var(--app-background)", border: "1px solid var(--company-border)" }}>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.25, flexWrap: "wrap", gap: 1 }}>
                    <Typography sx={{ fontWeight: 800, fontSize: "13.5px", color: "var(--company-text)" }}>
                      2. PAN Card Verification
                    </Typography>
                    {panProfile ? (
                      <Chip
                        label="✓ PAN Verified"
                        size="small"
                        sx={{ bgcolor: "#DCFCE7", color: "#166534", border: "1px solid #86EFAC", fontWeight: 800, fontSize: "11px" }}
                      />
                    ) : (
                      <Chip
                        label={`Charge: ₹${verificationCharge.toFixed(2)}`}
                        size="small"
                        sx={{ bgcolor: "var(--brand-surface)", color: "var(--company-primary)", border: "1px solid var(--brand-border)", fontWeight: 800, fontSize: "11px", fontFamily: "monospace" }}
                      />
                    )}
                  </Stack>

                  {panError && (
                    <Alert severity="error" sx={{ mb: 1.5, borderRadius: "10px", fontWeight: 600 }}>
                      {panError}
                    </Alert>
                  )}

                  {!panProfile ? (
                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.25} alignItems={{ xs: "stretch", sm: "center" }}>
                      <TextField
                        value={panNumber}
                        onChange={(e) => {
                          setPanNumber(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 10));
                          if (panError) setPanError("");
                        }}
                        placeholder="Enter 10-Character PAN (e.g. ABCDE1234F)"
                        size="small"
                        sx={{ flex: 1 }}
                        slotProps={{
                          input: {
                            sx: {
                              height: 44,
                              bgcolor: "var(--input-background)",
                              color: "var(--input-text)",
                              borderRadius: "10px",
                              border: "1px solid var(--input-border)",
                              fontFamily: "monospace",
                              fontWeight: 800,
                              letterSpacing: "1.5px",
                              "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1, letterSpacing: "normal" },
                            },
                          },
                        }}
                      />
                      <Button
                        variant="contained"
                        disabled={!otpVerified || !verificationEnabled || panNumber.length !== 10 || panLoading}
                        onClick={handleVerifyPan}
                        sx={{
                          height: 44,
                          px: 3,
                          borderRadius: "10px",
                          fontWeight: 800,
                          background: "var(--brand-gradient)",
                          color: "var(--company-button-text)",
                          textTransform: "none",
                          "&.Mui-disabled": {
                            bgcolor: "var(--company-border)",
                            background: "var(--company-border)",
                            color: "var(--text-muted)",
                          },
                        }}
                      >
                        {panLoading ? "Verifying PAN..." : "Verify PAN"}
                      </Button>
                    </Stack>
                  ) : (
                    <Box sx={{ p: 1.5, borderRadius: "10px", bgcolor: "#F0FDF4", border: "1px solid #86EFAC" }}>
                      <Grid container spacing={1.5}>
                        <Grid size={{ xs: 12, sm: 6 }}>
                          <Typography sx={{ color: "var(--text-muted)", fontSize: "11px" }}>Verified Customer Name (Cashfree)</Typography>
                          <Typography sx={{ color: "#166534", fontWeight: 800, fontSize: "14px" }}>{panProfile.registered_name}</Typography>
                        </Grid>
                        <Grid size={{ xs: 6, sm: 3 }}>
                          <Typography sx={{ color: "var(--text-muted)", fontSize: "11px" }}>PAN (Masked)</Typography>
                          <Typography sx={{ color: "var(--company-text)", fontWeight: 700, fontFamily: "monospace", fontSize: "13px" }}>{panProfile.masked_pan}</Typography>
                        </Grid>
                        <Grid size={{ xs: 6, sm: 3 }}>
                          <Typography sx={{ color: "var(--text-muted)", fontSize: "11px" }}>PAN Type</Typography>
                          <Typography sx={{ color: "var(--company-text)", fontWeight: 700, fontSize: "13px" }}>{panProfile.pan_type || "Individual"}</Typography>
                        </Grid>
                      </Grid>
                    </Box>
                  )}

                  {!otpVerified && !panProfile && (
                    <Typography sx={{ color: "var(--text-muted)", fontSize: "11.5px", mt: 1 }}>
                      Verify WhatsApp OTP above to enable PAN verification.
                    </Typography>
                  )}
                </Box>

                {/* SECTION C: EMAIL ADDRESS (OPTIONAL, ALWAYS VISIBLE) */}
                <Box sx={{ p: 2, borderRadius: "12px", bgcolor: "var(--app-background)", border: "1px solid var(--company-border)" }}>
                  <Typography sx={{ fontWeight: 800, fontSize: "13.5px", color: "var(--company-text)", mb: 1 }}>
                    3. Email Address (Optional)
                  </Typography>
                  <TextField
                    fullWidth
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      if (regError) setRegError("");
                    }}
                    placeholder="e.g. customer@near4you.store (Optional)"
                    type="email"
                    size="small"
                    slotProps={{
                      input: {
                        sx: {
                          height: 44,
                          bgcolor: "var(--input-background)",
                          color: "var(--input-text)",
                          borderRadius: "10px",
                          border: "1px solid var(--input-border)",
                          fontSize: "14px",
                          "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                        },
                      },
                    }}
                  />
                </Box>

                {regError && (
                  <Alert severity="error" sx={{ borderRadius: "10px", fontWeight: 600 }}>
                    {regError}
                  </Alert>
                )}

                {/* SINGLE REGISTER CUSTOMER BUTTON */}
                <Button
                  variant="contained"
                  disabled={!otpVerified || !panProfile || regSubmitting}
                  onClick={handleCompletePanRegistration}
                  endIcon={regSubmitting ? <CircularProgress size={16} color="inherit" /> : <ArrowForwardIcon />}
                  sx={{
                    height: 48,
                    borderRadius: "12px",
                    fontWeight: 800,
                    fontSize: "15px",
                    background: "var(--brand-gradient)",
                    color: "var(--company-button-text)",
                    textTransform: "none",
                    "&.Mui-disabled": {
                      bgcolor: "var(--company-border)",
                      background: "var(--company-border)",
                      color: "var(--text-muted)",
                    },
                  }}
                >
                  {regSubmitting ? "Registering Customer..." : "Register Customer"}
                </Button>
              </Stack>
            )}
          </Paper>
        )}

        {/* ── 4B. AADHAAR ONBOARDING STEPPER (WHEN ADMIN CONFIGURES AADHAAR) ── */}
        {!existingCustomer && mobileNumber.length === 10 && verificationMethod !== "PAN" && (
          <Paper
            elevation={0}
            sx={{
              p: { xs: 2, sm: 3 },
              borderRadius: "16px",
              bgcolor: "var(--surface-background)",
              border: "1px solid var(--company-border)",
              boxShadow: "0 4px 16px rgba(15, 23, 42, 0.06)",
              mb: 3,
            }}
          >
            {/* Stepper Header */}
            <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", mb: 2 }}>
              <Avatar
                sx={{
                  width: 42,
                  height: 42,
                  bgcolor: "var(--brand-surface)",
                  border: "1px solid var(--brand-border)",
                  color: "var(--company-primary)",
                }}
              >
                <PersonAddIcon sx={{ fontSize: 22 }} />
              </Avatar>
              <Box sx={{ flex: 1 }}>
                <Typography
                  sx={{
                    fontWeight: 800,
                    fontSize: "16px",
                    color: "var(--company-primary)",
                  }}
                >
                  New Customer Onboarding
                </Typography>
                <Typography sx={{ color: "var(--text-muted)", fontSize: "12px", fontWeight: 600 }}>
                  Step {activeStep + 1} of {activeSteps.length} — {activeSteps[activeStep]?.label}
                </Typography>
              </Box>

              <Chip
                label={`${completionPercentage}%`}
                size="small"
                sx={{
                  bgcolor: "var(--brand-surface)",
                  border: "1px solid var(--brand-border)",
                  color: "var(--company-primary)",
                  fontWeight: 800,
                  fontSize: "11px",
                }}
              />
            </Stack>

            <LinearProgress
              variant="determinate"
              value={completionPercentage}
              sx={{
                height: 6,
                borderRadius: 3,
                bgcolor: "var(--company-border)",
                mb: 2.5,
                "& .MuiLinearProgress-bar": {
                  background: "var(--brand-gradient)",
                },
              }}
            />

            {/* STEP 0 (PAN FLOW): WHATSAPP MOBILE OTP */}
            {activeStep === 0 && verificationMethod === "PAN" && (
              <Stack spacing={2}>
                <Box
                  sx={{
                    p: 1.75,
                    borderRadius: "12px",
                    bgcolor: "var(--brand-surface)",
                    border: "1px solid var(--brand-border)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: 1,
                  }}
                >
                  <Box>
                    <Typography sx={{ color: "var(--company-primary)", fontSize: "13px", fontWeight: 800 }}>
                      Step 1: WhatsApp Mobile Verification
                    </Typography>
                    <Typography sx={{ color: "var(--text-muted)", fontSize: "12px" }}>
                      Verify <strong>+91 {mobileNumber}</strong> via WhatsApp OTP before PAN verification.
                    </Typography>
                  </Box>
                  {otpSent && (
                    <Chip
                      label={canResend ? "OTP Sent" : `Resend in ${resendTimer}s`}
                      size="small"
                      sx={{
                        bgcolor: "#DCFCE7",
                        color: "#166534",
                        border: "1px solid #86EFAC",
                        fontWeight: 700,
                        fontSize: "11px",
                      }}
                    />
                  )}
                </Box>

                {otpError && (
                  <Alert severity="error" sx={{ borderRadius: "12px", fontWeight: 600 }}>
                    {otpError}
                  </Alert>
                )}

                {!otpSent ? (
                  <Button
                    variant="contained"
                    disabled={mobileNumber.length !== 10 || otpLoading}
                    onClick={handleSendMobileOtp}
                    endIcon={otpLoading ? <CircularProgress size={16} color="inherit" /> : <ArrowForwardIcon />}
                    sx={{
                      height: 48,
                      borderRadius: "12px",
                      fontWeight: 800,
                      fontSize: "14.5px",
                      background: "var(--brand-gradient)",
                      color: "var(--company-button-text)",
                      textTransform: "none",
                    }}
                  >
                    {otpLoading ? "Sending WhatsApp OTP..." : "Send WhatsApp OTP →"}
                  </Button>
                ) : (
                  <>
                    <TextField
                      fullWidth
                      value={otpValue}
                      onChange={(e) => {
                        setOtpValue(e.target.value.replace(/\D/g, "").slice(0, 6));
                        if (otpError) setOtpError("");
                      }}
                      placeholder="Enter 6-digit WhatsApp OTP"
                      autoFocus
                      slotProps={{
                        input: {
                          sx: {
                            bgcolor: "var(--input-background)",
                            color: "var(--input-text)",
                            borderRadius: "12px",
                            border: "1px solid var(--input-border)",
                            fontSize: "20px",
                            fontWeight: 900,
                            fontFamily: "monospace",
                            letterSpacing: "0.25em",
                            textAlign: "center",
                            "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1, letterSpacing: "normal", fontSize: "14px" },
                            "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                          },
                        },
                      }}
                    />
                    <Button
                      variant="contained"
                      disabled={otpValue.length !== 6 || otpLoading}
                      onClick={handleVerifyMobileOtp}
                      sx={{
                        height: 48,
                        borderRadius: "12px",
                        fontWeight: 800,
                        fontSize: "14.5px",
                        background: "var(--brand-gradient)",
                        color: "var(--company-button-text)",
                        textTransform: "none",
                      }}
                    >
                      {otpLoading ? <CircularProgress size={22} color="inherit" /> : "Verify WhatsApp OTP & Proceed →"}
                    </Button>
                    <Stack direction="row" justifyContent="space-between" alignItems="center">
                      <Button
                        size="small"
                        disabled={!canResend || otpLoading}
                        onClick={() => handleResendMobileOtp("WHATSAPP")}
                        sx={{ color: canResend ? "var(--company-primary)" : "var(--text-muted)", fontWeight: 700, textTransform: "none" }}
                      >
                        {canResend ? "Resend WhatsApp OTP" : `Resend in ${resendTimer}s`}
                      </Button>
                    </Stack>
                  </>
                )}
              </Stack>
            )}

            {/* STEP 0 (AADHAAR FLOW): NAME & EMAIL */}
            {activeStep === 0 && verificationMethod !== "PAN" && (
              <Stack spacing={2}>
                <Grid container spacing={1.5}>
                  <Grid size={{ xs: 12, sm: 6 }}>
                    <Typography sx={{ color: "var(--company-text)", fontSize: "12px", fontWeight: 700, mb: 0.5 }}>
                      First Name *
                    </Typography>
                    <TextField
                      fullWidth
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                      placeholder="e.g. Ramesh"
                      slotProps={{
                        input: {
                          sx: {
                            bgcolor: "var(--input-background)",
                            color: "var(--input-text)",
                            borderRadius: "12px",
                            border: "1px solid var(--input-border)",
                            fontSize: "14px",
                            "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                            "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                          },
                        },
                      }}
                    />
                  </Grid>

                  <Grid size={{ xs: 12, sm: 6 }}>
                    <Typography sx={{ color: "var(--company-text)", fontSize: "12px", fontWeight: 700, mb: 0.5 }}>
                      Last Name *
                    </Typography>
                    <TextField
                      fullWidth
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                      placeholder="e.g. Kumar"
                      slotProps={{
                        input: {
                          sx: {
                            bgcolor: "var(--input-background)",
                            color: "var(--input-text)",
                            borderRadius: "12px",
                            border: "1px solid var(--input-border)",
                            fontSize: "14px",
                            "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                            "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                          },
                        },
                      }}
                    />
                  </Grid>
                </Grid>

                <Box>
                  <Typography sx={{ color: "var(--company-text)", fontSize: "12px", fontWeight: 700, mb: 0.5 }}>
                    Email Address (Optional)
                  </Typography>
                  <TextField
                    fullWidth
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="e.g. customer@near4you.store"
                    type="email"
                    slotProps={{
                      input: {
                        sx: {
                          bgcolor: "var(--input-background)",
                          color: "var(--input-text)",
                          borderRadius: "12px",
                          border: "1px solid var(--input-border)",
                          fontSize: "14px",
                          "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                          "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                        },
                      },
                    }}
                  />
                </Box>

                <Button
                  variant="contained"
                  disabled={!isFormValid || otpLoading}
                  onClick={handleSendMobileOtp}
                  endIcon={otpLoading ? <CircularProgress size={16} color="inherit" /> : <ArrowForwardIcon />}
                  sx={{
                    mt: 1,
                    height: 48,
                    borderRadius: "12px",
                    fontWeight: 800,
                    fontSize: "14.5px",
                    background: "var(--brand-gradient)",
                    color: "var(--company-button-text)",
                    textTransform: "none",
                    boxShadow: "0 4px 14px var(--brand-surface)",
                    "&.Mui-disabled": {
                      bgcolor: "var(--company-border)",
                      background: "var(--company-border)",
                      color: "var(--text-muted)",
                    },
                  }}
                >
                  Send Mobile OTP &amp; Proceed →
                </Button>
              </Stack>
            )}

            {/* STEP 1 (AADHAAR FLOW): MOBILE OTP */}
            {activeStep === 1 && verificationMethod !== "PAN" && (
              <Stack spacing={2.5}>
                <Box
                  sx={{
                    p: 2,
                    borderRadius: "14px",
                    bgcolor: "rgba(34, 197, 94, 0.08)",
                    border: "1px solid rgba(34, 197, 94, 0.25)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                  }}
                >
                  <Box>
                    <Typography sx={{ color: "#4ADE80", fontSize: "13.5px", fontWeight: 800, display: "flex", alignItems: "center", gap: 1 }}>
                      <span>📲</span> WhatsApp OTP Active
                    </Typography>
                    <Typography sx={{ color: "rgba(255, 255, 255, 0.75)", fontSize: "12.5px", mt: 0.5 }}>
                      6-digit verification code dispatched to <strong>+91 {mobileNumber}</strong>
                    </Typography>
                  </Box>
                  <Chip
                    label={canResend ? "Code Sent" : `Resend in ${resendTimer}s`}
                    size="small"
                    sx={{
                      bgcolor: canResend ? "rgba(34, 197, 94, 0.2)" : "rgba(255, 255, 255, 0.1)",
                      color: canResend ? "#4ADE80" : "rgba(255, 255, 255, 0.6)",
                      fontWeight: 700,
                      fontSize: "11px",
                    }}
                  />
                </Box>

                {otpError && (
                  <Alert
                    severity="error"
                    sx={{
                      bgcolor: "rgba(239, 68, 68, 0.15)",
                      color: "#FCA5A5",
                      border: "1px solid rgba(239, 68, 68, 0.4)",
                      borderRadius: "12px",
                      fontSize: "13px",
                      fontWeight: 600,
                    }}
                  >
                    {otpError}
                  </Alert>
                )}

                <TextField
                  fullWidth
                  value={otpValue}
                  onChange={(e) => {
                    const val = e.target.value.replace(/\D/g, "").slice(0, 6);
                    setOtpValue(val);
                    if (otpError) setOtpError("");
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && otpValue.length === 6 && !otpLoading) {
                      handleVerifyMobileOtp();
                    }
                  }}
                  placeholder="Enter 6-digit OTP"
                  autoFocus
                  slotProps={{
                    input: {
                      sx: {
                        bgcolor: "var(--input-background)",
                        color: "var(--input-text)",
                        borderRadius: "12px",
                        border: "1px solid var(--input-border)",
                        fontSize: "22px",
                        fontWeight: 900,
                        fontFamily: "monospace",
                        letterSpacing: "0.25em",
                        textAlign: "center",
                        "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                        "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                      },
                    },
                  }}
                />

                <Button
                  variant="contained"
                  disabled={otpValue.length !== 6 || otpLoading}
                  onClick={handleVerifyMobileOtp}
                  sx={{
                    height: 50,
                    borderRadius: "12px",
                    fontWeight: 900,
                    fontSize: "14.5px",
                    background: "var(--brand-gradient)",
                    color: "var(--company-button-text)",
                    textTransform: "none",
                    boxShadow: "0 4px 14px var(--brand-surface)",
                    "&.Mui-disabled": {
                      bgcolor: "var(--company-border)",
                      background: "var(--company-border)",
                      color: "var(--text-muted)",
                    },
                  }}
                >
                  {otpLoading ? (
                    <CircularProgress size={22} sx={{ color: "#FFFFFF" }} />
                  ) : (
                    "Verify WhatsApp OTP & Proceed →"
                  )}
                </Button>

                {/* Resend Actions */}
                <Stack direction="row" spacing={1.5} justifyContent="space-between" alignItems="center" sx={{ pt: 0.5 }}>
                  <Button
                    size="small"
                    disabled={!canResend || otpLoading}
                    onClick={() => handleResendMobileOtp("WHATSAPP")}
                    sx={{
                      color: canResend ? "var(--company-primary)" : "var(--text-muted)",
                      fontSize: "12px",
                      textTransform: "none",
                      fontWeight: 700,
                    }}
                  >
                    {canResend ? "🔄 Resend WhatsApp OTP" : `Resend in ${resendTimer}s`}
                  </Button>

                  <Button
                    size="small"
                    disabled={!canResend || otpLoading}
                    onClick={() => handleResendMobileOtp("SMS")}
                    sx={{
                      color: canResend ? "rgba(255, 255, 255, 0.8)" : "rgba(255, 255, 255, 0.3)",
                      fontSize: "12px",
                      textTransform: "none",
                      fontWeight: 600,
                    }}
                  >
                    Send via SMS instead
                  </Button>
                </Stack>
              </Stack>
            )}

            {/* STEP 2: AADHAAR EKYC */}
            {/* STEP 1 (PAN FLOW) OR STEP 2 (AADHAAR FLOW): IDENTITY VERIFICATION */}
            {activeStep === 1 && verificationMethod === "PAN" && (
              <Stack spacing={2}>
                <Box
                  sx={{
                    p: 1.5,
                    borderRadius: "12px",
                    bgcolor: "var(--brand-surface)",
                    border: "1px solid var(--brand-border)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                  }}
                >
                  <Typography sx={{ color: "var(--company-primary)", fontSize: "12.5px", fontWeight: 700 }}>
                    PAN Card Verification (Cashfree)
                  </Typography>
                  <Typography sx={{ color: "var(--company-primary)", fontSize: "13px", fontWeight: 900, fontFamily: "monospace" }}>
                    Charge: ₹{verificationCharge.toFixed(2)}
                  </Typography>
                </Box>

                {!verificationEnabled && (
                  <Alert severity="warning">
                    Customer identity verification is currently disabled by your company Admin.
                  </Alert>
                )}

                {panError && (
                  <Alert
                    severity="error"
                    sx={{
                      bgcolor: "rgba(239, 68, 68, 0.15)",
                      color: "#FCA5A5",
                      border: "1px solid rgba(239, 68, 68, 0.4)",
                      borderRadius: "12px",
                      fontSize: "13px",
                      fontWeight: 600,
                    }}
                  >
                    {panError}
                  </Alert>
                )}

                <TextField
                  fullWidth
                  value={panNumber}
                  onChange={(e) => {
                    setPanNumber(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 10));
                    if (panError) setPanError("");
                  }}
                  placeholder="Enter 10-Character PAN (e.g. ABCDE1234F)"
                  slotProps={{
                    input: {
                      sx: {
                        bgcolor: "var(--input-background)",
                        color: "var(--input-text)",
                        borderRadius: "12px",
                        border: "1px solid var(--input-border)",
                        fontSize: "15px",
                        fontWeight: 800,
                        fontFamily: "monospace",
                        letterSpacing: "1.5px",
                        "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                        "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                      },
                    },
                  }}
                />

                <Button
                  variant="contained"
                  disabled={!verificationEnabled || panNumber.length !== 10 || panLoading}
                  onClick={handleVerifyPan}
                  sx={{
                    height: 48,
                    borderRadius: "12px",
                    fontWeight: 800,
                    background: "var(--brand-gradient)",
                    color: "var(--company-button-text)",
                    textTransform: "none",
                    "&.Mui-disabled": {
                      bgcolor: "var(--company-border)",
                      background: "var(--company-border)",
                      color: "var(--text-muted)",
                    },
                  }}
                >
                  {panLoading ? "Verifying PAN via Cashfree..." : `Verify PAN (₹${verificationCharge.toFixed(2)}) →`}
                </Button>
              </Stack>
            )}

            {activeStep === 2 && verificationMethod === "PAN" && panProfile && (
              <Stack spacing={2}>
                <Box
                  sx={{
                    p: 2,
                    borderRadius: "12px",
                    bgcolor: "#F0FDF4",
                    border: "1px solid #86EFAC",
                  }}
                >
                  <Typography sx={{ color: "#166534", fontSize: "13px", fontWeight: 800, mb: 0.75 }}>
                    ✓ WhatsApp &amp; Cashfree PAN Verified
                  </Typography>
                  <Grid container spacing={1.5} sx={{ fontSize: "13px" }}>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <Typography sx={{ color: "var(--text-muted)", fontSize: "11px" }}>Verified Name (Cashfree)</Typography>
                      <Typography sx={{ color: "var(--company-text)", fontWeight: 800 }}>{panProfile.registered_name}</Typography>
                    </Grid>
                    <Grid size={{ xs: 6, sm: 3 }}>
                      <Typography sx={{ color: "var(--text-muted)", fontSize: "11px" }}>PAN (Masked)</Typography>
                      <Typography sx={{ color: "var(--company-text)", fontWeight: 700, fontFamily: "monospace" }}>{panProfile.masked_pan}</Typography>
                    </Grid>
                    <Grid size={{ xs: 6, sm: 3 }}>
                      <Typography sx={{ color: "var(--text-muted)", fontSize: "11px" }}>Mobile</Typography>
                      <Typography sx={{ color: "var(--company-text)", fontWeight: 700 }}>+91 {mobileNumber}</Typography>
                    </Grid>
                  </Grid>
                </Box>

                {regError && (
                  <Alert severity="error" sx={{ borderRadius: "12px", fontWeight: 600 }}>
                    {regError}
                  </Alert>
                )}

                <Box>
                  <Typography sx={{ color: "var(--company-text)", fontSize: "12px", fontWeight: 700, mb: 0.5 }}>
                    Email Address (For Registration Confirmation)
                  </Typography>
                  <TextField
                    fullWidth
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      if (regError) setRegError("");
                    }}
                    placeholder="e.g. customer@near4you.store"
                    type="email"
                    slotProps={{
                      input: {
                        sx: {
                          bgcolor: "var(--input-background)",
                          color: "var(--input-text)",
                          borderRadius: "12px",
                          border: "1px solid var(--input-border)",
                          fontSize: "14px",
                          "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                          "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                        },
                      },
                    }}
                  />
                </Box>

                <Button
                  variant="contained"
                  disabled={regSubmitting}
                  onClick={handleCompletePanRegistration}
                  endIcon={regSubmitting ? <CircularProgress size={16} color="inherit" /> : <ArrowForwardIcon />}
                  sx={{
                    height: 48,
                    borderRadius: "12px",
                    fontWeight: 800,
                    fontSize: "14.5px",
                    background: "var(--brand-gradient)",
                    color: "var(--company-button-text)",
                    textTransform: "none",
                  }}
                >
                  {regSubmitting ? "Completing Registration..." : "Complete Registration →"}
                </Button>
              </Stack>
            )}

            {activeStep === 2 && verificationMethod === "AADHAAR" && (
              <Stack spacing={2}>
                <Typography sx={{ color: "var(--text-muted)", fontSize: "13px" }}>
                  Real-time Aadhaar eKYC verification.
                </Typography>

                {aadhaarError && (
                  <Alert
                    severity="error"
                    sx={{
                      bgcolor: "rgba(239, 68, 68, 0.15)",
                      color: "#FCA5A5",
                      border: "1px solid rgba(239, 68, 68, 0.4)",
                      borderRadius: "12px",
                      fontSize: "13px",
                      fontWeight: 600,
                    }}
                  >
                    {aadhaarError}
                  </Alert>
                )}

                <TextField
                  fullWidth
                  value={aadhaarNumber}
                  onChange={(e) => {
                    setAadhaarNumber(e.target.value.replace(/\D/g, "").slice(0, 12));
                    if (aadhaarError) setAadhaarError("");
                  }}
                  placeholder="Enter 12-Digit Aadhaar Number"
                  slotProps={{
                    input: {
                      sx: {
                        bgcolor: "var(--input-background)",
                        color: "var(--input-text)",
                        borderRadius: "12px",
                        border: "1px solid var(--input-border)",
                        fontSize: "15px",
                        fontWeight: 800,
                        fontFamily: "monospace",
                        "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                        "&.Mui-focused": { borderColor: "var(--input-focus-border)" },
                      },
                    },
                  }}
                />

                {!aadhaarOtpSent ? (
                  <Button
                    variant="contained"
                    disabled={aadhaarNumber.length !== 12 || aadhaarLoading}
                    onClick={handleOpenDebitConfirmation}
                    sx={{
                      height: 48,
                      borderRadius: "12px",
                      fontWeight: 800,
                      background: "var(--brand-gradient)",
                      color: "var(--company-button-text)",
                      textTransform: "none",
                      "&.Mui-disabled": {
                        bgcolor: "var(--company-border)",
                        background: "var(--company-border)",
                        color: "var(--text-muted)",
                      },
                    }}
                  >
                    {aadhaarLoading ? "Connecting Cashfree..." : "Generate Aadhaar OTP →"}
                  </Button>
                ) : (
                  <>
                    <TextField
                      fullWidth
                      value={aadhaarOtp}
                      onChange={(e) => {
                        setAadhaarOtp(e.target.value.replace(/\D/g, "").slice(0, 6));
                        if (aadhaarError) setAadhaarError("");
                      }}
                      placeholder="Enter 6-Digit Aadhaar OTP"
                      slotProps={{
                        input: {
                          sx: {
                            bgcolor: "var(--input-background)",
                            color: "var(--input-text)",
                            borderRadius: "12px",
                            border: "1px solid #16A34A",
                            fontSize: "15px",
                            fontWeight: 800,
                            fontFamily: "monospace",
                            "& input::placeholder": { color: "var(--input-placeholder)", opacity: 1 },
                          },
                        },
                      }}
                    />

                    <Button
                      variant="contained"
                      disabled={aadhaarOtp.length !== 6 || aadhaarLoading}
                      onClick={handleVerifyAadhaarOtp}
                      sx={{
                        height: 48,
                        borderRadius: "12px",
                        fontWeight: 800,
                        background: "var(--brand-gradient)",
                        color: "var(--company-button-text)",
                        textTransform: "none",
                        "&.Mui-disabled": {
                          bgcolor: "var(--company-border)",
                          background: "var(--company-border)",
                          color: "var(--text-muted)",
                        },
                      }}
                    >
                      {aadhaarLoading ? "Verifying with UIDAI..." : "Verify Aadhaar OTP →"}
                    </Button>
                  </>
                )}
              </Stack>
            )}

            {/* STEP 3: VERIFIED PROFILE & DIGITAL IDENTITY CARD */}
            {activeStep === 3 && (
              <Stack spacing={2.5} sx={{ textAlign: "center", py: 1 }}>
                {/* Subtle Success Badge */}
                <motion.div
                  initial={{ scale: 0.85, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  transition={{ duration: 0.35 }}
                >
                  <Box
                    sx={{
                      width: 64,
                      height: 64,
                      borderRadius: "50%",
                      bgcolor: "#DCFCE7",
                      border: "2px solid #16A34A",
                      color: "#16A34A",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      mx: "auto",
                    }}
                  >
                    <CheckCircleIcon sx={{ fontSize: 38 }} />
                  </Box>
                </motion.div>

                <Box>
                  <Typography sx={{ fontWeight: 900, fontSize: "20px", color: "#166534" }}>
                    {panProfile ? "Customer Registered & PAN Verified ✓" : "Aadhaar eKYC Verified Successfully ✓"}
                  </Typography>
                  <Typography sx={{ color: "var(--text-muted)", fontSize: "13px", mt: 0.5 }}>
                    Registration Reference:{" "}
                    <strong style={{ color: "var(--company-primary)" }}>
                      {createdCustomer?.customer_number || createdCustomer?.id || `CUST-${mobileNumber}`}
                    </strong>
                  </Typography>
                </Box>

                {/* Digital Customer Identity Card (shown ONLY after backend confirms registration) */}
                {createdCustomer && (
                  <CustomerIdentityCard
                    customerName={
                      createdCustomer.full_name ||
                      panProfile?.registered_name ||
                      aadhaarProfile?.full_name ||
                      "Verified Customer"
                    }
                    customerNumber={createdCustomer.customer_number || createdCustomer.id || `CUST-${mobileNumber}`}
                    maskedMobile={createdCustomer.masked_mobile || `XXXXXX${mobileNumber.slice(-4)}`}
                    registrationDate={createdCustomer.registration_date}
                    verificationMethod={panProfile ? "PAN" : "AADHAAR"}
                    verificationStatus="VERIFIED"
                    qrToken={createdCustomer.qr_token || panProfile?.qr_token || aadhaarProfile?.qr_token}
                  />
                )}

                {/* Rich Aadhaar Customer Card with Photo */}
                <Box
                  sx={{
                    p: 2.5,
                    borderRadius: "16px",
                    bgcolor: "#FFFFFF",
                    border: "1px solid rgba(245, 158, 11, 0.35)",
                    textAlign: "left",
                    boxShadow: "0 10px 30px rgba(41, 35, 41, 0.06)",
                  }}
                >
                  <Stack direction="row" spacing={2} alignItems="center">
                    {aadhaarProfile?.photo_url || aadhaarProfile?.photo_avatar ? (
                      <Avatar
                        src={aadhaarProfile.photo_url || aadhaarProfile.photo_avatar}
                        alt="Customer Aadhaar Photo"
                        sx={{
                          width: 72,
                          height: 72,
                          border: "2px solid #F59E0B",
                          boxShadow: "0 0 16px rgba(245, 158, 11, 0.3)",
                        }}
                      />
                    ) : (
                      <Avatar
                        sx={{
                          width: 72,
                          height: 72,
                          bgcolor: "rgba(245, 158, 11, 0.2)",
                          color: "#FDE68A",
                          border: "2px solid #F59E0B",
                          fontWeight: 900,
                          fontSize: "26px",
                        }}
                      >
                        {(aadhaarProfile?.full_name || firstName || "C").charAt(0).toUpperCase()}
                      </Avatar>
                    )}

                    <Box sx={{ flex: 1, minWidth: 0 }}>
                      <Typography sx={{ fontWeight: 900, fontSize: "17px", color: "var(--company-text)", lineHeight: 1.3 }}>
                        {panProfile?.registered_name || aadhaarProfile?.full_name || `${firstName} ${lastName}`.trim() || "Verified Customer"}
                      </Typography>
                      <Typography sx={{ color: "var(--company-primary)", fontSize: "13px", fontWeight: 700, mt: 0.5 }}>
                        {panProfile
                          ? `PAN: ${panProfile.masked_pan}`
                          : `Aadhaar: ${aadhaarProfile?.masked_aadhaar || `XXXX-XXXX-${aadhaarNumber.slice(-4)}`}`}
                      </Typography>
                      <Typography sx={{ color: "#16A34A", fontSize: "12px", fontWeight: 700, mt: 0.25, display: "flex", alignItems: "center", gap: 0.5 }}>
                        <span>✓</span> {panProfile ? "Cashfree PAN Verified & Encrypted" : "UIDAI Officially Verified & Encrypted"}
                      </Typography>
                    </Box>
                  </Stack>

                  <Divider sx={{ borderColor: "rgba(255, 255, 255, 0.1)", my: 2 }} />

                  {/* Demographic & Address Details Grid */}
                  <Typography sx={{ color: "#FDE68A", fontSize: "11.5px", fontWeight: 800, textTransform: "uppercase", mb: 1 }}>
                    Demographic &amp; Address Details
                  </Typography>

                  <Grid container spacing={1.5} sx={{ fontSize: "12.5px" }}>
                    <Grid size={{ xs: 6 }}>
                      <Typography sx={{ color: "rgba(255, 255, 255, 0.5)", fontSize: "11px" }}>Mobile Number</Typography>
                      <Typography sx={{ fontWeight: 700, color: "#FFF" }}>+91 {mobileNumber}</Typography>
                    </Grid>
                    <Grid size={{ xs: 6 }}>
                      <Typography sx={{ color: "rgba(255, 255, 255, 0.5)", fontSize: "11px" }}>Customer ID</Typography>
                      <Typography sx={{ fontWeight: 700, color: "#FDE68A" }}>
                        {createdCustomer?.customer_number || createdCustomer?.id || `CUST-${mobileNumber}`}
                      </Typography>
                    </Grid>
                    {aadhaarProfile?.dob && (
                      <Grid size={{ xs: 6 }}>
                        <Typography sx={{ color: "rgba(255, 255, 255, 0.5)", fontSize: "11px" }}>Date of Birth</Typography>
                        <Typography sx={{ fontWeight: 700, color: "#FFF" }}>{aadhaarProfile.dob}</Typography>
                      </Grid>
                    )}
                    {aadhaarProfile?.gender && (
                      <Grid size={{ xs: 6 }}>
                        <Typography sx={{ color: "rgba(255, 255, 255, 0.5)", fontSize: "11px" }}>Gender</Typography>
                        <Typography sx={{ fontWeight: 700, color: "#FFF" }}>{aadhaarProfile.gender}</Typography>
                      </Grid>
                    )}
                    {aadhaarProfile?.care_of && (
                      <Grid size={{ xs: 12 }}>
                        <Typography sx={{ color: "rgba(255, 255, 255, 0.5)", fontSize: "11px" }}>Care Of</Typography>
                        <Typography sx={{ fontWeight: 700, color: "#FFF" }}>{aadhaarProfile.care_of}</Typography>
                      </Grid>
                    )}
                    {(aadhaarProfile?.full_address || aadhaarProfile?.address) && (
                      <Grid size={{ xs: 12 }}>
                        <Typography sx={{ color: "rgba(255, 255, 255, 0.5)", fontSize: "11px" }}>Registered Address</Typography>
                        <Typography sx={{ fontWeight: 600, color: "rgba(255, 255, 255, 0.9)", lineHeight: 1.4 }}>
                          {typeof aadhaarProfile.full_address === "string" ? aadhaarProfile.full_address : typeof aadhaarProfile.address === "string" ? aadhaarProfile.address : `${aadhaarProfile.locality || ""}, ${aadhaarProfile.district || ""}, ${aadhaarProfile.state || ""} - ${aadhaarProfile.pincode || ""}`}
                        </Typography>
                      </Grid>
                    )}
                  </Grid>
                </Box>

                {/* Action Buttons */}
                <Stack spacing={1.5} sx={{ pt: 1 }}>
                  <Button
                    variant="contained"
                    onClick={() => handleCompleteAndReturn(createdCustomer || aadhaarProfile)}
                    sx={{
                      height: 52,
                      borderRadius: "14px",
                      fontWeight: 900,
                      fontSize: "15px",
                      background: "linear-gradient(135deg, #FEF08A 0%, #F59E0B 50%, #D97706 100%)",
                      color: "#FFFFFF",
                      textTransform: "none",
                      boxShadow: "0 8px 24px rgba(245, 158, 11, 0.4)",
                    }}
                  >
                    Go to Move to Bank (DMT) →
                  </Button>

                  <Button
                    variant="outlined"
                    onClick={() => router.push("/retailer/customers")}
                    sx={{
                      height: 48,
                      borderRadius: "14px",
                      borderColor: "#E8E2E5",
                      color: "rgba(255, 255, 255, 0.8)",
                      textTransform: "none",
                      fontWeight: 700,
                      "&:hover": { borderColor: "rgba(255, 255, 255, 0.4)", bgcolor: "rgba(255, 255, 255, 0.05)" },
                    }}
                  >
                    View Customers Master List
                  </Button>
                </Stack>
              </Stack>
            )}
          </Paper>
        )}

        {/* ── AADHAAR WALLET DEBIT CONFIRMATION MODAL (ENTERPRISE FINTECH GLASSMORPHISM) ── */}
        <Dialog
          open={showDebitConfirmModal}
          onClose={() => !aadhaarLoading && setShowDebitConfirmModal(false)}
          slotProps={{
            backdrop: {
              sx: {
                bgcolor: "rgba(2, 6, 15, 0.88)",
                backdropFilter: "blur(16px)",
              },
            },
            paper: {
              sx: {
                bgcolor: "#FFFFFF !important",
                backgroundColor: "#FFFFFF !important",
                backgroundImage: "linear-gradient(180deg, #FAF8F9 0%, #FFFFFF 100%) !important",
                backdropFilter: "blur(24px)",
                borderRadius: { xs: "22px", sm: "26px" },
                border: "1px solid rgba(245, 158, 11, 0.35) !important",
                boxShadow: "0 28px 75px rgba(0, 0, 0, 0.95), 0 0 35px rgba(245, 158, 11, 0.15)",
                color: "#FFFFFF !important",
                maxWidth: 440,
                width: "100%",
                p: 0,
                position: "relative",
                overflow: "hidden",
              },
            },
          }}
          PaperProps={{
            sx: {
              bgcolor: "#FFFFFF !important",
              backgroundColor: "#FFFFFF !important",
              backgroundImage: "linear-gradient(180deg, #FAF8F9 0%, #FFFFFF 100%) !important",
              borderRadius: { xs: "22px", sm: "26px" },
              border: "1px solid rgba(245, 158, 11, 0.35) !important",
              color: "#FFFFFF !important",
              maxWidth: 440,
              width: "100%",
              p: 0,
              position: "relative",
              overflow: "hidden",
            },
          }}
        >
          {/* Inner Full Dark Container */}
          <Box sx={{ bgcolor: "#FFFFFF", color: "#FFFFFF", p: { xs: 2.5, sm: 3 }, width: "100%", position: "relative" }}>
            {/* Subtle Top Gold Highlight Glow Line */}
            <Box
              sx={{
                position: "absolute",
                top: 0,
                left: "15%",
                right: "15%",
                height: "2px",
                background: "linear-gradient(90deg, transparent 0%, #F59E0B 50%, transparent 100%)",
                opacity: 0.8,
              }}
            />

            <Stack spacing={2.25}>
              {/* Header: Icon, Title, Subtitle, and Security Indicator */}
              <Stack direction="row" alignItems="flex-start" justifyContent="space-between" spacing={1.5}>
                <Stack direction="row" alignItems="center" spacing={1.75}>
                  <Box
                    sx={{
                      width: 48,
                      height: 48,
                      borderRadius: "14px",
                      bgcolor: "rgba(245, 158, 11, 0.15)",
                      border: "1.5px solid rgba(245, 158, 11, 0.4)",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      flexShrink: 0,
                      boxShadow: "0 0 16px rgba(245, 158, 11, 0.2)",
                    }}
                  >
                    <ShieldIcon sx={{ fontSize: 26, color: "#A20A3A" }} />
                  </Box>
                  <Box>
                    <Typography
                      sx={{
                        fontWeight: 900,
                        fontSize: { xs: "17.5px", sm: "19px" },
                        background: "linear-gradient(135deg, #FEF08A 0%, #FBBF24 50%, #F59E0B 100%)",
                        WebkitBackgroundClip: "text",
                        WebkitTextFillColor: "transparent",
                        letterSpacing: "-0.3px",
                        lineHeight: 1.25,
                        textShadow: "0 0 16px rgba(245, 158, 11, 0.25)",
                      }}
                    >
                      Confirm Aadhaar Verification
                    </Typography>
                    <Typography
                      sx={{
                        color: "rgba(255, 255, 255, 0.7)",
                        fontSize: "12.5px",
                        fontWeight: 500,
                        mt: 0.35,
                      }}
                    >
                      UIDAI Offline eKYC via Cashfree
                    </Typography>
                  </Box>
                </Stack>

                {/* UIDAI COMPLIANT Security Badge */}
                <Box
                  sx={{
                    display: { xs: "none", sm: "flex" },
                    alignItems: "center",
                    gap: 0.75,
                    bgcolor: "rgba(34, 197, 94, 0.15)",
                    border: "1px solid rgba(74, 222, 128, 0.4)",
                    borderRadius: "20px",
                    px: 1.25,
                    py: 0.45,
                  }}
                >
                  <Box
                    sx={{
                      width: 6,
                      height: 6,
                      borderRadius: "50%",
                      bgcolor: "#22C55E",
                    }}
                  />
                  <Typography
                    sx={{
                      fontSize: "10px",
                      fontWeight: 800,
                      color: "#4ADE80",
                      letterSpacing: "0.05em",
                    }}
                  >
                    UIDAI COMPLIANT
                  </Typography>
                </Box>
              </Stack>

              {/* Fee Breakdown Card (Glassmorphism Financial Summary Card) */}
              <Box
                sx={{
                  bgcolor: "rgba(11, 17, 32, 0.85)",
                  backdropFilter: "blur(16px)",
                  border: "1px solid rgba(245, 158, 11, 0.25)",
                  borderRadius: "16px",
                  p: 2.25,
                  boxShadow: "0 8px 24px rgba(0, 0, 0, 0.4)",
                }}
              >
                <Typography
                  sx={{
                    color: "#625B60",
                    fontSize: "11px",
                    fontWeight: 800,
                    textTransform: "uppercase",
                    letterSpacing: "0.08em",
                    mb: 1.75,
                  }}
                >
                  VERIFICATION FEE
                </Typography>

                <Stack spacing={1.5}>
                  {/* eKYC Service Fee */}
                  <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Typography sx={{ color: "#292329", fontSize: "13.5px", fontWeight: 500 }}>
                      eKYC Service Fee
                    </Typography>
                    <Typography
                      sx={{
                        fontWeight: 800,
                        fontSize: "14.5px",
                        color: "#FDE68A",
                        fontFamily: "var(--font-geist-mono), monospace",
                      }}
                    >
                      ₹{chargePreview.service_charge.toFixed(2)}
                    </Typography>
                  </Stack>

                  {/* GST Rate & Amount */}
                  <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Typography sx={{ color: "#292329", fontSize: "13.5px", fontWeight: 500 }}>
                      GST ({Math.round(chargePreview.tax_rate * 100)}%)
                    </Typography>
                    <Typography
                      sx={{
                        fontWeight: 800,
                        fontSize: "14.5px",
                        color: "#FDE68A",
                        fontFamily: "var(--font-geist-mono), monospace",
                      }}
                    >
                      ₹{(chargePreview.cgst + chargePreview.sgst).toFixed(2)}
                    </Typography>
                  </Stack>

                  <Divider sx={{ borderColor: "#E8E2E5", my: 0.5 }} />

                  {/* Total Wallet Debit */}
                  <Box
                    sx={{
                      p: 1.5,
                      borderRadius: "12px",
                      bgcolor: "rgba(245, 158, 11, 0.1)",
                      border: "1px solid rgba(245, 158, 11, 0.3)",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                    }}
                  >
                    <Typography sx={{ color: "#FFFFFF", fontSize: "14px", fontWeight: 800, letterSpacing: "0.02em" }}>
                      Total Wallet Debit
                    </Typography>
                    <Typography
                      sx={{
                        fontWeight: 900,
                        fontSize: { xs: "20px", sm: "22px" },
                        fontFamily: "var(--font-geist-mono), monospace",
                        background: "linear-gradient(135deg, #FEF08A 0%, #FBBF24 50%, #F59E0B 100%)",
                        WebkitBackgroundClip: "text",
                        WebkitTextFillColor: "transparent",
                        letterSpacing: "-0.3px",
                      }}
                    >
                      ₹{chargePreview.total_amount.toFixed(2)}
                    </Typography>
                  </Box>
                </Stack>
              </Box>

              {/* Available Wallet Balance Indicator Card */}
              <Box
                sx={{
                  p: 1.75,
                  borderRadius: "14px",
                  bgcolor: "rgba(11, 17, 32, 0.85)",
                  backdropFilter: "blur(16px)",
                  border: "1px solid rgba(255, 255, 255, 0.12)",
                  boxShadow: "0 8px 24px rgba(0, 0, 0, 0.4)",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <Stack direction="row" spacing={1.25} alignItems="center">
                  <AccountBalanceWalletIcon sx={{ fontSize: 20, color: "#625B60" }} />
                  <Typography
                    sx={{
                      color: "#625B60",
                      fontSize: "12px",
                      fontWeight: 700,
                      textTransform: "uppercase",
                      letterSpacing: "0.05em",
                    }}
                  >
                    AVAILABLE WALLET BALANCE
                  </Typography>
                </Stack>
                <Typography
                  sx={{
                    color: (wallet?.mainBalance ?? 0) < chargePreview.total_amount ? "#F87171" : "#4ADE80",
                    fontSize: { xs: "15px", sm: "16px" },
                    fontWeight: 900,
                    fontFamily: "var(--font-geist-mono), monospace",
                  }}
                >
                  ₹{mainBalanceFormatted}
                </Typography>
              </Box>

              {/* Low Balance Warning Banner with Direct Top Up Action */}
              {(wallet?.mainBalance ?? 0) < chargePreview.total_amount && (
                <Box
                  sx={{
                    p: 1.5,
                    borderRadius: "12px",
                    bgcolor: "rgba(239, 68, 68, 0.15)",
                    border: "1px solid rgba(239, 68, 68, 0.4)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 1.5,
                  }}
                >
                  <Typography sx={{ color: "#FCA5A5", fontSize: "12.5px", fontWeight: 700, lineHeight: 1.4 }}>
                    Low Balance: ₹{(chargePreview.total_amount - (wallet?.mainBalance ?? 0)).toFixed(2)} more needed for verification.
                  </Typography>
                  <Button
                    size="small"
                    variant="contained"
                    onClick={() => router.push("/retailer/topup-request")}
                    sx={{
                      fontSize: "11px",
                      fontWeight: 800,
                      height: 28,
                      borderRadius: "8px",
                      bgcolor: "#EF4444",
                      color: "#FFFFFF",
                      textTransform: "none",
                      whiteSpace: "nowrap",
                      "&:hover": { bgcolor: "#DC2626" },
                    }}
                  >
                    Top Up →
                  </Button>
                </Box>
              )}

              {/* Redesigned Dark Important Information Card */}
              <Box
                sx={{
                  p: 1.75,
                  borderRadius: "14px",
                  bgcolor: "rgba(11, 17, 32, 0.85)",
                  backdropFilter: "blur(16px)",
                  border: "1px solid rgba(245, 158, 11, 0.25)",
                  display: "flex",
                  gap: 1.5,
                  alignItems: "flex-start",
                }}
              >
                <InfoOutlinedIcon sx={{ fontSize: 20, color: "#F59E0B", mt: 0.2, flexShrink: 0 }} />
                <Typography sx={{ color: "#FFFFFF", fontSize: "12.5px", lineHeight: 1.6, fontWeight: 500 }}>
                  Verification charge of{" "}
                  <strong style={{ color: "#FDE68A", fontWeight: 800 }}>
                    ₹{chargePreview.total_amount.toFixed(2)}
                  </strong>{" "}
                  will be debited from your retailer main wallet upon OTP dispatch.
                  <Box component="span" sx={{ display: "block", color: "#4ADE80", fontWeight: 700, mt: 0.5 }}>
                    ✓ Auto-refund is guaranteed if verification fails.
                  </Box>
                </Typography>
              </Box>

              {/* Two-Button Footer (Clear Contrast & Strong Readability) */}
              <Stack direction="row" spacing={1.5} sx={{ pt: 0.5 }}>
                <Button
                  variant="outlined"
                  fullWidth
                  disabled={aadhaarLoading}
                  onClick={() => setShowDebitConfirmModal(false)}
                  sx={{
                    height: 48,
                    borderRadius: "12px",
                    borderColor: "rgba(255, 255, 255, 0.25)",
                    bgcolor: "rgba(255, 255, 255, 0.06)",
                    color: "#FFFFFF !important",
                    textTransform: "none",
                    fontWeight: 700,
                    fontSize: "14px",
                    letterSpacing: "-0.2px",
                    transition: "all 0.2s ease-in-out",
                    "&:hover": {
                      borderColor: "rgba(255, 255, 255, 0.5)",
                      bgcolor: "rgba(255, 255, 255, 0.12)",
                      color: "#FFFFFF !important",
                    },
                  }}
                >
                  Cancel
                </Button>

                <Button
                  variant="contained"
                  fullWidth
                  disabled={aadhaarLoading}
                  onClick={handleConfirmAndSendAadhaarOtp}
                  sx={{
                    height: 48,
                    borderRadius: "12px",
                    fontWeight: 900,
                    fontSize: "14px",
                    letterSpacing: "-0.2px",
                    background: (wallet?.mainBalance ?? 0) < chargePreview.total_amount
                      ? "linear-gradient(135deg, #EF4444 0%, #DC2626 100%)"
                      : "linear-gradient(135deg, #FEF08A 0%, #F59E0B 50%, #D97706 100%)",
                    color: (wallet?.mainBalance ?? 0) < chargePreview.total_amount ? "#FFFFFF !important" : "#FFFFFF !important",
                    textTransform: "none",
                    boxShadow: (wallet?.mainBalance ?? 0) < chargePreview.total_amount
                      ? "0 4px 14px rgba(239, 68, 68, 0.3)"
                      : "0 6px 20px rgba(245, 158, 11, 0.4)",
                    transition: "all 0.2s ease-in-out",
                    "&:hover": {
                      background: (wallet?.mainBalance ?? 0) < chargePreview.total_amount
                        ? "linear-gradient(135deg, #F87171 0%, #B91C1C 100%)"
                        : "linear-gradient(135deg, #FEF08A 0%, #FBBF24 50%, #B45309 100%)",
                      boxShadow: (wallet?.mainBalance ?? 0) < chargePreview.total_amount
                        ? "0 6px 20px rgba(239, 68, 68, 0.4)"
                        : "0 8px 26px rgba(245, 158, 11, 0.55)",
                    },
                  }}
                >
                  {aadhaarLoading ? (
                    <CircularProgress size={20} sx={{ color: (wallet?.mainBalance ?? 0) < chargePreview.total_amount ? "#FFF" : "#FFFFFF" }} />
                  ) : (
                    `Confirm & Debit ₹${chargePreview.total_amount.toFixed(2)}`
                  )}
                </Button>
              </Stack>
            </Stack>
          </Box>
        </Dialog>
      </Box>

      {/* ── 5. FIXED MOBILE BOTTOM NAVIGATION WITH FLOATING (+) BUTTON ── */}
      <Box sx={{ display: { xs: "block", md: "none" } }}>
        <MobileBottomNav />
      </Box>
    </Box>
  );
}
