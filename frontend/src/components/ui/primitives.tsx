import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { motion } from "motion/react";
import { cn } from "@/lib/utils";
import { SPRING_SNAPPY } from "@/lib/physics";

const buttonVariants = cva(
  "apple-pressable inline-flex items-center justify-center gap-2 rounded-[10px] text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E] focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-45 cursor-pointer select-none",
  {
    variants: {
      variant: {
        primary:
          "h-9 bg-[#0F766E] px-4 text-white shadow-[0_1px_2px_rgba(15,118,110,0.22)] hover:bg-[#115E59]",
        secondary:
          "h-9 border border-black/[0.10] bg-white/90 px-3.5 text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.04)] hover:bg-white hover:border-black/[0.16]",
        dangerOutline:
          "h-9 border border-[#FDA4AF] bg-[#FFE4E6]/40 px-3.5 text-[#BE123C] shadow-[0_1px_2px_rgba(190,18,60,0.06)] hover:bg-[#FFE4E6]/80",
        ghost: "h-8 px-2.5 text-[#57534E] hover:bg-black/[0.04] hover:text-[#1D1D1F]",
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
  "inline-flex items-center gap-1.5 rounded-[6px] border px-2 py-0.5 text-xs font-medium tabular-nums-ledger leading-[1.4]",
  {
    variants: {
      tone: {
        active: "border-[#86EFAC]/80 bg-[#DCFCE7]/75 text-[#15803D]",
        review: "border-[#FCD34D]/80 bg-[#FEF3C7]/80 text-[#B45309]",
        revoked: "border-[#FDA4AF]/80 bg-[#FFE4E6]/80 text-[#BE123C]",
        neutral: "border-black/[0.08] bg-[#F2F2F7] text-[#57534E]",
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

export function Sheet({ className, children, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <section className={cn("apple-sheet", className)} {...props}>
      {children}
    </section>
  );
}

export interface SegmentedOption<T extends string> {
  id: T;
  label: string;
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  layoutId = "apple-segmented-pill",
}: {
  options: SegmentedOption<T>[];
  value: T;
  onChange: (next: T) => void;
  layoutId?: string;
}) {
  return (
    <div
      role="tablist"
      className="inline-flex items-center rounded-[10px] bg-black/[0.05] p-1 border border-black/[0.04]"
    >
      {options.map((opt) => {
        const active = opt.id === value;
        return (
          <button
            key={opt.id}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(opt.id)}
            className={cn(
              "apple-pressable relative z-10 rounded-[7px] px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E]",
              active ? "text-[#1D1D1F]" : "text-[#57534E] hover:text-[#1D1D1F]"
            )}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                transition={SPRING_SNAPPY}
                className="absolute inset-0 -z-10 rounded-[7px] bg-white shadow-[0_1px_3px_rgba(0,0,0,0.08),0_1px_1px_rgba(0,0,0,0.04)]"
              />
            )}
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
