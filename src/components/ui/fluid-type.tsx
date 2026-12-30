"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

interface FluidTypeProps {
  children: React.ReactNode;
  as?: "h1" | "h2" | "h3" | "p" | "span";
  minSizeRem?: number;
  maxSizeRem?: number;
  vwFactor?: number;
  interactiveSheen?: boolean;
  className?: string;
}

/**
 * Responsive fluid typography inspired by @reacthive/fluid-type.
 * Scales smoothly across viewports via CSS clamp() and provides an optional
 * subtle cursor-reactive violet refraction sheen without sacrificing legibility.
 */
export function FluidType({
  children,
  as: Component = "span",
  minSizeRem = 2.5,
  maxSizeRem = 4.65,
  vwFactor = 5.4,
  interactiveSheen = true,
  className,
}: FluidTypeProps) {
  const ref = React.useRef<HTMLElement | null>(null);
  const [pointer, setPointer] = React.useState<{ x: number; y: number; active: boolean }>({
    x: 50,
    y: 50,
    active: false,
  });

  const handlePointerMove = React.useCallback(
    (event: React.PointerEvent<HTMLElement>) => {
      if (!interactiveSheen || !ref.current) return;
      if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        return;
      }
      const rect = ref.current.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const x = Math.max(0, Math.min(100, ((event.clientX - rect.left) / rect.width) * 100));
      const y = Math.max(0, Math.min(100, ((event.clientY - rect.top) / rect.height) * 100));
      setPointer({ x, y, active: true });
    },
    [interactiveSheen]
  );

  const handlePointerLeave = React.useCallback(() => {
    setPointer((prev) => ({ ...prev, active: false }));
  }, []);

  const fluidFontSize = `clamp(${minSizeRem}rem, ${vwFactor}vw, ${maxSizeRem}rem)`;

  return (
    <Component
      ref={ref as React.RefObject<never>}
      onPointerMove={interactiveSheen ? handlePointerMove : undefined}
      onPointerLeave={interactiveSheen ? handlePointerLeave : undefined}
      style={{
        fontSize: fluidFontSize,
        backgroundImage:
          interactiveSheen && pointer.active
            ? `radial-gradient(circle 140px at ${pointer.x}% ${pointer.y}%, #7C3AED 0%, #5B21B6 48%, #3B0764 100%)`
            : undefined,
      }}
      className={cn(
        "relative inline-block transition-[background-image] duration-300",
        className
      )}
    >
      {children}
    </Component>
  );
}
