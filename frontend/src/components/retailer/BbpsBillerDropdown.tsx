"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Box,
  Button,
  CircularProgress,
  ClickAwayListener,
  IconButton,
  InputAdornment,
  Popper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import AccountBalanceRoundedIcon from "@mui/icons-material/AccountBalanceRounded";
import CheckRoundedIcon from "@mui/icons-material/CheckRounded";
import CloseRoundedIcon from "@mui/icons-material/CloseRounded";
import KeyboardArrowDownRoundedIcon from "@mui/icons-material/KeyboardArrowDownRounded";
import SearchRoundedIcon from "@mui/icons-material/SearchRounded";
import { BankLogoBadge, resolveBankTheme } from "@/components/retailer/BankBrandBadge";

export interface BbpsBillerOption {
  biller_ref_id?: number;
  billerId: string;
  billerName: string;
  categoryKey?: string;
  categoryName?: string;
  icon?: string | null;
}

interface BbpsBillerDropdownProps {
  billers: BbpsBillerOption[];
  value: BbpsBillerOption | null;
  loading?: boolean;
  onChange: (biller: BbpsBillerOption) => void;
}

const BRAND_BURGUNDY = "var(--brand-primary, #A20A3A)";

const BillerLogo: React.FC<{ biller: BbpsBillerOption }> = ({ biller }) => {
  const [imgFailed, setImgFailed] = useState(false);

  if (biller.icon && !imgFailed) {
    return (
      <Box
        component="img"
        src={biller.icon}
        alt={biller.billerName}
        onError={() => setImgFailed(true)}
        sx={{
          width: 28,
          height: 28,
          borderRadius: "8px",
          objectFit: "contain",
          bgcolor: "#FFFFFF",
          border: "1px solid var(--border, #E2E8F0)",
          p: 0.25,
          flexShrink: 0,
        }}
      />
    );
  }

  const theme = resolveBankTheme(biller.billerName, biller.billerId);
  const isKnownBank = theme.shortLabel !== "BANK" && !/^[A-Z]{2,4}$/.test(theme.shortLabel)
    ? true
    : /HDFC|ICICI|SBI|STATE BANK|AXIS|KOTAK|INDUS|YES|FEDERAL|IDFC|PNB|BOB|CANARA|UNION|AU|RBL|CITI|HSBC|AMEX|ESAF|BANDHAN|ONE/i.test(
        biller.billerName
      );

  if (isKnownBank) {
    return <BankLogoBadge bankName={biller.billerName} shortCode={biller.billerId} size="sm" />;
  }

  return (
    <Box
      sx={{
        width: 28,
        height: 28,
        borderRadius: "8px",
        bgcolor: "var(--background-secondary, #F8FAFC)",
        border: "1px solid var(--border, #E2E8F0)",
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        color: "var(--text-muted, #64748B)",
        flexShrink: 0,
      }}
      aria-hidden="true"
    >
      <AccountBalanceRoundedIcon sx={{ fontSize: 16 }} />
    </Box>
  );
};

