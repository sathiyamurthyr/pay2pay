"use client";

import React, { useEffect, useRef, useState } from "react";
import { Box } from "@mui/material";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import CancelIcon from "@mui/icons-material/Cancel";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";

export type NotificationStatusType = "success" | "failure" | "warning";

export const ANIMATION_ASSET_PATHS: Record<NotificationStatusType, string> = {
  success: "/animations/notification-success.json",
  failure: "/animations/notification-error.json",
  warning: "/animations/notification-warning.json",
};

const animationCache = new Map<string, any>();
const inflightFetches = new Map<string, Promise<any>>();

export async function preloadNotificationAnimations(): Promise<void> {
  if (typeof window === "undefined") return;
  await Promise.allSettled(
    (Object.keys(ANIMATION_ASSET_PATHS) as NotificationStatusType[]).map((type) =>
      loadAnimationJson(type)
    )
  );
}

async function loadAnimationJson(type: NotificationStatusType): Promise<any | null> {
  const path = ANIMATION_ASSET_PATHS[type];
  if (animationCache.has(path)) {
    return animationCache.get(path);
  }
  if (inflightFetches.has(path)) {
    return inflightFetches.get(path)!;
  }
  const promise = fetch(path, { cache: "force-cache" })
    .then(async (res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      animationCache.set(path, json);
      return json;
    })
    .catch(() => null)
    .finally(() => {
      inflightFetches.delete(path);
    });
  inflightFetches.set(path, promise);
  return promise;
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return false;
  }
}

export interface AnimatedStatusLottieProps {
  type: NotificationStatusType;
  size?: number;
  testId?: string;
}

const STATIC_STYLES: Record<
  NotificationStatusType,
  { bgcolor: string; border: string; color: string }
> = {
  success: { bgcolor: "#DCFCE7", border: "#16A34A", color: "#16A34A" },
  failure: { bgcolor: "#FEE2E2", border: "#DC2626", color: "#DC2626" },
  warning: { bgcolor: "#FEF3C7", border: "#D97706", color: "#D97706" },
};

export const AnimatedStatusLottie: React.FC<AnimatedStatusLottieProps> = ({
  type,
  size = 76,
  testId,
}) => {
  const clampedSize = Math.min(100, Math.max(64, size));
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [phase, setPhase] = useState<"playing" | "completed" | "reduced-motion" | "fallback">(
    () => (prefersReducedMotion() ? "reduced-motion" : "playing")
  );

  useEffect(() => {
    if (prefersReducedMotion()) {
      setPhase("reduced-motion");
      return;
    }

    let cancelled = false;
    let animInstance: any = null;
    setPhase("playing");

    (async () => {
      try {
        const [lottieMod, animData] = await Promise.all([
          import("lottie-web"),
          loadAnimationJson(type),
        ]);
        if (cancelled) return;
        if (!animData || !containerRef.current) {
          setPhase("fallback");
          return;
        }

        const lottie = lottieMod.default || lottieMod;
        containerRef.current.innerHTML = "";
        animInstance = lottie.loadAnimation({
          container: containerRef.current,
          renderer: "svg",
          loop: false,
          autoplay: true,
          animationData: structuredClone(animData),
        });

        animInstance.addEventListener("complete", () => {
          if (!cancelled) {
            setPhase("completed");
          }
        });

        // Safety timer in case complete event is skipped on fast tab transitions
        setTimeout(() => {
          if (!cancelled) {
            setPhase((prev) => (prev === "playing" ? "completed" : prev));
          }
        }, 1800);
      } catch {
        if (!cancelled) {
          setPhase("fallback");
        }
      }
    })();

    return () => {
      cancelled = true;
      try {
        animInstance?.destroy?.();
      } catch {}
    };
  }, [type]);

  const palette = STATIC_STYLES[type];
  const showStaticBadge = phase === "reduced-motion" || phase === "fallback" || phase === "completed";

  return (
    <Box
      data-testid={testId || `animated-status-${type}`}
      data-animation-state={phase}
      sx={{
        width: clampedSize,
        height: clampedSize,
        position: "relative",
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        flexShrink: 0,
      }}
    >
      {/* Lottie Canvas Container */}
      <Box
        ref={containerRef}
        aria-hidden="true"
        sx={{
          width: "100%",
          height: "100%",
          display: phase === "playing" ? "block" : "none",
        }}
      />

      {/* Retained Static Status Icon (shown after animation completes, in reduced-motion, or fallback) */}
      {showStaticBadge && (
        <Box
          aria-hidden="true"
          sx={{
            width: Math.round(clampedSize * 0.84),
            height: Math.round(clampedSize * 0.84),
            borderRadius: "50%",
            bgcolor: palette.bgcolor,
            border: `2.5px solid ${palette.border}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            boxSizing: "border-box",
          }}
        >
          {type === "success" ? (
            <CheckCircleIcon sx={{ fontSize: Math.round(clampedSize * 0.5), color: palette.color }} />
          ) : type === "failure" ? (
            <CancelIcon sx={{ fontSize: Math.round(clampedSize * 0.5), color: palette.color }} />
          ) : (
            <WarningAmberIcon sx={{ fontSize: Math.round(clampedSize * 0.5), color: palette.color }} />
          )}
        </Box>
      )}
    </Box>
  );
};

export default AnimatedStatusLottie;
