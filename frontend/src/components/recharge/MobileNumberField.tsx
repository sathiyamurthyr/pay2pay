"use client";

import React, { forwardRef, useEffect, useMemo, useRef, useState } from "react";
import { notificationSoundService } from "@/services/notification-sound-service";
import { AlertCircle, CheckCircle2, Phone } from "lucide-react";

/** Indian 10-digit mobile number validation matching existing application rules. */
export function isValidIndianMobile(mobile: string): boolean {
  return /^[6-9]\d{9}$/.test((mobile || "").trim());
}

export function normalizeMobileDigits(raw: string): string {
  return (raw || "").replace(/\D/g, "");
}

export type MobileFieldVisualState = "idle" | "typing" | "valid" | "invalid";

export interface MobileNumberFieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (digits: string) => void;
  placeholder?: string;
  disabled?: boolean;
  /** Increment whenever parent submit/proceed validation rejects an empty/invalid number. */
  submitErrorTick?: number;
}

export const MobileNumberField = forwardRef<HTMLInputElement, MobileNumberFieldProps>(
  function MobileNumberField(
    {
      id,
      label,
      value,
      onChange,
      placeholder = "Enter 10-digit mobile number",
      disabled = false,
      submitErrorTick = 0,
    },
    forwardedRef
  ) {
    const [focused, setFocused] = useState(false);
    const [blurred, setBlurred] = useState(false);
    const [exceededNotice, setExceededNotice] = useState(false);
    const [rejectedAlphaNotice, setRejectedAlphaNotice] = useState(false);
    const [shakeActive, setShakeActive] = useState(false);
    const [submittedErrorAtTick, setSubmittedErrorAtTick] = useState(0);

    const lastPlayedErrorKeyRef = useRef<string | null>(null);
    const shakeTimerRef = useRef<number | null>(null);
    const excessTimerRef = useRef<number | null>(null);

    const triggerShake = () => {
      if (shakeTimerRef.current) window.clearTimeout(shakeTimerRef.current);
      setShakeActive(false);
      window.requestAnimationFrame(() => {
        setShakeActive(true);
        shakeTimerRef.current = window.setTimeout(() => setShakeActive(false), 320);
      });
    };

    const flashExcessNotice = () => {
      if (excessTimerRef.current) window.clearTimeout(excessTimerRef.current);
      setExceededNotice(true);
      excessTimerRef.current = window.setTimeout(() => setExceededNotice(false), 2600);
    };

    const playErrorSoundOnce = (errorKey: string) => {
      if (lastPlayedErrorKeyRef.current === errorKey) return;
      lastPlayedErrorKeyRef.current = errorKey;
      notificationSoundService.playError(`mr-mob-${errorKey}`);
    };

    useEffect(() => {
      return () => {
        if (shakeTimerRef.current) window.clearTimeout(shakeTimerRef.current);
        if (excessTimerRef.current) window.clearTimeout(excessTimerRef.current);
      };
    }, []);

    // Trigger visual/audio feedback when parent submission rejects current mobile number
    useEffect(() => {
      if (submitErrorTick > 0 && submitErrorTick !== submittedErrorAtTick) {
        const timer = window.setTimeout(() => {
          setSubmittedErrorAtTick(submitErrorTick);
          if (!isValidIndianMobile(value)) {
            triggerShake();
            playErrorSoundOnce(`submit:${submitErrorTick}:${value}`);
          }
        }, 0);
        return () => window.clearTimeout(timer);
      }
    }, [submitErrorTick, submittedErrorAtTick, value]);

    const digits = normalizeMobileDigits(value).slice(0, 10);
    const count = digits.length;
    const isValid = count === 10 && isValidIndianMobile(digits);
    const isInvalidTen = count === 10 && !isValidIndianMobile(digits);
    const hasSubmitError = submitErrorTick > 0 && !isValid;

    const status = useMemo<{
      visualState: MobileFieldVisualState;
      message: string;
    }>(() => {
      if (exceededNotice) {
        return {
          visualState: "invalid",
          message: "Mobile number cannot exceed 10 digits",
        };
      }
      if (isInvalidTen) {
        return {
          visualState: "invalid",
          message: "Please enter a valid 10-digit mobile number",
        };
      }
      if (isValid) {
        return {
          visualState: "valid",
          message: "Mobile number format verified",
        };
      }
      if (rejectedAlphaNotice) {
        return {
          visualState: "invalid",
          message: "Please enter a valid 10-digit mobile number",
        };
      }
      if (hasSubmitError || blurred) {
        return {
          visualState: "invalid",
          message: count === 0 ? "Enter mobile number" : "Enter all 10 digits",
        };
      }
      if (count > 0) {
        return {
          visualState: "typing",
          message: "Enter all 10 digits",
        };
      }
      return {
        visualState: "idle",
        message: "Enter mobile number",
      };
    }, [blurred, count, exceededNotice, hasSubmitError, isInvalidTen, isValid, rejectedAlphaNotice]);

    const applyRawInput = (raw: string, isPaste = false) => {
      const hasAlpha = /[a-zA-Z]/.test(raw);
      const rawDigits = normalizeMobileDigits(raw);
      const exceeded = rawDigits.length > 10;
      const clamped = rawDigits.slice(0, 10);

      // Clear alpha notice as soon as clean digits are typed
      setRejectedAlphaNotice(hasAlpha && !exceeded && rawDigits === digits);

      if (exceeded) {
        flashExcessNotice();
        triggerShake();
        playErrorSoundOnce(`excess:${clamped}:${rawDigits.length}`);
      } else {
        setExceededNotice(false);
      }

      // Only play error sound when invalid 10-digit format is completed (never on partial keystrokes)
      if (clamped.length === 10 && !isValidIndianMobile(clamped)) {
        triggerShake();
        playErrorSoundOnce(`invalid10:${clamped}`);
      } else if (clamped.length === 10 && isValidIndianMobile(clamped)) {
        lastPlayedErrorKeyRef.current = null;
        setRejectedAlphaNotice(false);
        setBlurred(false);
      } else if (!exceeded) {
        lastPlayedErrorKeyRef.current = null;
      }

      if (clamped !== value || isPaste) {
        onChange(clamped);
      }
    };

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
      applyRawInput(e.target.value, false);
    };

    const handleBeforeInput = (e: React.FormEvent<HTMLInputElement>) => {
      const native = e.nativeEvent as InputEvent;
      if (typeof native.data === "string" && native.data.length > 0) {
        const onlyDigits = normalizeMobileDigits(native.data);
        if (!onlyDigits) {
          // Non-numeric key/char rejected before reaching DOM value
          e.preventDefault();
          if (/[a-zA-Z]/.test(native.data) || /[^\d\s-]/.test(native.data)) {
            setRejectedAlphaNotice(true);
          }
          return;
        }
        // If user already has 10 digits and tries typing another digit with no selection
        const target = e.currentTarget;
        const selectionLen = (target.selectionEnd ?? 0) - (target.selectionStart ?? 0);
        if (digits.length >= 10 && selectionLen === 0 && native.data.length === 1) {
          e.preventDefault();
          flashExcessNotice();
          triggerShake();
          playErrorSoundOnce(`excess:${digits}`);
        }
      }
    };

    const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
      e.preventDefault();
      const pasted = e.clipboardData.getData("text");
      if (!pasted) return;
      const target = e.currentTarget;
      const start = target.selectionStart ?? digits.length;
      const end = target.selectionEnd ?? digits.length;
      const combined =
        start === 0 && end === digits.length
          ? pasted
          : `${digits.slice(0, start)}${pasted}${digits.slice(end)}`;
      applyRawInput(combined, true);
    };

    const wrapperStyle: React.CSSProperties =
      status.visualState === "invalid"
        ? {
            borderColor: "#E11D48",
            boxShadow: focused ? "0 0 0 3px rgba(225, 29, 72, 0.16)" : undefined,
          }
        : status.visualState === "valid"
          ? {
              borderColor: "#16A34A",
              boxShadow: focused ? "0 0 0 3px rgba(22, 163, 74, 0.16)" : undefined,
            }
          : focused
            ? {
                borderColor: "var(--company-primary, #A20A3A)",
                boxShadow: "0 0 0 3px rgba(162, 10, 58, 0.14)",
              }
            : { borderColor: "#CBD5E1" };

    const counterStyle: React.CSSProperties =
      status.visualState === "invalid"
        ? { backgroundColor: "#FFF1F2", color: "#BE123C", borderColor: "#FECDD3" }
        : status.visualState === "valid"
          ? { backgroundColor: "#F0FDF4", color: "#166534", borderColor: "#BBF7D0" }
          : status.visualState === "typing"
            ? {
                backgroundColor: "rgba(162, 10, 58, 0.08)",
                color: "var(--company-primary, #A20A3A)",
                borderColor: "rgba(162, 10, 58, 0.22)",
              }
            : { backgroundColor: "#F1F5F9", color: "#475569", borderColor: "#E2E8F0" };

    const progressBarColor =
      status.visualState === "invalid"
        ? "#E11D48"
        : status.visualState === "valid"
          ? "#16A34A"
          : status.visualState === "typing"
            ? "var(--company-primary, #A20A3A)"
            : "#CBD5E1";

    const iconColor =
      status.visualState === "invalid"
        ? "#E11D48"
        : status.visualState === "valid"
          ? "#16A34A"
          : status.visualState === "typing" || focused
            ? "var(--company-primary, #A20A3A)"
            : "#94A3B8";

    return (
      <div className="space-y-1.5">
        <label className="ent-label text-slate-800 mb-0" htmlFor={id}>
          {label}
        </label>

        {/* Flex Input Wrapper: Guarantees zero overlap between icon, cursor, text, status & counter */}
        <div
          className={`relative overflow-hidden rounded-xl border bg-white transition-all ${
            shakeActive ? "mr-shake" : ""
          } ${disabled ? "opacity-60 bg-slate-50 cursor-not-allowed" : ""}`}
          style={wrapperStyle}
        >
          <div className="flex items-center gap-2.5 px-3 min-h-[44px]">
            <Phone
              className="w-4 h-4 shrink-0 transition-colors"
              style={{ color: iconColor }}
              aria-hidden="true"
            />

            <input
              ref={forwardedRef}
              id={id}
              type="tel"
              inputMode="numeric"
              autoComplete="tel-national"
              disabled={disabled}
              value={digits}
              onBeforeInput={handleBeforeInput}
              onChange={handleChange}
              onPaste={handlePaste}
              onFocus={() => setFocused(true)}
              onBlur={() => {
                setFocused(false);
                setBlurred(true);
              }}
              aria-invalid={status.visualState === "invalid"}
              aria-describedby={`${id}-feedback`}
              placeholder={placeholder}
              className="flex-1 min-w-0 bg-transparent border-0 p-0 text-sm font-medium text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-0"
            />

            <div className="flex items-center gap-1.5 shrink-0">
              {status.visualState === "valid" && (
                <CheckCircle2
                  className="w-4 h-4 shrink-0"
                  style={{ color: "#16A34A" }}
                  aria-hidden="true"
                  data-testid={`${id}-valid-icon`}
                />
              )}
              {status.visualState === "invalid" && (
                <AlertCircle
                  className="w-4 h-4 shrink-0"
                  style={{ color: "#E11D48" }}
                  aria-hidden="true"
                  data-testid={`${id}-error-icon`}
                />
              )}
              <span
                data-testid={`${id}-counter`}
                style={counterStyle}
                className="text-[11px] font-bold tabular-nums px-2 py-0.5 rounded-md border transition-colors"
              >
                {count}/10
              </span>
            </div>
          </div>

          {/* Subtle Progress Bar */}
          <div className="h-[2.5px] w-full bg-slate-100 overflow-hidden" aria-hidden="true">
            <div
              className="h-full transition-all duration-150 ease-out"
              style={{
                width: `${(count / 10) * 100}%`,
                backgroundColor: progressBarColor,
              }}
            />
          </div>
        </div>

        {/* Inline Validation Message */}
        <div
          id={`${id}-feedback`}
          data-testid={`${id}-feedback`}
          role={status.visualState === "invalid" ? "alert" : "status"}
          aria-live={status.visualState === "invalid" ? "assertive" : "polite"}
          className={`flex items-center gap-1.5 text-[11.5px] font-medium min-h-[18px] ${
            status.visualState === "invalid"
              ? "text-rose-600"
              : status.visualState === "valid"
                ? "text-emerald-700"
                : status.visualState === "typing"
                  ? "text-[var(--company-primary,#A20A3A)]"
                  : "text-slate-500"
          }`}
        >
          {status.visualState === "invalid" && (
            <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          )}
          {status.visualState === "valid" && (
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          )}
          <span>{status.message}</span>
        </div>
      </div>
    );
  }
);
