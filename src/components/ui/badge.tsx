import * as React from "react";
import { cn } from "@/lib/utils";

export interface BadgeProps extends React.HTMLAttributes<HTMLDivElement> {}

export function Badge({ className, ...props }: BadgeProps) {
  return (
    <div
      className={cn(
        "inline-flex items-center gap-2 rounded-full border border-[#E4DDFB] bg-[#F7F5FF]/90 px-3.5 py-1 text-[11px] font-semibold tracking-[0.14em] text-[#5B21B6] uppercase shadow-[0_1px_2px_rgba(20,17,43,0.03)] backdrop-blur-sm",
        className
      )}
      {...props}
    />
  );
}
