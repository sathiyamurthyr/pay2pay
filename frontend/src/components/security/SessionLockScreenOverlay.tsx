"use client";

import React, { useState, useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import {
  ShieldAlert,
  LogOut,
  RefreshCw,
  Image as ImageIcon,
  Sparkles,
  Lock,
  Delete,
  ShieldCheck,
  Clock,
} from "lucide-react";
import { useSessionSecurity } from "@/context/SessionSecurityProvider";
import { useWalletSync } from "@/context/WalletSyncProvider";
import { useTheme } from "@/context/ThemeContext";
import { resolvePortalRoute } from "@/lib/portal-resolver";
import { BlurHashCanvas } from "@/components/ui/blurhash-canvas";
import { KNOWN_BLURHASHES } from "@/lib/blurhash";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { generateRandomizedKeypadDigits } from "@/lib/secure-keypad";

// Curated Collection of 4K FinTech, Architectural & Deep Abstract Wallpapers with BlurHashes
const CURATED_4K_WALLPAPERS = [
  {
    url: "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=3840&q=85",
    title: "Quantum Circuit Core",
    location: "Global Data Center",
    blurhash: "L69tAee-ROs:0ya|oga|jtfQWBfQ",
  },
  {
    url: "https://images.unsplash.com/photo-1451187580459-43490279c0fa?auto=format&fit=crop&w=3840&q=85",
    title: "Interconnected Satellite Network",
    location: "Orbital Space",
    blurhash: "L33bm@fQRiayWAayayfQ9Dayj]fQ",
  },
  {
    url: "https://images.unsplash.com/photo-1486406146926-c627a92ad1ab?auto=format&fit=crop&w=3840&q=85",
    title: "Metropolitan Financial District",
    location: "Tokyo, Japan",
    blurhash: "LuFsDPWBRjkC.9j[Rjj[fkj]ayWB",
  },
  {
    url: "https://images.unsplash.com/photo-1507679799987-c73779587ccf?auto=format&fit=crop&w=3840&q=85",
    title: "Enterprise Capital Tower",
    location: "Frankfurt, Germany",
    blurhash: "LDBzObWB.Sj[j[fPadax-;WBjsfQ",
  },
  {
    url: "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?auto=format&fit=crop&w=3840&q=85",
    title: "Midnight Obsidian Fluidity",
    location: "Abstract Geometry",
    blurhash: "LfH1ytylR}e:[qwca_a{JQf9jta|",
  },
  {
    url: "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?auto=format&fit=crop&w=3840&q=85",
    title: "Cybernetic Data Matrix",
    location: "Secure Node",
    blurhash: "L12izgp=gJfQkTfQayayVvafayfQ",
  },
  {
    url: "https://images.unsplash.com/photo-1550745165-9bc0b252726f?auto=format&fit=crop&w=3840&q=85",
    title: "High-Throughput Node Hub",
    location: "FinTech Exchange",
    blurhash: "LO9j7}NuRKo1WTf6fRfRM@jtfmWV",
  },
  {
    url: "https://images.unsplash.com/photo-1579546929518-9e396f3cc809?auto=format&fit=crop&w=3840&q=85",
    title: "Prismatic Aurora Horizon",
    location: "Reykjavik, Iceland",
    blurhash: "L~NvP_rYeCja|pazWWfQafWpa|a{",
  },
  {
    url: "https://images.unsplash.com/photo-1519681393784-d120267933ba?auto=format&fit=crop&w=3840&q=85",
    title: "Alpine Starfield Starlight",
    location: "Zermatt, Switzerland",
    blurhash: "LWAmobxGfPfRj^fQayay4,Naazay",
  },
  {
    url: "https://images.unsplash.com/photo-1514565131-fce0801e5785?auto=format&fit=crop&w=3840&q=85",
    title: "Obsidian Twilight Cityscape",
    location: "Chicago, USA",
    blurhash: "LvCuA6fRayfQk]fQayfQNbayayay",
  },
];

export const SessionLockScreenOverlay: React.FC = () => {
  const { sessionState, unlockSession, lockedAt, mpinLength } = useSessionSecurity();
  const requiredPinLength = mpinLength === 6 ? 6 : 4;
  const { walletData } = useWalletSync();
  const { effectiveTheme } = useTheme();
  const branding = useCompanyBranding();

  const [mounted, setMounted] = useState<boolean>(false);
  const [pin, setPin] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [currentTime, setCurrentTime] = useState<Date>(new Date());
  const [keypadDigits, setKeypadDigits] = useState<string[]>(() => generateRandomizedKeypadDigits());

  // 3-Attempt Security Failure Tracking
  const MAX_FAILED_ATTEMPTS = 3;
  const [failedAttempts, setFailedAttempts] = useState<number>(() => {
    if (typeof window !== "undefined") {
      const stored = sessionStorage.getItem("p2p_workstation_failed_attempts");
      return stored ? parseInt(stored, 10) || 0 : 0;
    }
    return 0;
  });

  // 4K Dynamic Wallpaper State
  const [currentWallpaperIndex, setCurrentWallpaperIndex] = useState<number>(0);
  const [wallpaperLoaded, setWallpaperLoaded] = useState<boolean>(false);
  const [imageError, setImageError] = useState<boolean>(false);
  const [isRotating, setIsRotating] = useState<boolean>(false);

  const inputRef = useRef<HTMLInputElement>(null);
  const pinRef = useRef<string>("");
  const isVerifyingRef = useRef<boolean>(false);
  const isLocked = sessionState === "LOCKED";

  // Automatically attempt fullscreen on lock and on valid user interaction if exited while locked
  useEffect(() => {
    if (!isLocked || typeof document === "undefined") return;

    const isCurrentlyFullscreen = () =>
      Boolean(
        document.fullscreenElement ||
          (document as any).webkitFullscreenElement ||
          (document as any).mozFullScreenElement ||
          (document as any).msFullscreenElement
      );

    const tryEnterFullscreen = async () => {
      if (isCurrentlyFullscreen()) return;
      const rootEl = document.documentElement as any;
      const reqFn =
        rootEl?.requestFullscreen ||
        rootEl?.webkitRequestFullscreen ||
        rootEl?.mozRequestFullScreen ||
        rootEl?.msRequestFullscreen;
      if (typeof reqFn !== "function") return;
      try {
        await reqFn.call(rootEl);
      } catch {
        // Browser blocked fullscreen without gesture or denied; keep lock screen visible without popup
      }
    };

    tryEnterFullscreen();

    const handleUserGestureReenter = () => {
      if (isLocked && !isCurrentlyFullscreen()) {
        tryEnterFullscreen();
      }
    };

    const handleFullscreenChange = () => {
      if (isLocked && !isCurrentlyFullscreen()) {
        document.addEventListener("pointerdown", handleUserGestureReenter, { once: true });
        document.addEventListener("keydown", handleUserGestureReenter, { once: true });
      }
    };

    document.addEventListener("fullscreenchange", handleFullscreenChange);
    document.addEventListener("webkitfullscreenchange", handleFullscreenChange);

    return () => {
      document.removeEventListener("fullscreenchange", handleFullscreenChange);
      document.removeEventListener("webkitfullscreenchange", handleFullscreenChange);
      document.removeEventListener("pointerdown", handleUserGestureReenter);
      document.removeEventListener("keydown", handleUserGestureReenter);
    };
  }, [isLocked]);

  // Mount tracking for SSR hydration safety & React Portal
  useEffect(() => {
    setMounted(true);
  }, []);

  // Pick a random 4K wallpaper every time screen locks
  useEffect(() => {
    if (isLocked) {
      const randomIndex = Math.floor(Math.random() * CURATED_4K_WALLPAPERS.length);
      setCurrentWallpaperIndex(randomIndex);
      setWallpaperLoaded(false);
      setImageError(false);
    }
  }, [isLocked]);

  // Live clock timer (updates every 1s)
  useEffect(() => {
    if (!isLocked) return;
    const clockInterval = setInterval(() => {
      setCurrentTime(new Date());
    }, 1000);
    return () => clearInterval(clockInterval);
  }, [isLocked]);

  // Auto-focus PIN input & generate fresh CSPRNG keypad layout when screen locks; clear PIN/errors on unlock or unmount
  useEffect(() => {
    if (isLocked) {
      isVerifyingRef.current = false;
      setIsLoading(false);
      pinRef.current = "";
      setPin("");
      setErrorMsg("");
      setKeypadDigits(generateRandomizedKeypadDigits());
      const timer = setTimeout(() => {
        inputRef.current?.focus();
      }, 150);
      return () => {
        clearTimeout(timer);
        pinRef.current = "";
        setPin("");
      };
    } else {
      isVerifyingRef.current = false;
      setIsLoading(false);
      pinRef.current = "";
      setPin("");
      setErrorMsg("");
      setFailedAttempts(0);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem("p2p_workstation_failed_attempts");
      }
    }
  }, [isLocked, lockedAt]);

  // Keyboard & Copy Protection while screen is locked
  useEffect(() => {
    if (!isLocked) return;

    const preventDefaultAction = (e: Event) => e.preventDefault();
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && ["c", "v", "x", "p", "u", "s"].includes(e.key.toLowerCase())) {
        e.preventDefault();
      }
    };

    document.addEventListener("contextmenu", preventDefaultAction);
    document.addEventListener("copy", preventDefaultAction);
    document.addEventListener("cut", preventDefaultAction);
    document.addEventListener("paste", preventDefaultAction);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("contextmenu", preventDefaultAction);
      document.removeEventListener("copy", preventDefaultAction);
      document.removeEventListener("cut", preventDefaultAction);
      document.removeEventListener("paste", preventDefaultAction);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isLocked]);

  if (!isLocked) return null;

  // Cycle to next wallpaper on demand with smooth rotation
  const handleNextWallpaper = (e: React.MouseEvent) => {
    e.stopPropagation();
    setIsRotating(true);
    setTimeout(() => setIsRotating(false), 600);
    setImageError(false);
    setWallpaperLoaded(false);
    setCurrentWallpaperIndex((prev) => (prev + 1) % CURATED_4K_WALLPAPERS.length);
  };

  // Format Elapsed Lock Duration (e.g. 00:42)
  const formatLockDuration = () => {
    const lockTs = Number(lockedAt) || currentTime.getTime();
    const elapsedSeconds = Math.max(0, Math.floor((currentTime.getTime() - lockTs) / 1000));
    const mins = Math.floor(elapsedSeconds / 60);
    const secs = elapsedSeconds % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  };

  // Format Date & Time safely
  const formattedDate = currentTime.toLocaleDateString("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "short",
    year: "numeric",
  });

  const formattedTime = currentTime.toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  });

  // Dynamic Company & Retailer Metadata from authenticated session and tenant branding
  let savedUserInfo: any = null;
  if (typeof window !== "undefined") {
    try {
      const uStr = localStorage.getItem("user_info") || localStorage.getItem("pay2pay_user_data");
      if (uStr) savedUserInfo = JSON.parse(uStr);
    } catch {}
  }

  const currentHost = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
  const isSmsPay =
    branding?.company_code === "SMSPAY" ||
    currentHost.includes("smspay");
  const isNear4You =
    branding?.company_code === "NEAR4YOU" ||
    currentHost.includes("near4you");
  const isPay2Pay =
    branding?.company_code === "PAY2PAY" ||
    currentHost.includes("pay2pay") ||
    (!isSmsPay && !isNear4You);

  const brandDisplayName = branding?.display_name || (isSmsPay ? "SMSPAY" : isNear4You ? "Near4You" : "Pay2Pay");
  const brandMonogram = branding?.short_name || (isSmsPay ? "SMSP" : isNear4You ? "N4U" : "P2P");
  const brandPrimary = branding?.primary_colour || (isSmsPay ? "#059669" : isNear4You ? "#A20A3A" : "#2563EB");
  const brandSecondary = branding?.secondary_colour || (isSmsPay ? "#047857" : isNear4You ? "#EDC11E" : "#1E40AF");
  const brandLogo =
    isSmsPay
      ? "/branding/smspay-mark.svg"
      : isNear4You
      ? (branding?.logo_url || "/branding/logo.svg")
      : (branding?.logo_url || "/branding/pay2pay-logo.png");

  const companyName =
    (walletData as any)?.company_name ||
    savedUserInfo?.company_name ||
    branding?.company_name ||
    branding?.display_name ||
    "Enterprise Portal";
  const retailerName = (walletData as any)?.owner_name || (walletData as any)?.retailer_name || savedUserInfo?.full_name || savedUserInfo?.name || "";
  const retailerCode = (walletData as any)?.retailer_code || savedUserInfo?.retailer_code || (typeof window !== "undefined" ? localStorage.getItem("p2p_active_retailer_id") : null) || "";
  const currentWallpaper = CURATED_4K_WALLPAPERS[currentWallpaperIndex] || CURATED_4K_WALLPAPERS[0];

  // Automatic MPIN Verification (single API call when final digit is entered)
  const triggerMpinVerification = async (candidatePin: string) => {
    const cleanPin = candidatePin.replace(/\D/g, "").slice(0, requiredPinLength);
    if (cleanPin.length !== requiredPinLength) {
      inputRef.current?.focus();
      return;
    }
    if (isVerifyingRef.current) {
      return;
    }

    isVerifyingRef.current = true;
    setIsLoading(true);
    setErrorMsg("");

    try {
      const result = await unlockSession(cleanPin);

      if (result.success) {
        setFailedAttempts(0);
        if (typeof window !== "undefined") {
          sessionStorage.removeItem("p2p_workstation_failed_attempts");
        }
        pinRef.current = "";
        setPin("");
        setErrorMsg("");
        return;
      }

      if ((result as any)?.lockedOut) {
        setErrorMsg(result.message || "Transaction PIN is locked due to repeated incorrect attempts.");
        pinRef.current = "";
        setPin("");
        setKeypadDigits(generateRandomizedKeypadDigits());
        return;
      }

      // Increment incorrect attempt counter
      const currentAttempts = failedAttempts + 1;
      setFailedAttempts(currentAttempts);
      if (typeof window !== "undefined") {
        sessionStorage.setItem("p2p_workstation_failed_attempts", String(currentAttempts));
      }

      // On 3rd incorrect attempt: immediately logout and redirect to login
      if (currentAttempts >= MAX_FAILED_ATTEMPTS) {
        if (typeof window !== "undefined") {
          sessionStorage.removeItem("p2p_workstation_failed_attempts");
        }
        handleLogout();
        return;
      }

      setErrorMsg((result as any)?.message || "Incorrect security MPIN. Please try again.");
      pinRef.current = "";
      setPin("");
      setKeypadDigits(generateRandomizedKeypadDigits());
      setTimeout(() => {
        inputRef.current?.focus();
      }, 50);
    } finally {
      isVerifyingRef.current = false;
      setIsLoading(false);
    }
  };

  // Auto-verify immediately when final digit is entered (blocks extra input while verifying)
  const updatePinAndAutoVerify = (rawVal: string) => {
    if (isVerifyingRef.current || isLoading) return;
    const clean = rawVal.replace(/\D/g, "").slice(0, requiredPinLength);
    pinRef.current = clean;
    setPin(clean);
    setErrorMsg("");
    if (clean.length === requiredPinLength) {
      void triggerMpinVerification(clean);
    }
  };

  const handleKeypadDigit = (digit: string) => {
    if (isVerifyingRef.current || isLoading) return;
    if (pinRef.current.length >= requiredPinLength) return;
    updatePinAndAutoVerify(`${pinRef.current}${digit}`);
  };

  const handleKeypadBackspace = () => {
    if (isVerifyingRef.current || isLoading) return;
    setErrorMsg("");
    const next = pinRef.current.slice(0, -1);
    pinRef.current = next;
    setPin(next);
    inputRef.current?.focus();
  };

  const handleKeypadClear = () => {
    if (isVerifyingRef.current || isLoading) return;
    setErrorMsg("");
    pinRef.current = "";
    setPin("");
    inputRef.current?.focus();
  };

  // Authoritative Session Termination & Logout (Used for 3-attempt lockout and LOGOUT button)
  const handleLogout = () => {
    try {
      const cookiesToClear = [
        "p2p_access_token",
        "pay2pay_access_token",
        "pay2pay_auth_token",
        "p2p_user_role",
        "pay2pay_user_role",
        "p2p_session_locked",
        "p2p_session_locked_at",
        "p2p_session_last_active",
        "p2p_session_start_time",
        "p2p_session_id",
        "pay2pay_user_data",
        "user_info",
        "token",
        "access_token",
        "p2p_active_retailer_id",
      ];
      cookiesToClear.forEach((cookieName) => {
        document.cookie = `${cookieName}=; path=/; max-age=0; expires=Thu, 01 Jan 1970 00:00:00 GMT`;
        try {
          document.cookie = `${cookieName}=; path=/; domain=${window.location.hostname}; max-age=0; expires=Thu, 01 Jan 1970 00:00:00 GMT`;
        } catch {}
      });
      localStorage.removeItem("pay2pay_access_token");
      localStorage.removeItem("pay2pay_auth_token");
      localStorage.removeItem("p2p_access_token");
      localStorage.removeItem("p2p_session_locked");
      localStorage.removeItem("p2p_session_locked_at");
      localStorage.removeItem("p2p_session_last_active");
      localStorage.removeItem("p2p_session_start_time");
      localStorage.removeItem("pay2pay_user_data");
      localStorage.removeItem("user_info");
      sessionStorage.removeItem("p2p_workstation_failed_attempts");

      if ("BroadcastChannel" in window) {
        try {
          const authChannel = new BroadcastChannel("p2p_session_auth_channel");
          authChannel.postMessage({ type: "GLOBAL_LOGOUT", timestamp: Date.now() });
          authChannel.close();
        } catch {}
        try {
          const lockChannel = new BroadcastChannel("p2p_session_lock_channel");
          lockChannel.postMessage({ type: "BROADCAST_TERMINATE", reason: "max_pin_attempts" });
          lockChannel.close();
        } catch {}
      }

      fetch("/api/v1/auth/enterprise/logout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ device_info: typeof navigator !== "undefined" ? navigator.userAgent : "Browser" }),
      }).catch(() => {});
      fetch("/api/v1/auth/logout", { method: "POST" }).catch(() => {});
    } catch (e) {}

    try {
      const rawRole = (typeof window !== "undefined" ? localStorage.getItem("p2p_user_role") : null) || "RETAILER";
      const portalConfig = resolvePortalRoute(rawRole);
      window.location.href = portalConfig.login;
    } catch (e) {
      window.location.href = "/retailer/login";
    }
  };

  const isLight = effectiveTheme === "light";

  const overlayContent = (
    <div
      id="pay2pay-session-lockscreen-root"
      className="fixed inset-0 z-[9999999] flex flex-col items-center justify-center p-4 sm:p-6 select-none overflow-y-auto overflow-x-hidden transition-all duration-300"
      style={{
        minHeight: "100vh",
        minWidth: "100vw",
        zIndex: 9999999,
      }}
    >
      {/* KEYFRAME & ANIMATION INJECTIONS */}
      <style>{`
        @keyframes subtlePulse {
          0%, 100% { transform: scale(1); box-shadow: 0 0 12px rgba(245, 158, 11, 0.22); }
          50% { transform: scale(1.03); box-shadow: 0 0 20px rgba(245, 158, 11, 0.4); }
        }
        @keyframes cardEnter {
          from { opacity: 0; transform: scale(0.97) translateY(10px); }
          to { opacity: 1; transform: scale(1) translateY(0); }
        }
        .animate-card-enter {
          animation: cardEnter 0.3s cubic-bezier(0.16, 1, 0.3, 1) forwards;
        }
        .animate-subtle-pulse {
          animation: subtlePulse 3s infinite ease-in-out;
        }
        @media (prefers-reduced-motion: reduce) {
          .animate-card-enter,
          .animate-subtle-pulse {
            animation: none !important;
            transition: none !important;
          }
        }
        .gold-gradient-text {
          background: linear-gradient(135deg, #FEF08A 0%, #FBBF24 50%, #F59E0B 100%);
          -webkit-background-clip: text;
          -webkit-text-fill-color: transparent;
        }
      `}</style>

      {/* ── 1. DYNAMIC 4K WALLPAPER BACKGROUND WITH BLURHASH PLACEHOLDER ── */}
      <div className="fixed inset-0 z-0 bg-[#0B0F19] overflow-hidden pointer-events-none">
        {/* Instant 0ms BlurHash Canvas Placeholder (fades out once image loads) */}
        <div
          className={`absolute inset-0 z-0 transition-opacity duration-700 ${
            wallpaperLoaded ? "opacity-0" : "opacity-80"
          }`}
        >
          <BlurHashCanvas
            blurhash={currentWallpaper.blurhash || KNOWN_BLURHASHES.DARK_GRADIENT}
            width={32}
            height={32}
          />
        </div>

        {/* 4K High-Res Sharp Wallpaper Image */}
        {!imageError && (
          <img
            key={currentWallpaper.url}
            src={currentWallpaper.url}
            alt={currentWallpaper.title}
            onLoad={() => setWallpaperLoaded(true)}
            onError={() => setImageError(true)}
            className={`relative z-10 w-full h-full object-cover object-center transition-opacity duration-700 ease-out ${
              wallpaperLoaded ? "opacity-100" : "opacity-0"
            }`}
          />
        )}

        {/* Subtle Edge Vignette Only (keeps wallpaper sharp and clearly visible) */}
        <div className="absolute inset-0 z-10 bg-gradient-to-b from-black/25 via-black/10 to-black/35 pointer-events-none" />
      </div>

      {/* ── 2. WALLPAPER INFO & SWITCHER BADGE (TOP-RIGHT) ── */}
      <div className="fixed top-3 right-3 sm:top-5 sm:right-5 z-30 flex items-center gap-2">
        <div className="hidden sm:flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-black/55 border border-white/20 text-slate-100 text-[11px] backdrop-blur-md shadow-lg">
          <ImageIcon className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          <span className="font-semibold text-white">{currentWallpaper.title}</span>
          <span className="text-white/40">·</span>
          <span className="text-slate-200 font-medium">{currentWallpaper.location}</span>
        </div>
        <button
          type="button"
          onClick={handleNextWallpaper}
          title="Change 4K Wallpaper"
          className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-black/55 hover:bg-black/75 border border-amber-400/50 hover:border-amber-300 text-amber-200 hover:text-white text-xs font-bold backdrop-blur-md transition-all shadow-lg active:scale-95 cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-amber-400 transition-transform duration-500 shrink-0 ${isRotating ? "rotate-180" : ""}`} />
          <span className="hidden sm:inline font-bold">Change Wallpaper</span>
        </button>
      </div>

      {/* ── 3. MAIN FROSTED GLASS WORKSTATION LOCK CARD ── */}
      <div
        className="animate-card-enter relative z-20 my-auto w-full max-w-[440px] text-center p-5 sm:p-6 overflow-hidden transition-all duration-300 rounded-[24px] border shadow-2xl"
        style={{
          backgroundColor: "rgba(12, 15, 22, 0.78)",
          backdropFilter: "blur(20px) saturate(160%)",
          WebkitBackdropFilter: "blur(20px) saturate(160%)",
          borderColor: "rgba(245, 158, 11, 0.32)",
          boxShadow: `0 24px 64px rgba(0, 0, 0, 0.65), 0 0 28px ${brandPrimary}30, inset 0 1px 0 rgba(255, 255, 255, 0.14)`,
        }}
      >
        {/* Company-Themed Top Accent Highlight Line */}
        <div
          className="absolute inset-x-0 top-0 h-[2px] pointer-events-none"
          style={{
            background: `linear-gradient(90deg, transparent 0%, ${brandPrimary} 35%, #FBBF24 65%, transparent 100%)`,
          }}
        />

        {/* ══════════════════════════════════════════════════════════════════════ */}
        {/* ── TOP SECTION: SECURITY / UNLOCK (PRIMARY ACTION AREA) ──────────── */}
        {/* ══════════════════════════════════════════════════════════════════════ */}
        <div className="flex flex-col items-center justify-center text-center mb-3">
          {/* Glowing Lock Icon */}
          <div className="w-10 h-10 rounded-2xl bg-amber-500/15 border border-amber-400/40 flex items-center justify-center animate-subtle-pulse mb-2">
            <Lock className="w-5 h-5 text-amber-400 drop-shadow-[0_0_8px_rgba(245,158,11,0.55)]" />
          </div>

          {/* 1. Workstation Locked Title */}
          <h1 className="text-xl sm:text-2xl font-black tracking-tight text-white flex items-center justify-center gap-2">
            <span>Workstation Locked</span>
          </h1>

          {/* 2. Dynamic Configured MPIN Length Subtitle */}
          <p className="text-xs sm:text-[13px] font-medium text-slate-300 mt-1">
            Enter your {requiredPinLength}-digit MPIN to unlock automatically
          </p>
        </div>

        {/* PIN Indicator Dots -> PIN Input -> Auto-Verify Status -> Numeric Keypad */}
        <form onSubmit={(e) => e.preventDefault()} className="space-y-3">
          {/* PIN Indicator Dots (supports 4 or 6 digits dynamically) */}
          <div className="flex items-center justify-center gap-3 mb-0.5" data-testid="lock-pin-dots">
            {Array.from({ length: requiredPinLength }).map((_, idx) => {
              const isFilled = pin.length > idx;
              return (
                <div
                  key={idx}
                  className={`w-3.5 h-3.5 rounded-full border transition-all duration-200 ${
                    isFilled
                      ? "bg-gradient-to-br from-[#FEF08A] to-[#F59E0B] border-[#FEF08A] scale-110 shadow-lg shadow-amber-500/60 ring-2 ring-amber-400/30"
                      : "bg-white/10 border-white/30"
                  }`}
                />
              );
            })}
          </div>

          {/* MPIN Input Box */}
          <div className="relative">
            <input
              ref={inputRef}
              id="screen-lock-pin-input"
              type="password"
              inputMode="numeric"
              pattern="[0-9]*"
              autoComplete="off"
              maxLength={requiredPinLength}
              disabled={isLoading}
              readOnly={isLoading}
              value={pin}
              onChange={(e) => updatePinAndAutoVerify(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  handleKeypadClear();
                }
              }}
              placeholder={`Enter ${requiredPinLength}-Digit MPIN`}
              aria-label={`Enter ${requiredPinLength}-Digit MPIN`}
              style={{
                backgroundColor: "rgba(8, 11, 17, 0.9)",
                border: failedAttempts > 0 ? "1.5px solid rgba(245, 158, 11, 0.6)" : "1.5px solid rgba(245, 158, 11, 0.35)",
                color: "#FFFFFF",
              }}
              className="w-full h-11 px-4 focus:border-amber-400 focus:ring-2 focus:ring-amber-400/40 rounded-xl text-center text-lg font-mono font-black tracking-[0.45em] outline-none transition-all placeholder:tracking-normal placeholder:font-sans placeholder:font-semibold placeholder:text-slate-400 placeholder:text-xs shadow-inner disabled:opacity-60 disabled:cursor-wait"
            />
          </div>

          {/* Loading Indicator while backend verification runs */}
          {isLoading && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-center justify-center gap-2 py-1 text-xs font-bold text-amber-300"
            >
              <div className="w-4 h-4 border-2 border-amber-400/30 border-t-amber-300 rounded-full animate-spin shrink-0" />
              <span>Verifying MPIN...</span>
            </div>
          )}

          {/* Error Message Display if failed attempt */}
          {errorMsg && !isLoading && (
            <p role="alert" className="text-[11.5px] font-bold text-rose-400 text-center">
              {errorMsg}
            </p>
          )}

          {/* Randomized Numeric MPIN Keypad (no Submit/Unlock button — auto-verifies on final digit) */}
          <div
            className="grid grid-cols-3 gap-2 pt-0.5"
            data-testid="lock-mpin-keypad"
            role="group"
            aria-label="Randomized numeric PIN keypad"
          >
            {keypadDigits.slice(0, 9).map((digit, slotIdx) => (
              <button
                key={`slot-${slotIdx}`}
                type="button"
                disabled={isLoading}
                data-testid={`lock-key-${digit}`}
                aria-label={`Enter digit ${digit}`}
                onClick={() => handleKeypadDigit(digit)}
                className="h-9 sm:h-10 rounded-xl bg-white/[0.06] hover:bg-amber-500/20 border border-white/15 hover:border-amber-400/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400/70 text-white font-mono font-bold text-base transition-all active:scale-95 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer touch-manipulation select-none"
              >
                {digit}
              </button>
            ))}

            <button
              type="button"
              disabled={isLoading || pin.length === 0}
              data-testid="lock-key-clear"
              aria-label="Clear MPIN"
              onClick={handleKeypadClear}
              className="h-9 sm:h-10 rounded-xl bg-white/[0.04] hover:bg-rose-950/50 border border-white/15 hover:border-rose-400/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400/70 text-slate-300 hover:text-rose-200 font-bold text-xs uppercase tracking-wider transition-all active:scale-95 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer touch-manipulation select-none"
            >
              Clear
            </button>

            <button
              key="slot-9"
              type="button"
              disabled={isLoading}
              data-testid={`lock-key-${keypadDigits[9]}`}
              aria-label={`Enter digit ${keypadDigits[9]}`}
              onClick={() => handleKeypadDigit(keypadDigits[9])}
              className="h-9 sm:h-10 rounded-xl bg-white/[0.06] hover:bg-amber-500/20 border border-white/15 hover:border-amber-400/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400/70 text-white font-mono font-bold text-base transition-all active:scale-95 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer touch-manipulation select-none"
            >
              {keypadDigits[9]}
            </button>

            <button
              type="button"
              disabled={isLoading || pin.length === 0}
              data-testid="lock-key-backspace"
              aria-label="Backspace"
              onClick={handleKeypadBackspace}
              className="h-9 sm:h-10 rounded-xl bg-white/[0.04] hover:bg-amber-500/20 border border-white/15 hover:border-amber-400/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400/70 text-slate-200 hover:text-amber-200 flex items-center justify-center transition-all active:scale-95 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer touch-manipulation select-none"
            >
              <Delete className="w-4 h-4" />
            </button>
          </div>

          {/* LOGOUT Button (no Unlock/Submit button) */}
          <div className="pt-0.5">
            <button
              type="button"
              onClick={handleLogout}
              disabled={isLoading}
              title="Terminate session and return to login"
              className="w-full h-10 px-4 rounded-xl text-xs font-black uppercase tracking-wider transition-all flex items-center justify-center gap-2 border bg-white/[0.07] hover:bg-rose-950/50 text-slate-100 hover:text-rose-200 border-white/15 hover:border-rose-500/60 active:scale-[0.98] disabled:opacity-50 cursor-pointer shadow-md"
            >
              <LogOut className="w-4 h-4 text-rose-400 shrink-0" />
              <span>LOGOUT</span>
            </button>
          </div>
        </form>

        {/* Elegant Glass Divider Line */}
        <div className="w-full h-px my-3.5 bg-gradient-to-r from-transparent via-amber-500/25 to-transparent" />

        {/* ══════════════════════════════════════════════════════════════════════ */}
        {/* ── BOTTOM SECTION: ACCOUNT / SESSION INFORMATION ─────────────────── */}
        {/* ══════════════════════════════════════════════════════════════════════ */}
        <div className="space-y-2.5 text-left">
          {/* 1. Account & Store Information Card (P2P Branding + Sathus Pay Store + Retailer Portal + Retailer Details) */}
          <div
            className="rounded-2xl p-2.5 flex items-center justify-between gap-3 backdrop-blur-md"
            style={{
              backgroundColor: "rgba(255, 255, 255, 0.03)",
              border: "1px solid rgba(245, 158, 11, 0.18)",
              boxShadow: "0 4px 16px rgba(0, 0, 0, 0.25)",
            }}
          >
            {/* Left: Dynamic Domain Branding & Store Name */}
            <div className="flex items-center gap-2.5 min-w-0">
              <div
                className="w-9 h-9 rounded-xl p-0.5 shadow-md shrink-0 flex items-center justify-center"
                style={{
                  background: `linear-gradient(135deg, ${brandPrimary} 0%, ${brandSecondary} 100%)`,
                  boxShadow: `0 2px 10px ${brandPrimary}40`,
                }}
              >
                <div className="w-full h-full rounded-[10px] flex items-center justify-center bg-white/95 border border-white/40 overflow-hidden p-0.5">
                  {brandLogo ? (
                    <img
                      src={brandLogo}
                      alt={brandDisplayName}
                      className="w-full h-full object-contain"
                      onError={(e) => {
                        (e.currentTarget as HTMLElement).style.display = "none";
                        const fallback = e.currentTarget.parentElement?.querySelector(".brand-monogram-fallback");
                        if (fallback) (fallback as HTMLElement).style.display = "flex";
                      }}
                    />
                  ) : null}
                  <span
                    className={`brand-monogram-fallback ${brandLogo ? "hidden" : "flex"} text-[11px] font-black tracking-tight`}
                    style={{ color: brandPrimary }}
                  >
                    {brandMonogram}
                  </span>
                </div>
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-1">
                  <h2 className="text-xs font-black truncate gold-gradient-text">
                    {companyName}
                  </h2>
                  <Sparkles className="w-3 h-3 text-amber-400 shrink-0" />
                </div>
                <p className="text-[9.5px] font-bold tracking-widest uppercase text-slate-300 truncate">
                  RETAILER BUSINESS PORTAL
                </p>
              </div>
            </div>

            {/* Right: Retailer Profile Pill (Retailer Name & Retailer ID) */}
            <div className="flex items-center gap-2 px-2.5 py-1 rounded-xl bg-white/[0.04] border border-white/10 shrink-0">
              <div className="w-6 h-6 rounded-full bg-gradient-to-br from-[#FEF08A] to-[#F59E0B] flex items-center justify-center text-slate-950 font-black text-[10px] shrink-0 shadow-sm shadow-amber-500/30">
                {retailerName ? String(retailerName).charAt(0).toUpperCase() : "S"}
              </div>
              <div className="text-right">
                <p className="text-[11px] font-bold text-white leading-tight truncate max-w-[110px]">
                  {retailerName}
                </p>
                <p className="text-[9.5px] font-mono font-bold text-amber-300 leading-tight">
                  {retailerCode}
                </p>
              </div>
            </div>
          </div>

          {/* 2. Date, Time & Locked Duration Cards */}
          <div className="grid grid-cols-2 gap-2">
            {/* Current Date & Time */}
            <div
              className="rounded-xl px-3 py-2 flex flex-col justify-center"
              style={{
                backgroundColor: "rgba(255, 255, 255, 0.02)",
                border: "1px solid rgba(255, 255, 255, 0.12)",
              }}
            >
              <span className="text-[9.5px] font-semibold uppercase tracking-wider text-slate-300 truncate">
                {formattedDate}
              </span>
              <span className="text-sm font-mono font-black tracking-wider text-amber-300 mt-0.5">
                {formattedTime}
              </span>
            </div>

            {/* Locked Duration */}
            <div
              className="rounded-xl px-3 py-2 flex flex-col justify-center"
              style={{
                backgroundColor: "rgba(245, 158, 11, 0.05)",
                border: "1px solid rgba(245, 158, 11, 0.2)",
              }}
            >
              <div className="flex items-center gap-1 text-[9.5px] font-semibold text-amber-200/90">
                <Clock className="w-3 h-3 text-amber-400 shrink-0" />
                <span>Locked Duration</span>
              </div>
              <span className="text-sm font-mono font-black tracking-wider text-amber-400 mt-0.5">
                {formatLockDuration()}
              </span>
            </div>
          </div>

          {/* 3. Security Notice & Dynamic Attempt Tracking */}
          <div
            className={`p-2.5 rounded-xl text-xs transition-all backdrop-blur-md flex flex-col gap-1 border ${
              failedAttempts > 0
                ? "bg-amber-500/10 border-amber-500/40 text-amber-200 shadow-sm"
                : "bg-slate-800/40 border-slate-700/60 text-slate-300"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <ShieldAlert className={`w-3.5 h-3.5 shrink-0 ${failedAttempts > 0 ? "text-amber-400" : "text-amber-400/90"}`} />
                <span className="font-bold text-[11px] leading-tight">
                  {failedAttempts > 0 ? (
                    <span className="text-amber-300 font-bold">Incorrect Security PIN</span>
                  ) : (
                    <span className="text-amber-300 font-bold">Security Notice</span>
                  )}
                </span>
              </div>

              {failedAttempts > 0 && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-black bg-amber-500/20 border border-amber-400/40 text-amber-300 shrink-0">
                  Attempt {failedAttempts} / {MAX_FAILED_ATTEMPTS}
                </span>
              )}
            </div>

            <p className={`text-[10.5px] leading-relaxed ${failedAttempts > 0 ? "text-amber-200/90 font-medium" : "text-slate-300 font-normal"}`}>
              For your security, session auto-logs out after 3 incorrect PIN attempts.
            </p>

            {failedAttempts === 2 && (
              <p className="text-[10px] font-bold text-rose-400 pt-0.5">
                ⚠️ Warning: 1 attempt remaining before automatic logout.
              </p>
            )}
          </div>

          {/* 4. 256-Bit Encrypted & Switch Account Link */}
          <div className="pt-2 border-t border-white/10 flex items-center justify-between text-xs font-semibold">
            <span className="flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span className="text-slate-200 font-bold text-[11px]">256-Bit Encrypted</span>
            </span>
            <button
              type="button"
              onClick={handleLogout}
              className="text-amber-400 hover:text-amber-300 font-bold text-[11px] flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5 shrink-0" />
              <span>Switch Account</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  if (!mounted || typeof document === "undefined") {
    return overlayContent;
  }

  return createPortal(overlayContent, document.body);
};

export default SessionLockScreenOverlay;
