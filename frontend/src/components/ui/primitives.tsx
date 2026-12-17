import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-[6px] text-sm font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E] focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50 active:translate-y-px cursor-pointer",
  {
    variants: {
      variant: {
        primary:
          "h-9 bg-[#0F766E] px-4 text-white shadow-[0_1px_2px_rgba(9,9,11,0.05)] hover:bg-[#115E59]",
        secondary:
          "h-9 border border-[#D6D3D1] bg-white px-3.5 text-[#09090B] shadow-[0_1px_2px_rgba(9,9,11,0.05)] hover:bg-[#F5F5F4]",
        dangerOutline:
          "h-9 border border-[#FDA4AF] bg-white px-3.5 text-[#BE123C] shadow-[0_1px_2px_rgba(9,9,11,0.05)] hover:bg-[#FFE4E6]",
        ghost: "h-8 px-2.5 text-[#57534E] hover:bg-[#F5F5F4] hover:text-[#09090B]",
      },
    },
    defaultVariants: {
      variant: "primary",
    },
  }
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, ...props }: ButtonProps) {
  return <button className={cn(buttonVariants({ variant }), className)} {...props} />;
}

const chipVariants = cva(
  "inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-xs font-medium tabular-nums-ledger leading-[1.4]",
  {
    variants: {
      tone: {
        active: "border-[#86EFAC] bg-[#DCFCE7] text-[#15803D]",
        review: "border-[#FCD34D] bg-[#FEF3C7] text-[#B45309]",
        revoked: "border-[#FDA4AF] bg-[#FFE4E6] text-[#BE123C]",
        neutral: "border-[#E7E5E4] bg-[#F5F5F4] text-[#57534E]",
        teal: "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]",
      },
    },
    defaultVariants: {
      tone: "neutral",
    },
  }
);

export interface StatusChipProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof chipVariants> {
  icon?: ReactNode;
}

export function StatusChip({ className, tone, icon, children, ...props }: StatusChipProps) {
  return (
    <span className={cn(chipVariants({ tone }), className)} {...props}>
      {icon}
      {children}
    </span>
  );
}

export function Sheet({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <section
      className={cn(
        "rounded-[8px] border border-[#E7E5E4] bg-white",
        className
      )}
      {...props}
    >
      {children}
    </section>
  );
}
