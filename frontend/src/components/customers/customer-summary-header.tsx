import React from "react";
import { Paper, Stack, Box, Avatar, Typography } from "@mui/material";
import VerifiedUserIcon from "@mui/icons-material/VerifiedUser";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import GppBadIcon from "@mui/icons-material/GppBad";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import PhoneIphoneIcon from "@mui/icons-material/PhoneIphone";
import BadgeOutlinedIcon from "@mui/icons-material/BadgeOutlined";
import EditOutlinedIcon from "@mui/icons-material/EditOutlined";
import PersonOutlineOutlinedIcon from "@mui/icons-material/PersonOutlineOutlined";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";
import { formatShortCustomerId } from "@/lib/utils";
import {
  TooltipIconButton,
  TooltipStatusIcon,
} from "@/components/ui/icon-tooltip-button";

export interface CustomerSummaryHeaderProps {
  customer: {
    name?: string;
    fullName?: string;
    full_name?: string;
    mobile?: string;
    mobile_number?: string;
    email?: string;
    customerCode?: string;
    publicId?: string;
    public_id?: string;
    id?: string;
    kycStatus?: string;
    kyc_status?: string;
    kyc_verification_status?: string;
    verification_method?: string | null;
    pan_verified?: boolean;
    aadhaar_verified?: boolean;
    photoUrl?: string;
    photo_url?: string;
    isVerified?: boolean;
    beneficiaries?: any[];
  } | null;
  beneficiaries?: any[];
  onEditCustomer?: () => void;
  onViewCustomerProfile?: () => void;
  onChangeCustomer?: () => void;
  darkTheme?: boolean;
}

