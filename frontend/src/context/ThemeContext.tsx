"use client";

import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, ReactNode } from "react";
import { ThemeProvider as MuiThemeProvider, createTheme, Theme } from "@mui/material/styles";
import CssBaseline from "@mui/material/CssBaseline";
import { CompanyBrandingHostContext, getInitialBrandingByHostname, type CompanyBrandingData } from "@/hooks/useCompanyBranding";

export type ThemeMode = "AUTO" | "LIGHT" | "DARK";
export type EffectiveTheme = "light" | "dark";

// Configurable Day/Night Boundary Hours (in local retailer timezone)
export const DAY_START_HOUR = 6;  // 06:00 AM
export const DAY_END_HOUR = 18;   // 06:00 PM (18:00)
export const DEFAULT_TIMEZONE = "Asia/Kolkata";

interface ThemeContextType {
  themeMode: ThemeMode;
  effectiveTheme: EffectiveTheme;
  timezone: string;
  setThemeMode: (mode: ThemeMode) => Promise<void>;
  setTimezone: (tz: string) => void;
  isAuto: boolean;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

/**
 * Calculates current local hour in the specified retailer timezone.
 */
export const getLocalHourInTimezone = (tz: string = DEFAULT_TIMEZONE): number => {
  try {
    const formatter = new Intl.DateTimeFormat("en-US", {
      timeZone: tz,
      hour: "numeric",
      hour12: false,
    });
    const parts = formatter.formatToParts(new Date());
    const hourPart = parts.find((p) => p.type === "hour");
    if (hourPart) {
      const h = parseInt(hourPart.value, 10);
      return isNaN(h) ? new Date().getHours() : h;
    }
  } catch (e) {
    console.warn("Error calculating hour in timezone, falling back to local time:", e);
  }
  return new Date().getHours();
};

/**
 * Resolves effective theme ("light") strictly for Near4You White Brand Design System.
 */
export const resolveEffectiveTheme = (
  _mode: ThemeMode = "LIGHT",
  _tz: string = DEFAULT_TIMEZONE
): EffectiveTheme => {
  // Near4You Strict White Background & Brand Color Enforcement — Always Light
  return "light";
};

function getContrastText(hex: string): string {
  const clean = (hex || "").replace("#", "");
  if (clean.length !== 6) return "#FFFFFF";
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.65 ? "#0F172A" : "#FFFFFF";
}

/**
 * Applies company-scoped CSS variables (--company-*) and DOM data attributes
 * for the active authenticated company or neutral fallback.
 */
export const applyThemeTokensToDOM = (
  _effectiveTheme: EffectiveTheme = "light",
  branding?: CompanyBrandingData | null
) => {
  if (typeof window === "undefined") return;
  const targetBranding = branding ?? getInitialBrandingByHostname();
  const root = document.documentElement;
  const body = document.body;

  root.setAttribute("data-theme", "light");
  root.classList.add("light");
  root.classList.remove("dark");
  body?.classList.add("light");
  body?.classList.remove("dark");

  const companyCode = targetBranding?.company_code || "";
  if (companyCode) {
    root.setAttribute("data-company", companyCode);
    root.setAttribute("data-company-theme", companyCode);
  } else {
    root.removeAttribute("data-company");
    root.setAttribute("data-company-theme", "NEUTRAL");
  }

  const isNear4You = companyCode === "NEAR4YOU";
  const primary = targetBranding?.primary_colour || "#334155";
  const secondary = targetBranding?.secondary_colour || "#475569";
  const accent = targetBranding?.accent_colour || primary;
  const background = targetBranding?.page_bg || (isNear4You ? "#FAF8F9" : "#F8FAFC");
  const surface = targetBranding?.card_bg || "#FFFFFF";
  const headerBg = targetBranding?.header_bg || surface;
  const text = targetBranding?.text_colour || (isNear4You ? "#292329" : "#0F172A");
  const subtext = isNear4You ? "#625B60" : "#334155";
  const muted = targetBranding?.muted_colour || (isNear4You ? "#64748B" : "#64748B");
  const border = targetBranding?.border_colour || (isNear4You ? "#E8E2E5" : "#E2E8F0");
  const borderStrong = isNear4You ? "#D8D0D4" : "#CBD5E1";
  const inputBg = targetBranding?.input_bg || "#FFFFFF";
  const inputText = targetBranding?.input_text || text;
  const inputBorder = targetBranding?.input_border || borderStrong;
  const buttonText = getContrastText(primary);
  const headerText = getContrastText(headerBg) === "#FFFFFF" && headerBg !== "#FFFFFF" ? "#FFFFFF" : text;

  // Canonical Company-Scoped CSS Variables
  root.style.setProperty("--company-primary", primary);
  root.style.setProperty("--company-secondary", secondary);
  root.style.setProperty("--company-accent", accent);
  root.style.setProperty("--company-background", background);
  root.style.setProperty("--company-surface", surface);
  root.style.setProperty("--company-text", text);
  root.style.setProperty("--company-border", border);
  root.style.setProperty("--company-button", primary);
  root.style.setProperty("--company-button-text", buttonText);

  // Standardized App, Surface, Header & Input Tokens
  root.style.setProperty("--app-background", background);
  root.style.setProperty("--surface-background", surface);
  root.style.setProperty("--header-background", headerBg);
  root.style.setProperty("--header-text", headerText);
  root.style.setProperty("--input-background", inputBg);
  root.style.setProperty("--input-text", inputText);
  root.style.setProperty("--input-border", inputBorder);
  root.style.setProperty("--input-placeholder", "#64748B");
  root.style.setProperty("--input-focus-border", primary);
  root.style.setProperty("--error", "#DC2626");

  // Derived Semantic & Component Tokens
  root.style.setProperty("--background-primary", background);
  root.style.setProperty("--background-secondary", background);
  root.style.setProperty("--surface", surface);
  root.style.setProperty("--surface-elevated", surface);
  root.style.setProperty("--border", border);
  root.style.setProperty("--border-strong", borderStrong);
  root.style.setProperty("--text-primary", text);
  root.style.setProperty("--text-secondary", subtext);
  root.style.setProperty("--text-muted", muted);
  root.style.setProperty("--brand-primary", primary);
  root.style.setProperty("--brand-secondary", secondary);
  root.style.setProperty("--brand-surface", `${primary}12`);
  root.style.setProperty("--brand-border", `${primary}40`);
  root.style.setProperty("--brand-gradient", `linear-gradient(135deg, ${primary} 0%, ${secondary} 100%)`);
  root.style.setProperty("--accent", primary);
  root.style.setProperty("--accent-hover", secondary);
  root.style.setProperty("--accent-gold", secondary);
  root.style.setProperty("--accent-orange", secondary);
  root.style.setProperty("--ent-primary", primary);
  root.style.setProperty("--ent-primary-hover", secondary);
  root.style.setProperty("--ent-primary-light", `${primary}14`);
  root.style.setProperty("--ent-primary-text", primary);
  root.style.setProperty("--ent-sidebar-active", primary);
  root.style.setProperty("--ent-sidebar-active-bg", `${primary}14`);
  root.style.setProperty("--ent-sidebar-category", primary);
  root.style.setProperty("--ent-info", primary);
  root.style.setProperty("--ent-info-text", primary);
  root.style.setProperty("--ent-purple-text", primary);
  root.style.setProperty("--p2p-primary-color", primary);
  root.style.setProperty("--grid-primary", primary);
  root.style.setProperty("--grid-primary-hover", secondary);
  root.style.setProperty("--grid-search-focus-border", primary);
  root.style.setProperty("--grid-search-focus-shadow", `${primary}28`);
  root.style.setProperty("--gradient-rich", `linear-gradient(135deg, ${primary} 0%, ${secondary} 100%)`);
  root.style.setProperty("--gradient-rich-h", `linear-gradient(to right, ${primary} 0%, ${secondary} 100%)`);
  root.style.setProperty("--success", "#16A34A");
  root.style.setProperty("--warning", "#F59E0B");
  root.style.setProperty("--danger", "#DC2626");
  root.style.setProperty("--info", primary);
  root.style.setProperty("--p2p-header-bg", surface);
  root.style.setProperty("--p2p-header-text", text);
  root.style.setProperty("--p2p-page-bg", background);
  root.style.setProperty("--p2p-card-bg", surface);
  root.style.setProperty("--p2p-card-border", border);
  root.style.setProperty("--p2p-text-color", text);
  root.style.setProperty("--p2p-subtext-color", subtext);
};

/**
 * Creates dynamic MUI Theme based on the active domain's brand system
 */
export const createMuiThemeForEffectiveTheme = (
  _effectiveTheme: EffectiveTheme = "light",
  branding: CompanyBrandingData | null = getInitialBrandingByHostname()
): Theme => {
  const code = branding?.company_code || "";
  const isNear4You = code === "NEAR4YOU";
  const isPay2Pay = code === "PAY2PAY";
  const isSmsPay = code === "SMSPAY";

  const primary = branding?.primary_colour || (isNear4You ? "#A20A3A" : isSmsPay ? "#0F3B7D" : "#2563EB");
  const secondary = branding?.secondary_colour || (isNear4You ? "#EDC11E" : isSmsPay ? "#D4AF37" : "#1E40AF");

  return createTheme({
    palette: {
      mode: "light",
      primary: {
        main: primary,
        dark: isPay2Pay ? "#1D4ED8" : isSmsPay ? "#0A2A5A" : "#85072F",
        light: `${primary}14`,
        contrastText: "#FFFFFF",
      },
      secondary: {
        main: secondary,
        dark: isPay2Pay ? "#1E3A8A" : isSmsPay ? "#B59328" : "#D4A915",
        light: `${secondary}20`,
        contrastText: isNear4You ? "#292329" : "#FFFFFF",
      },
      success: {
        main: "#16A34A",
        light: "#DCFCE7",
        contrastText: "#FFFFFF",
      },
      warning: {
        main: "#F59E0B",
        light: "#FEF3C7",
      },
      error: {
        main: "#DC2626",
        light: "#FEE2E2",
      },
      background: {
        default: isNear4You ? "#FFFFFF" : "#F8FAFC",
        paper: "#FFFFFF",
      },
      divider: isNear4You ? "#E8E2E5" : "#E2E8F0",
      text: {
        primary: isNear4You ? "#292329" : "#0F172A",
        secondary: isNear4You ? "#625B60" : "#334155",
        disabled: isNear4You ? "#B8B0B6" : "#94A3B8",
      },
    },
    typography: {
      fontFamily: "'Plus Jakarta Sans', Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
    },
    shape: {
      borderRadius: 12,
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          body: {
            backgroundColor: isNear4You ? "#FFFFFF" : "#F8FAFC",
            color: isNear4You ? "#292329" : "#0F172A",
            transition: "background-color 0.25s ease, color 0.25s ease",
          },
        },
      },
      MuiPaper: {
        styleOverrides: {
          root: {
            backgroundImage: "none",
            backgroundColor: "#FFFFFF",
            borderColor: isNear4You ? "#E8E2E5" : "#E2E8F0",
          },
        },
      },
      MuiCard: {
        styleOverrides: {
          root: {
            backgroundColor: "#FFFFFF",
            borderColor: isNear4You ? "#E8E2E5" : "#E2E8F0",
          },
        },
      },
    },
  });
};

