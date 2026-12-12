"use client";

import React, { useRef, useState } from "react";
import { Box, IconButton, Tooltip, SxProps, Theme } from "@mui/material";

/**
 * Shared accessible tooltip controller supporting hover, keyboard Tab focus,
 * programmatic focus, Escape dismissal (WCAG 1.4.13), without sticking on mouse click.
 */
function useAccessibleTooltip() {
  const [open, setOpen] = useState(false);
  const openRef = useRef(false);
  const pointerDownRef = useRef(false);
  const keyboardFocusedRef = useRef(false);

  const setTooltipOpen = (next: boolean) => {
    openRef.current = next;
    setOpen(next);
  };

  return {
    open,
    handlers: {
      onMouseDown: () => {
        pointerDownRef.current = true;
        keyboardFocusedRef.current = false;
        setTooltipOpen(false);
      },
      onMouseEnter: () => {
        setTooltipOpen(true);
      },
      onMouseLeave: () => {
        if (!keyboardFocusedRef.current) {
          setTooltipOpen(false);
        }
      },
      onFocus: () => {
        if (pointerDownRef.current) {
          pointerDownRef.current = false;
          return;
        }
        keyboardFocusedRef.current = true;
        setTooltipOpen(true);
      },
      onBlur: () => {
        pointerDownRef.current = false;
        keyboardFocusedRef.current = false;
        setTooltipOpen(false);
      },
      onKeyDown: (e: React.KeyboardEvent) => {
        if (e.key === "Escape" && (openRef.current || keyboardFocusedRef.current)) {
          e.stopPropagation();
          e.nativeEvent.stopPropagation();
          e.nativeEvent.stopImmediatePropagation();
          keyboardFocusedRef.current = false;
          setTooltipOpen(false);
        }
      },
    },
  };
}

export interface TooltipIconButtonProps {
  tooltip: string;
  ariaLabel: string;
  onClick?: (e: React.MouseEvent<HTMLButtonElement>) => void;
  children: React.ReactNode;
  disabled?: boolean;
  size?: "small" | "medium";
  testId?: string;
  ariaExpanded?: boolean;
  ariaHaspopup?: "menu" | "listbox" | "dialog" | boolean;
  sx?: SxProps<Theme>;
}

/**
 * Shared accessible icon button with hover + keyboard-focus tooltip support.
 */
export const TooltipIconButton: React.FC<TooltipIconButtonProps> = ({
  tooltip,
  ariaLabel,
  onClick,
  children,
  disabled = false,
  size = "small",
  testId,
  ariaExpanded,
  ariaHaspopup,
  sx,
}) => {
  const { open, handlers } = useAccessibleTooltip();

  const button = (
    <IconButton
      size={size}
      disabled={disabled}
      aria-label={ariaLabel}
      aria-expanded={ariaExpanded}
      aria-haspopup={ariaHaspopup}
      data-testid={testId}
      onClick={onClick}
      onMouseDown={handlers.onMouseDown}
      onMouseEnter={disabled ? undefined : handlers.onMouseEnter}
      onMouseLeave={disabled ? undefined : handlers.onMouseLeave}
      onFocus={disabled ? undefined : handlers.onFocus}
      onBlur={disabled ? undefined : handlers.onBlur}
      onKeyDown={disabled ? undefined : handlers.onKeyDown}
      sx={{
        transition: "all 0.15s ease",
        "&:focus-visible": {
          outline: "2px solid var(--brand-primary, #A20A3A)",
          outlineOffset: "2px",
        },
        ...((sx as Record<string, any>) || {}),
      }}
    >
      {children}
    </IconButton>
  );

  return (
    <Tooltip
      title={tooltip}
      arrow
      open={disabled ? false : open}
      disableHoverListener
      disableFocusListener
      disableTouchListener
      slotProps={{ transition: { timeout: 50 } }}
    >
      {disabled ? <span>{button}</span> : button}
    </Tooltip>
  );
};

export interface TooltipStatusIconProps {
  tooltip: string;
  ariaLabel: string;
  children: React.ReactNode;
  testId?: string;
  role?: "img" | "button";
  sx?: SxProps<Theme>;
}

/**
 * Shared keyboard-focusable status/metadata icon badge with hover & focus tooltip.
 */
export const TooltipStatusIcon: React.FC<TooltipStatusIconProps> = ({
  tooltip,
  ariaLabel,
  children,
  testId,
  role = "img",
  sx,
}) => {
  const { open, handlers } = useAccessibleTooltip();

  return (
    <Tooltip
      title={tooltip}
      arrow
      open={open}
      disableHoverListener
      disableFocusListener
      disableTouchListener
      slotProps={{ transition: { timeout: 50 } }}
    >
      <Box
        component="span"
        tabIndex={0}
        role={role}
        aria-label={ariaLabel}
        data-testid={testId}
        onMouseDown={handlers.onMouseDown}
        onMouseEnter={handlers.onMouseEnter}
        onMouseLeave={handlers.onMouseLeave}
        onFocus={handlers.onFocus}
        onBlur={handlers.onBlur}
        onKeyDown={handlers.onKeyDown}
        sx={{
          width: 30,
          height: 30,
          borderRadius: "999px",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          flexShrink: 0,
          cursor: "default",
          transition: "all 0.15s ease",
          "&:focus-visible": {
            outline: "2px solid var(--brand-primary, #A20A3A)",
            outlineOffset: "2px",
          },
          ...((sx as Record<string, any>) || {}),
        }}
      >
        {children}
      </Box>
    </Tooltip>
  );
};
