"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Image from "next/image";
import type { MobileRechargeOperator } from "@/services/mobile-recharge-api";
import { Check, ChevronDown, Layers, Search, Smartphone } from "lucide-react";

/**
 * Deterministic mapping by verified backend operator_code and EarthlyPath provider OpCode.
 * Never resolves logos using operator display names alone.
 */
const OPERATOR_CODE_LOGO_MAP: Record<string, string> = {
  JIO: "/operator-logos/jio.svg",
  JIO_POSTPAID: "/operator-logos/jio.svg",
  AIRTEL: "/operator-logos/airtel.svg",
  AIRTEL_POSTPAID: "/operator-logos/airtel.svg",
  VI: "/operator-logos/vi.svg",
  VI_POSTPAID: "/operator-logos/vi.svg",
  VODAFONE: "/operator-logos/vi.svg",
  IDEA: "/operator-logos/vi.svg",
  BSNL: "/operator-logos/bsnl.svg",
  BSNL_POSTPAID: "/operator-logos/bsnl.svg",
  MTNL: "/operator-logos/mtnl.svg",
  MTNL_POSTPAID: "/operator-logos/mtnl.svg",
};

const PROVIDER_OPCODE_LOGO_MAP: Record<string, string> = {
  "156": "/operator-logos/jio.svg",
  "159": "/operator-logos/jio.svg",
  "182": "/operator-logos/airtel.svg",
  "157": "/operator-logos/airtel.svg",
  "185": "/operator-logos/vi.svg",
  "160": "/operator-logos/vi.svg",
  "183": "/operator-logos/bsnl.svg",
  "158": "/operator-logos/bsnl.svg",
  "184": "/operator-logos/mtnl.svg",
};

