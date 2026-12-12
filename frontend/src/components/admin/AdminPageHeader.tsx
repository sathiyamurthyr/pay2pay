"use client";

import React from "react";
import Link from "next/link";
import { ChevronRight, Home } from "lucide-react";

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

interface AdminPageHeaderProps {
  title: string;
  subtitle?: string;
  breadcrumbs: BreadcrumbItem[];
  icon?: React.ReactNode;
  badge?: string;
  actions?: React.ReactNode;
}

export function AdminPageHeader({
  title,
  subtitle,
  breadcrumbs,
  icon,
  badge,
  actions,
}: AdminPageHeaderProps) {
  return (
    <div className="ent-card p-5 border-l-4 border-[var(--company-primary,#A20A3A)] space-y-3">
      <nav aria-label="Breadcrumb" className="flex items-center flex-wrap gap-1.5 text-xs text-slate-500">
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-1 hover:text-[var(--company-primary,#A20A3A)] transition-colors font-medium"
        >
          <Home className="w-3.5 h-3.5" />
          <span>Admin</span>
        </Link>
        {breadcrumbs.map((crumb, idx) => {
          const isLast = idx === breadcrumbs.length - 1;
          return (
            <React.Fragment key={`${crumb.label}-${idx}`}>
              <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              {crumb.href && !isLast ? (
                <Link
                  href={crumb.href}
                  className="hover:text-[var(--company-primary,#A20A3A)] transition-colors font-medium"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span className={isLast ? "font-semibold text-slate-800" : "font-medium"}>
                  {crumb.label}
                </span>
              )}
            </React.Fragment>
          );
        })}
      </nav>

      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-3.5">
          {icon && (
            <div
              className="w-10 h-10 rounded-xl flex items-center justify-center text-white shrink-0 shadow-sm"
              style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
            >
              {icon}
            </div>
          )}
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg font-bold text-slate-900">{title}</h1>
              {badge && (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                  {badge}
                </span>
              )}
            </div>
            {subtitle && <p className="text-xs text-slate-600 mt-0.5">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
      </div>
    </div>
  );
}
