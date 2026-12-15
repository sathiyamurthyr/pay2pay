"use client";

import React, { useEffect, useState } from "react";
import { resolveUtilityBillerLogo } from "@/lib/utility-biller-logos";

export type UtilityBillerLogoSize = "xs" | "sm" | "md" | "lg" | "xl";

const SIZE_CLASSES: Record<UtilityBillerLogoSize, string> = {
  xs: "w-6 h-6 p-0.5 rounded-md",
  sm: "w-8 h-8 p-1 rounded-lg",
  md: "w-10 h-10 p-1 rounded-xl",
  lg: "w-12 h-12 p-1.5 rounded-xl",
  xl: "w-14 h-14 p-1.5 rounded-2xl",
};

const TEXT_CLASSES: Record<UtilityBillerLogoSize, string> = {
  xs: "text-[9px]",
  sm: "text-[10px]",
  md: "text-xs",
  lg: "text-sm",
  xl: "text-base",
};

export interface UtilityBillerLogoProps {
  billerId?: string | number | null;
  billerName?: string | null;
  size?: UtilityBillerLogoSize;
  className?: string;
}

export function UtilityBillerLogo({
  billerId,
  billerName,
  size = "md",
  className = "",
}: UtilityBillerLogoProps) {
  const resolved = resolveUtilityBillerLogo({
    biller_id: billerId,
    biller_name: billerName,
  });
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [resolved.logoPath, billerId, billerName]);

  const label = resolved.billerName || resolved.brand || "Utility Biller";

  if (!resolved.logoPath || imgFailed) {
    return (
      <div
        role="img"
        aria-label={`${label} logo placeholder`}
        title={label}
        className={`relative shrink-0 inline-flex items-center justify-center bg-[#FAF8F9] border border-[#E6E1E4] overflow-hidden select-none ${SIZE_CLASSES[size]} ${className}`}
      >
        <span aria-hidden="true" className="absolute inset-x-0 top-0 h-[2.5px] flex">
          <span className="w-2/3 bg-[#A20A3A]" />
          <span className="w-1/3 bg-[#FF9933]" />
        </span>
        <span
          className={`font-extrabold tracking-tight text-[#A20A3A] leading-none ${TEXT_CLASSES[size]}`}
        >
          {resolved.initials}
        </span>
      </div>
    );
  }

  return (
    <div
      title={label}
      className={`shrink-0 inline-flex items-center justify-center bg-white border border-[#E6E1E4] overflow-hidden ${SIZE_CLASSES[size]} ${className}`}
    >
      <img
        src={resolved.logoPath}
        alt={`${label} logo`}
        loading="lazy"
        decoding="async"
        onError={() => setImgFailed(true)}
        className="w-full h-full object-contain"
      />
    </div>
  );
}