function sanitizeLogoUrl(rawUrl?: string | null): string | null {
  const trimmed = (rawUrl || "").trim();
  if (!trimmed) return null;
  if (trimmed.startsWith("/") && !trimmed.startsWith("//")) return trimmed;
  if (/^https:\/\//i.test(trimmed)) return trimmed;
  return null;
}

export function resolveOperatorLogoUrl(params: {
  operatorCode?: string | null;
  providerOpCode?: string | null;
  logoUrl?: string | null;
}): string | null {
  const explicit = sanitizeLogoUrl(params.logoUrl);
  if (explicit) return explicit;

  const ep = (params.providerOpCode || "").trim();
  if (ep && PROVIDER_OPCODE_LOGO_MAP[ep]) {
    return PROVIDER_OPCODE_LOGO_MAP[ep];
  }

  const code = (params.operatorCode || "").trim().toUpperCase();
  if (code && OPERATOR_CODE_LOGO_MAP[code]) {
    return OPERATOR_CODE_LOGO_MAP[code];
  }

  return null;
}

const SIZE_MAP = {
  xs: { px: 22, container: "w-[22px] h-[22px] rounded-md p-0.5" },
  sm: { px: 28, container: "w-7 h-7 rounded-lg p-0.5" },
  md: { px: 34, container: "w-[34px] h-[34px] rounded-lg p-1" },
  lg: { px: 40, container: "w-10 h-10 rounded-xl p-1" },
} as const;

export interface OperatorLogoProps {
  operatorCode?: string | null;
  providerOpCode?: string | null;
  operatorName?: string | null;
  logoUrl?: string | null;
  size?: keyof typeof SIZE_MAP;
  className?: string;
}

export function OperatorLogo({
  operatorCode,
  providerOpCode,
  operatorName,
  logoUrl,
  size = "sm",
  className = "",
}: OperatorLogoProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const src = useMemo(
    () => resolveOperatorLogoUrl({ operatorCode, providerOpCode, logoUrl }),
    [operatorCode, providerOpCode, logoUrl]
  );

  const dim = SIZE_MAP[size];
  const label = (operatorName || operatorCode || "Telecom Operator").trim();
  const hasValidImg = Boolean(src && failedSrc !== src);

  return (
    <span
      className={`inline-flex items-center justify-center shrink-0 bg-white border border-slate-200/90 shadow-[0_1px_2px_rgba(15,23,42,0.05)] overflow-hidden ${dim.container} ${className}`}
      title={label}
    >
      {hasValidImg && src ? (
        <Image
          src={src}
          alt={label}
          width={dim.px}
          height={dim.px}
          unoptimized
          onError={() => setFailedSrc(src)}
          className="w-full h-full object-contain"
        />
      ) : (
        <>
          <Smartphone className="w-3/5 h-3/5 text-slate-400" aria-hidden="true" />
          <span className="sr-only">{label}</span>
        </>
      )}
    </span>
  );
}

export interface OperatorSelectProps {
  id?: string;
  ariaLabel?: string;
  operators: MobileRechargeOperator[];
  value: string;
  onChange: (operatorCode: string, operator: MobileRechargeOperator | null) => void;
  placeholder?: string;
  includeAllOption?: {
    value: string;
    label: string;
    subLabel?: string;
  };
  disabled?: boolean;
  showProviderCode?: boolean;
  compact?: boolean;
  className?: string;
}

export function OperatorSelect({
  id,
  ariaLabel = "Select Telecom Operator",
  operators,
  value,
  onChange,
  placeholder = "Select operator...",
  includeAllOption,
  disabled = false,
  showProviderCode = false,
  compact = false,
  className = "",
}: OperatorSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const selectedOp = useMemo(
    () => operators.find((o) => o.operator_code === value) || null,
    [operators, value]
  );

  const isAllSelected = Boolean(includeAllOption && value === includeAllOption.value);

  const filteredOperators = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return operators;
    return operators.filter(
      (op) =>
        op.operator_name.toLowerCase().includes(q) ||
        op.operator_code.toLowerCase().includes(q) ||
        (op.earthlypath_op_code || "").toLowerCase().includes(q)
    );
  }, [operators, query]);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      searchInputRef.current?.focus();
    }, 20);

    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  const handleSelect = (code: string, op: MobileRechargeOperator | null) => {
    onChange(code, op);
    setOpen(false);
    setQuery("");
  };

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <button
        id={id}
        type="button"
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => {
          if (!disabled) {
            setOpen((prev) => {
              const next = !prev;
              if (!next) setQuery("");
              return next;
            });
          }
        }}
        className={`w-full flex items-center justify-between gap-2.5 text-left rounded-xl border bg-white transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--company-primary,#A20A3A)]/20 ${
          open
            ? "border-[var(--company-primary,#A20A3A)] ring-2 ring-[var(--company-primary,#A20A3A)]/15"
            : "border-slate-300 hover:border-slate-400"
        } ${compact ? "px-3 py-1.5 min-h-[36px]" : "px-3 py-2 min-h-[44px]"} ${
          disabled ? "opacity-60 cursor-not-allowed bg-slate-50" : "cursor-pointer"
        }`}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          {selectedOp ? (
            <>
              <OperatorLogo
                operatorCode={selectedOp.operator_code}
                providerOpCode={selectedOp.earthlypath_op_code}
                operatorName={selectedOp.operator_name}
                logoUrl={selectedOp.logo_url}
                size={compact ? "xs" : "sm"}
              />
              <div className="min-w-0 flex items-center gap-2">
                <span
                  className={`font-semibold text-slate-900 truncate ${
                    compact ? "text-xs" : "text-sm"
                  }`}
                >
                  {selectedOp.operator_name}
                </span>
                {showProviderCode && selectedOp.earthlypath_op_code ? (
                  <span className="hidden sm:inline-flex px-1.5 py-0.5 rounded bg-slate-100 text-[10px] font-semibold text-slate-600 shrink-0">
                    OpCode {selectedOp.earthlypath_op_code}
                  </span>
                ) : null}
              </div>
            </>
          ) : isAllSelected && includeAllOption ? (
            <>
              <span className="inline-flex items-center justify-center w-6 h-6 rounded-md bg-slate-100 border border-slate-200 text-slate-600 shrink-0">
                <Layers className="w-3.5 h-3.5" aria-hidden="true" />
              </span>
              <span className={`font-semibold text-slate-900 truncate ${compact ? "text-xs" : "text-sm"}`}>
                {includeAllOption.label}
              </span>
            </>
          ) : (
            <span className={`text-slate-500 truncate ${compact ? "text-xs" : "text-sm"}`}>
              {placeholder}
            </span>
          )}
        </div>
        <ChevronDown
          className={`w-4 h-4 text-slate-500 shrink-0 transition-transform ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label={ariaLabel}
          className="absolute left-0 right-0 mt-1.5 z-50 rounded-xl border border-slate-200 bg-white shadow-xl overflow-hidden min-w-[260px]"
        >
          <div className="p-2 border-b border-slate-100 bg-slate-50/70">
            <div className="relative">
              <Search
                className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2"
                aria-hidden="true"
              />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search operator name or code..."
                className="w-full pl-8 pr-2.5 py-1.5 text-xs rounded-lg border border-slate-200 bg-white text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-[var(--company-primary,#A20A3A)]"
              />
            </div>
          </div>

          <div className="max-h-72 overflow-y-auto py-1 divide-y divide-slate-100/70">
            {includeAllOption && !query.trim() && (
              <button
                type="button"
                role="option"
                aria-selected={isAllSelected}
                onClick={() => handleSelect(includeAllOption.value, null)}
                className={`w-full px-3 py-2.5 flex items-center justify-between gap-2.5 text-left transition-colors ${
                  isAllSelected ? "bg-rose-50/60" : "hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="inline-flex items-center justify-center w-[34px] h-[34px] rounded-lg bg-slate-100 border border-slate-200 text-slate-700 shrink-0">
                    <Layers className="w-4 h-4" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-slate-900 truncate">{includeAllOption.label}</p>
                    {includeAllOption.subLabel && (
                      <p className="text-[11px] text-slate-500 truncate">{includeAllOption.subLabel}</p>
                    )}
                  </div>
                </div>
                {isAllSelected && (
                  <Check
                    className="w-4 h-4 text-[var(--company-primary,#A20A3A)] shrink-0"
                    aria-hidden="true"
                  />
                )}
              </button>
            )}

            {filteredOperators.length === 0 ? (
              <div className="px-3 py-5 text-center text-xs text-slate-500">
                No matching telecom operators found.
              </div>
            ) : (
              filteredOperators.map((op) => {
                const isSelected = op.operator_code === value;
                return (
                  <button
                    key={`${op.service_mode}:${op.operator_code}`}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => handleSelect(op.operator_code, op)}
                    className={`w-full px-3 py-2.5 flex items-center justify-between gap-2.5 text-left transition-colors ${
                      isSelected ? "bg-rose-50/60" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <OperatorLogo
                        operatorCode={op.operator_code}
                        providerOpCode={op.earthlypath_op_code}
                        operatorName={op.operator_name}
                        logoUrl={op.logo_url}
                        size="md"
                      />
                      <div className="min-w-0">
                        <p className="text-xs font-bold text-slate-900 truncate">{op.operator_name}</p>
                        <p className="text-[11px] text-slate-500 truncate">
                          {op.operator_code}
                          {showProviderCode && op.earthlypath_op_code
                            ? ` • OpCode ${op.earthlypath_op_code}`
                            : ""}
                        </p>
                      </div>
                    </div>
                    {isSelected && (
                      <Check
                        className="w-4 h-4 text-[var(--company-primary,#A20A3A)] shrink-0"
                        aria-hidden="true"
                      />
                    )}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