const getStoredThemeMode = (): ThemeMode => {
  if (typeof window !== "undefined") {
    const saved = localStorage.getItem("pay2pay_theme_mode") as ThemeMode;
    if (saved && ["AUTO", "LIGHT", "DARK"].includes(saved)) {
      return saved;
    }
  }
  return "AUTO";
};

export const CustomThemeProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const ssrHost = useContext(CompanyBrandingHostContext);
  const [themeMode, setThemeModeState] = useState<ThemeMode>(() => getStoredThemeMode());
  const [timezone, setTimezoneState] = useState<string>(DEFAULT_TIMEZONE);
  const [effectiveTheme, setEffectiveTheme] = useState<EffectiveTheme>(() =>
    resolveEffectiveTheme(getStoredThemeMode(), DEFAULT_TIMEZONE)
  );
  const [branding, setBranding] = useState<CompanyBrandingData | null>(() => getInitialBrandingByHostname(ssrHost));

  // Sync DOM tokens synchronously on mount and when effectiveTheme updates
  useEffect(() => {
    const current = getInitialBrandingByHostname(ssrHost);
    setBranding((prev) => (prev?.company_code === current?.company_code && prev?.primary_colour ? prev : current));
    applyThemeTokensToDOM(effectiveTheme, current);
  }, [effectiveTheme, ssrHost]);

  // Listen for dynamic /companies/branding API updates so DB color changes apply live
  useEffect(() => {
    if (typeof window === "undefined") return;
    const handleBrandingUpdated = (e: Event) => {
      const detail = (e as CustomEvent<CompanyBrandingData>).detail;
      if (detail?.company_code) {
        setBranding(detail);
        applyThemeTokensToDOM(effectiveTheme, detail);
      }
    };
    window.addEventListener("p2p_branding_updated", handleBrandingUpdated);
    return () => window.removeEventListener("p2p_branding_updated", handleBrandingUpdated);
  }, [effectiveTheme]);

  // Recalculate effective theme whenever mode or timezone changes
  useEffect(() => {
    const newEffective = resolveEffectiveTheme(themeMode, timezone);
    setEffectiveTheme(newEffective);
    const current = getInitialBrandingByHostname();
    setBranding(current);
    applyThemeTokensToDOM(newEffective, current);
  }, [themeMode, timezone]);

  // Pure local storage preference initialization - no timers, no auto-fetching on mount
  useEffect(() => {
    if (typeof window !== "undefined") {
      const savedTheme = localStorage.getItem("pay2pay_theme_mode") as ThemeMode | null;
      if (savedTheme && ["AUTO", "LIGHT", "DARK"].includes(savedTheme)) {
        setThemeModeState(savedTheme);
      }
    }
  }, []);

  // Update Theme Preference & Persist to Backend + LocalStorage
  const setThemeMode = useCallback(
    async (newMode: ThemeMode) => {
      setThemeModeState(newMode);

      const newEffective = resolveEffectiveTheme(newMode, timezone);
      setEffectiveTheme(newEffective);
      const current = getInitialBrandingByHostname();
      setBranding(current);
      applyThemeTokensToDOM(newEffective, current);

      if (typeof window !== "undefined") {
        localStorage.setItem("pay2pay_theme_mode", newMode);
      }

      // Persist to backend API
      try {
        await fetch("/api/v1/session/settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ theme_mode: newMode, timezone }),
        });
      } catch (e) {
        console.error("Failed to persist theme mode to database via API:", e);
      }
    },
    [timezone]
  );

  const setTimezone = useCallback((tz: string) => {
    setTimezoneState(tz);
  }, []);

  const muiTheme = useMemo(
    () => createMuiThemeForEffectiveTheme(effectiveTheme, branding),
    [effectiveTheme, branding]
  );

  return (
    <ThemeContext.Provider
      value={{
        themeMode,
        effectiveTheme,
        timezone,
        setThemeMode,
        setTimezone,
        isAuto: themeMode === "AUTO",
      }}
    >
      <MuiThemeProvider theme={muiTheme}>
        <CssBaseline />
        {children}
      </MuiThemeProvider>
    </ThemeContext.Provider>
  );
};

const DEFAULT_THEME_FALLBACK: ThemeContextType = {
  themeMode: "LIGHT",
  effectiveTheme: "light",
  timezone: DEFAULT_TIMEZONE,
  setThemeMode: async () => {},
  setTimezone: () => {},
  isAuto: false,
};

export const useTheme = (): ThemeContextType => {
  const context = useContext(ThemeContext);
  if (!context) {
    return DEFAULT_THEME_FALLBACK;
  }
  return context;
};