export const BbpsBillerDropdown: React.FC<BbpsBillerDropdownProps> = ({
  billers,
  value,
  loading = false,
  onChange,
}) => {
  const anchorRef = useRef<HTMLButtonElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const [open, setOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [highlightedIndex, setHighlightedIndex] = useState(0);
  const [anchorWidth, setAnchorWidth] = useState<number | undefined>(undefined);

  const filteredBillers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return billers;
    return billers.filter(
      (b) =>
        String(b.billerName || "").toLowerCase().includes(q) ||
        String(b.billerId || "").toLowerCase().includes(q) ||
        String(b.categoryName || "").toLowerCase().includes(q)
    );
  }, [billers, searchQuery]);

  useEffect(() => {
    if (open && anchorRef.current) {
      setAnchorWidth(anchorRef.current.offsetWidth);
      const timer = setTimeout(() => {
        searchInputRef.current?.focus();
      }, 10);
      return () => clearTimeout(timer);
    }
  }, [open]);

  useEffect(() => {
    setHighlightedIndex(0);
  }, [searchQuery, open]);

  const handleToggle = () => {
    setOpen((prev) => !prev);
  };

  const handleClose = () => {
    setOpen(false);
  };

  const handleSelect = (biller: BbpsBillerOption) => {
    onChange(biller);
    setSearchQuery("");
    setOpen(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setOpen(true);
      }
      return;
    }

    if (e.key === "Escape") {
      e.preventDefault();
      handleClose();
      anchorRef.current?.focus();
      return;
    }

    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlightedIndex((prev) =>
        filteredBillers.length === 0 ? 0 : Math.min(prev + 1, filteredBillers.length - 1)
      );
      return;
    }

    if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlightedIndex((prev) => Math.max(prev - 1, 0));
      return;
    }

    if (e.key === "Enter" && filteredBillers[highlightedIndex]) {
      e.preventDefault();
      handleSelect(filteredBillers[highlightedIndex]);
    }
  };

  return (
    <ClickAwayListener onClickAway={handleClose}>
      <Box sx={{ position: "relative", width: "100%" }} onKeyDown={handleKeyDown}>
        {/* Dropdown Trigger */}
        <Box
          component="button"
          type="button"
          ref={anchorRef}
          onClick={handleToggle}
          aria-haspopup="listbox"
          aria-expanded={open}
          data-testid="biller-dropdown-trigger"
          sx={{
            width: "100%",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 1.25,
            px: 1.5,
            py: 0.9,
            minHeight: 44,
            borderRadius: 2,
            bgcolor: "var(--surface, #FFFFFF)",
            border: open ? `1.5px solid ${BRAND_BURGUNDY}` : "1px solid var(--border-strong, #CBD5E1)",
            boxShadow: open ? "0 0 0 3px rgba(162, 10, 58, 0.1)" : "none",
            cursor: "pointer",
            textAlign: "left",
            transition: "border-color 0.15s ease, box-shadow 0.15s ease",
            "&:hover": {
              borderColor: BRAND_BURGUNDY,
            },
            "&:focus-visible": {
              outline: "none",
              borderColor: BRAND_BURGUNDY,
              boxShadow: "0 0 0 3px rgba(162, 10, 58, 0.14)",
            },
          }}
        >
          <Stack direction="row" spacing={1.25} alignItems="center" sx={{ minWidth: 0, flex: 1 }}>
            {value ? (
              <>
                <BillerLogo biller={value} />
                <Box sx={{ minWidth: 0, flex: 1 }}>
                  <Typography
                    variant="body2"
                    fontWeight={600}
                    noWrap
                    sx={{ color: "var(--text-primary, #0F172A)", lineHeight: 1.25 }}
                  >
                    {value.billerName}
                  </Typography>
                  <Typography
                    variant="caption"
                    noWrap
                    sx={{ color: "var(--text-muted, #64748B)", display: "block", fontSize: "0.7rem" }}
                  >
                    {value.billerId}
                  </Typography>
                </Box>
              </>
            ) : (
              <>
                <Box
                  sx={{
                    width: 28,
                    height: 28,
                    borderRadius: "8px",
                    bgcolor: "var(--brand-surface, rgba(162, 10, 58, 0.08))",
                    color: BRAND_BURGUNDY,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    flexShrink: 0,
                  }}
                >
                  <AccountBalanceRoundedIcon sx={{ fontSize: 16 }} />
                </Box>
                <Typography variant="body2" sx={{ color: "var(--text-muted, #64748B)" }} noWrap>
                  {loading ? "Loading credit card billers..." : "Select credit card bank / biller"}
                </Typography>
              </>
            )}
          </Stack>

          {loading ? (
            <CircularProgress size={16} sx={{ color: BRAND_BURGUNDY, flexShrink: 0 }} />
          ) : (
            <KeyboardArrowDownRoundedIcon
              sx={{
                fontSize: 20,
                color: open ? BRAND_BURGUNDY : "var(--text-muted, #64748B)",
                transform: open ? "rotate(180deg)" : "rotate(0deg)",
                transition: "transform 0.15s ease",
                flexShrink: 0,
              }}
            />
          )}
        </Box>

        {/* Dropdown Panel */}
        <Popper
          open={open}
          anchorEl={anchorRef.current}
          placement="bottom-start"
          sx={{ zIndex: 1300, width: anchorWidth || "auto", pt: 0.75 }}
        >
          <Box
            sx={{
              bgcolor: "var(--surface, #FFFFFF)",
              border: "1px solid var(--border, #E2E8F0)",
              borderRadius: 2,
              boxShadow: "0 10px 28px rgba(15, 23, 42, 0.14)",
              overflow: "hidden",
            }}
          >
            {/* Dedicated Search Input at Top */}
            <Box sx={{ p: 1, borderBottom: "1px solid var(--border, #E2E8F0)", bgcolor: "#FAFAFA" }}>
              <TextField
                fullWidth
                size="small"
                inputRef={searchInputRef}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search bank or credit card biller..."
                inputProps={{
                  "data-testid": "biller-search-input",
                  "aria-label": "Search credit card biller",
                }}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchRoundedIcon sx={{ fontSize: 18, color: BRAND_BURGUNDY }} />
                    </InputAdornment>
                  ),
                  endAdornment: searchQuery ? (
                    <InputAdornment position="end">
                      <IconButton
                        size="small"
                        onClick={() => {
                          setSearchQuery("");
                          searchInputRef.current?.focus();
                        }}
                        aria-label="Clear biller search"
                        data-testid="biller-search-clear"
                        sx={{ p: 0.25 }}
                      >
                        <CloseRoundedIcon sx={{ fontSize: 16 }} />
                      </IconButton>
                    </InputAdornment>
                  ) : null,
                  sx: {
                    bgcolor: "#FFFFFF",
                    borderRadius: 1.5,
                    fontSize: "0.85rem",
                    "&.Mui-focused .MuiOutlinedInput-notchedOutline": {
                      borderColor: BRAND_BURGUNDY,
                    },
                  },
                }}
              />
            </Box>

            {/* Scrollable Results List */}
            <Box
              ref={listRef}
              role="listbox"
              aria-label="Credit Card Billers"
              sx={{
                maxHeight: 264,
                overflowY: "auto",
                py: 0.5,
              }}
            >
              {filteredBillers.length === 0 ? (
                <Box sx={{ py: 3, px: 2, textAlign: "center" }} data-testid="biller-no-results">
                  <Typography variant="body2" fontWeight={600} sx={{ color: "var(--text-primary, #0F172A)" }}>
                    No matching credit card billers found
                  </Typography>
                  <Typography variant="caption" sx={{ color: "var(--text-muted, #64748B)", display: "block", mt: 0.25 }}>
                    Try searching by bank name or BBPS biller ID.
                  </Typography>
                  {searchQuery && (
                    <Button
                      size="small"
                      onClick={() => {
                        setSearchQuery("");
                        searchInputRef.current?.focus();
                      }}
                      sx={{
                        mt: 1,
                        textTransform: "none",
                        fontWeight: 600,
                        color: BRAND_BURGUNDY,
                      }}
                    >
                      Clear search
                    </Button>
                  )}
                </Box>
              ) : (
                filteredBillers.map((b, idx) => {
                  const isSelected = value?.billerId === b.billerId;
                  const isHighlighted = idx === highlightedIndex;
                  return (
                    <Box
                      key={b.billerId}
                      role="option"
                      aria-selected={isSelected}
                      data-testid={`biller-option-${b.billerId}`}
                      onClick={() => handleSelect(b)}
                      onMouseEnter={() => setHighlightedIndex(idx)}
                      sx={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 1.25,
                        px: 1.5,
                        py: 0.9,
                        cursor: "pointer",
                        bgcolor: isSelected
                          ? "rgba(162, 10, 58, 0.08)"
                          : isHighlighted
                          ? "rgba(162, 10, 58, 0.04)"
                          : "transparent",
                        "&:hover": {
                          bgcolor: isSelected ? "rgba(162, 10, 58, 0.1)" : "rgba(162, 10, 58, 0.04)",
                        },
                      }}
                    >
                      <Stack direction="row" spacing={1.25} alignItems="center" sx={{ minWidth: 0, flex: 1 }}>
                        <BillerLogo biller={b} />
                        <Box sx={{ minWidth: 0, flex: 1 }}>
                          <Typography
                            variant="body2"
                            fontWeight={isSelected ? 700 : 600}
                            noWrap
                            sx={{ color: "var(--text-primary, #0F172A)", lineHeight: 1.25 }}
                          >
                            {b.billerName}
                          </Typography>
                          <Typography
                            variant="caption"
                            noWrap
                            sx={{ color: "var(--text-muted, #64748B)", display: "block", fontSize: "0.72rem" }}
                          >
                            {b.billerId}
                          </Typography>
                        </Box>
                      </Stack>
                      {isSelected && (
                        <CheckRoundedIcon sx={{ fontSize: 18, color: BRAND_BURGUNDY, flexShrink: 0 }} />
                      )}
                    </Box>
                  );
                })
              )}
            </Box>
          </Box>
        </Popper>
      </Box>
    </ClickAwayListener>
  );
};