export const CustomerSummaryHeader: React.FC<CustomerSummaryHeaderProps> = ({
  customer: propsCustomer,
  beneficiaries: propsBeneficiaries,
  onEditCustomer,
  onViewCustomerProfile,
  onChangeCustomer,
  darkTheme = false,
}) => {
  const storeCustomer = useTransactionMemoryStore((state) => state.selectedCustomer);
  const customer = propsCustomer || storeCustomer;

  const name = customer?.name || customer?.fullName || customer?.full_name || "Active Customer";
  const rawMobile = String(customer?.mobile || customer?.mobile_number || "").trim();
  const formattedMobile = rawMobile
    ? rawMobile.startsWith("+")
      ? rawMobile
      : `+91 ${rawMobile}`
    : "Not available";
  const rawCode = customer?.customerCode || customer?.publicId || customer?.public_id || customer?.id;
  const customerCode = formatShortCustomerId(rawCode) || "N/A";
  const email = customer?.email ? String(customer.email).trim() : "";

  const kycStatus = String(
    customer?.kyc_verification_status || customer?.kycStatus || customer?.kyc_status || "PENDING"
  ).toUpperCase();
  const isKycVerified = kycStatus === "VERIFIED" || kycStatus === "APPROVED";
  const isKycFailed = kycStatus === "FAILED" || kycStatus === "REJECTED";
  const method = customer?.verification_method
    ? String(customer.verification_method).toUpperCase()
    : customer?.pan_verified
      ? "PAN"
      : customer?.aadhaar_verified
        ? "Aadhaar"
        : "";

  const kycTooltip = isKycVerified
    ? `KYC Verified${method ? ` (${method})` : ""}`
    : isKycFailed
      ? `KYC Verification Failed`
      : `KYC Pending Verification`;

  const linkedBeneficiaries = Array.isArray(propsBeneficiaries)
    ? propsBeneficiaries
    : Array.isArray(customer?.beneficiaries)
      ? customer.beneficiaries
      : [];

  let verifiedBanks = 0;
  let failedBanks = 0;
  let pendingBanks = 0;
  for (const b of linkedBeneficiaries) {
    const st = String(b?.verificationStatus || b?.verification_status || "").toUpperCase();
    if (st === "VERIFIED" || (st === "" && b?.isVerified === true) || b?.is_verified === true) {
      verifiedBanks += 1;
    } else if (st === "FAILED" || st === "REJECTED") {
      failedBanks += 1;
    } else {
      pendingBanks += 1;
    }
  }

  const bankState: "VERIFIED" | "FAILED" | "PENDING" =
    verifiedBanks > 0
      ? "VERIFIED"
      : failedBanks > 0
        ? "FAILED"
        : pendingBanks > 0
          ? "PENDING"
          : customer?.isVerified === false
            ? "PENDING"
            : "PENDING";

  const bankTooltip =
    linkedBeneficiaries.length === 0
      ? "Bank Verification: No linked accounts yet"
      : bankState === "VERIFIED"
        ? `Bank Accounts: ${verifiedBanks} of ${linkedBeneficiaries.length} verified`
        : bankState === "FAILED"
          ? `Bank Accounts: ${failedBanks} verification failed`
          : `Bank Accounts: ${pendingBanks} verification pending`;

  const photoUrl = customer?.photoUrl || customer?.photo_url;
  const customerDetailsTooltip = email ? `${name} · ${email}` : `Customer: ${name}`;

  const kycColors = isKycVerified
    ? { bg: "#DCFCE7", border: "#86EFAC", color: "#16A34A" }
    : isKycFailed
      ? { bg: "#FEE2E2", border: "#FECACA", color: "#DC2626" }
      : { bg: "#FEF3C7", border: "#FDE68A", color: "#B45309" };

  const bankColors =
    bankState === "VERIFIED"
      ? { bg: "#F0FDF4", border: "#BBF7D0", color: "#16A34A" }
      : bankState === "FAILED"
        ? { bg: "#FEF2F2", border: "#FECACA", color: "#DC2626" }
        : { bg: "#FFFBEB", border: "#FDE68A", color: "#B45309" };

  return (
    <Paper
      elevation={0}
      data-testid="customer-summary-header"
      sx={{
        py: 0.9,
        px: { xs: 1.25, sm: 1.75 },
        mb: 1.5,
        borderRadius: "14px",
        bgcolor: darkTheme ? "rgba(11, 15, 25, 0.88)" : "var(--brand-surface, #FAF8F9)",
        border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.2))",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        flexWrap: { xs: "wrap", md: "nowrap" },
        gap: { xs: 0.85, md: 1 },
        width: "100%",
        maxWidth: "100%",
        boxSizing: "border-box",
        boxShadow: darkTheme
          ? "0 6px 22px rgba(0, 0, 0, 0.4)"
          : "0 2px 8px rgba(15, 23, 42, 0.04)",
      }}
    >
      {/* ── LEFT CLUSTER: CUSTOMER DETAILS, VERIFICATION & VISIBLE IDENTIFIERS ── */}
      <Stack
        direction="row"
        sx={{
          alignItems: "center",
          flexWrap: { xs: "wrap", md: "nowrap" },
          gap: { xs: 0.65, sm: 0.85, md: 1 },
          minWidth: 0,
          flex: "1 1 auto",
        }}
      >
        {/* 1. Customer Profile Icon + Full Name (Always Visible) */}
        <Stack direction="row" spacing={0.85} sx={{ alignItems: "center", minWidth: 0, flexShrink: 1 }}>
          <TooltipIconButton
            tooltip={customerDetailsTooltip}
            ariaLabel="View Profile"
            testId="header-icon-customer-details"
            onClick={onViewCustomerProfile}
            sx={{
              p: 0,
              width: 34,
              height: 34,
              flexShrink: 0,
              borderRadius: "999px",
              background: "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))",
              border: "2px solid #FFFFFF",
              boxShadow: "0 2px 6px rgba(162, 10, 58, 0.22)",
              "&:hover": {
                transform: "scale(1.05)",
                filter: "brightness(1.06)",
              },
            }}
          >
            {photoUrl ? (
              <Avatar src={photoUrl} alt="" sx={{ width: 30, height: 30 }} />
            ) : (
              <PersonOutlineOutlinedIcon sx={{ fontSize: 18, color: "#FFFFFF" }} />
            )}
          </TooltipIconButton>

          <Typography
            data-testid="header-customer-name"
            noWrap
            sx={{
              fontSize: { xs: "13px", sm: "13.5px", lg: "14px" },
              fontWeight: 800,
              color: darkTheme ? "#F8FAFC" : "#1E293B",
              letterSpacing: "-0.01em",
              maxWidth: { xs: "175px", sm: "220px", md: "230px", xl: "300px" },
              overflow: "hidden",
              textOverflow: "ellipsis",
            }}
            title={name}
          >
            {name}
          </Typography>
        </Stack>

        {/* 2. KYC Verification Status Icon */}
        <TooltipStatusIcon
          tooltip={kycTooltip}
          ariaLabel={`KYC Status: ${kycStatus}`}
          testId="header-icon-kyc"
          sx={{
            width: 30,
            height: 30,
            bgcolor: kycColors.bg,
            border: `1px solid ${kycColors.border}`,
          }}
        >
          {isKycVerified ? (
            <VerifiedUserIcon sx={{ fontSize: 16, color: kycColors.color }} />
          ) : isKycFailed ? (
            <GppBadIcon sx={{ fontSize: 16, color: kycColors.color }} />
          ) : (
            <WarningAmberIcon sx={{ fontSize: 16, color: kycColors.color }} />
          )}
        </TooltipStatusIcon>

        {/* 3. Bank Account Verification Status Icon */}
        <TooltipStatusIcon
          tooltip={bankTooltip}
          ariaLabel={bankTooltip}
          testId="header-icon-bank-status"
          sx={{
            width: 30,
            height: 30,
            bgcolor: bankColors.bg,
            border: `1px solid ${bankColors.border}`,
          }}
        >
          <AccountBalanceIcon sx={{ fontSize: 15, color: bankColors.color }} />
        </TooltipStatusIcon>

        {/* 4. Registered Mobile Phone Icon + Visible Mobile Number */}
        <Stack
          direction="row"
          spacing={0.65}
          sx={{
            alignItems: "center",
            px: 1,
            py: 0.3,
            borderRadius: "999px",
            bgcolor: darkTheme ? "rgba(255,255,255,0.06)" : "#FFFFFF",
            border: darkTheme
              ? "1px solid rgba(255,255,255,0.16)"
              : "1px solid rgba(162, 10, 58, 0.18)",
          }}
        >
          <TooltipStatusIcon
            tooltip={`Mobile: ${formattedMobile}`}
            ariaLabel={`Registered Mobile: ${formattedMobile}`}
            testId="header-icon-mobile"
            sx={{
              width: 24,
              height: 24,
              bgcolor: darkTheme ? "rgba(255,255,255,0.08)" : "#FAF8F9",
              border: darkTheme
                ? "1px solid rgba(255,255,255,0.16)"
                : "1px solid rgba(162, 10, 58, 0.14)",
            }}
          >
            <PhoneIphoneIcon
              sx={{
                fontSize: 14,
                color: darkTheme ? "#FDE68A" : "var(--brand-primary, #A20A3A)",
              }}
            />
          </TooltipStatusIcon>
          <Typography
            data-testid="header-customer-mobile"
            noWrap
            sx={{
              fontSize: { xs: "11.5px", sm: "12.5px" },
              fontWeight: 700,
              color: darkTheme ? "#E2E8F0" : "#334155",
              fontVariantNumeric: "tabular-nums",
            }}
          >
            {formattedMobile}
          </Typography>
        </Stack>

        {/* 5. Customer ID Icon + Visible Customer ID */}
        <Stack
          direction="row"
          spacing={0.65}
          sx={{
            alignItems: "center",
            px: 1,
            py: 0.3,
            borderRadius: "999px",
            bgcolor: darkTheme ? "rgba(255,255,255,0.06)" : "#FFFFFF",
            border: darkTheme
              ? "1px solid rgba(255,255,255,0.16)"
              : "1px solid rgba(255, 153, 51, 0.38)",
          }}
        >
          <TooltipStatusIcon
            tooltip={`Customer ID: ${customerCode}`}
            ariaLabel={`Customer ID: ${customerCode}`}
            testId="header-icon-customer-id"
            sx={{
              width: 24,
              height: 24,
              bgcolor: darkTheme ? "rgba(255,255,255,0.08)" : "#FFF7ED",
              border: darkTheme
                ? "1px solid rgba(255,255,255,0.16)"
                : "1px solid rgba(255, 153, 51, 0.36)",
            }}
          >
            <BadgeOutlinedIcon
              sx={{
                fontSize: 14,
                color: darkTheme ? "#FDBA74" : "#B45309",
              }}
            />
          </TooltipStatusIcon>
          <Typography
            data-testid="header-customer-id"
            noWrap
            sx={{
              fontSize: { xs: "11.5px", sm: "12.5px" },
              fontWeight: 800,
              color: darkTheme ? "#FDBA74" : "var(--brand-primary, #A20A3A)",
              fontVariantNumeric: "tabular-nums",
            }}
          >
            {customerCode}
          </Typography>
        </Stack>
      </Stack>

      {/* ── RIGHT CLUSTER: EDIT CUSTOMER & SWITCH CUSTOMER ICON-ONLY ACTIONS ── */}
      <Stack
        direction="row"
        spacing={0.75}
        sx={{
          alignItems: "center",
          flexShrink: 0,
        }}
      >
        <TooltipIconButton
          tooltip={`Edit Customer (${name})`}
          ariaLabel="Edit Customer"
          testId="header-action-edit-customer"
          onClick={onEditCustomer || onViewCustomerProfile}
          sx={{
            width: 32,
            height: 32,
            borderRadius: "8px",
            color: "var(--brand-primary, #A20A3A)",
            border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.25))",
            bgcolor: "#FFFFFF",
            "&:hover": {
              bgcolor: "var(--brand-primary, #A20A3A)",
              color: "#FFFFFF",
              borderColor: "var(--brand-primary, #A20A3A)",
            },
          }}
        >
          <EditOutlinedIcon sx={{ fontSize: 16 }} />
        </TooltipIconButton>

        {onChangeCustomer && (
          <TooltipIconButton
            tooltip={`Switch Customer (${customerCode})`}
            ariaLabel="Change Customer"
            testId="header-action-switch-customer"
            onClick={onChangeCustomer}
            sx={{
              width: 32,
              height: 32,
              borderRadius: "8px",
              color: "#B91C1C",
              border: "1px solid #FECACA",
              bgcolor: "#FEF2F2",
              "&:hover": {
                bgcolor: "#FEE2E2",
                borderColor: "#FCA5A5",
              },
            }}
          >
            <SwapHorizIcon sx={{ fontSize: 17 }} />
          </TooltipIconButton>
        )}
      </Stack>
    </Paper>
  );
};

export default CustomerSummaryHeader;
