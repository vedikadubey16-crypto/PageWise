import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-600/40 focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50 cursor-pointer",
  {
    variants: {
      variant: {
        default:
          "bg-[#14112B] text-white shadow-[0_6px_20px_rgba(20,17,43,0.18)] hover:bg-[#231D4B] hover:-translate-y-0.5",
        violet:
          "bg-gradient-to-b from-[#7C3AED] to-[#6D28D9] text-white shadow-[0_8px_24px_rgba(109,40,217,0.28)] hover:shadow-[0_12px_30px_rgba(109,40,217,0.36)] hover:-translate-y-0.5",
        outline:
          "border border-[#DFD8F7] bg-white/85 text-[#14112B] backdrop-blur-sm hover:border-[#C4B5FD] hover:bg-[#F7F5FF]",
        ghost: "text-[#4A4763] hover:text-[#14112B] hover:bg-[#F5F2FF]",
      },
      size: {
        default: "h-10 px-5 py-2",
        sm: "h-9 rounded-lg px-3.5 text-[13px]",
        lg: "h-12 rounded-xl px-6 text-[15px] font-semibold",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  href?: string;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, href, children, ...props }, ref) => {
    if (href) {
      return (
        <a
          href={href}
          className={cn(buttonVariants({ variant, size, className }))}
        >
          {children}
        </a>
      );
    }
    return (
      <button
        ref={ref}
        className={cn(buttonVariants({ variant, size, className }))}
        {...props}
      >
        {children}
      </button>
    );
  }
);
Button.displayName = "Button";

export { buttonVariants };
