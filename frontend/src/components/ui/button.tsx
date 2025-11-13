import clsx from "clsx";
import type { ButtonHTMLAttributes } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "ghost" | "outline";
  size?: "sm" | "md";
}

export function Button({
  variant = "primary",
  size = "md",
  className,
  ...props
}: ButtonProps) {
  const base = "inline-flex items-center justify-center rounded-md font-semibold uppercase tracking-[0.25em] transition-colors focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-[#0b1526]";
  const variants = {
    primary: "bg-[#20336d] text-white hover:bg-[#1a2a57] focus:ring-cyan-400",
    ghost: "bg-transparent text-slate-100 hover:bg-white/10 focus:ring-cyan-400",
    outline: "border border-cyan-300/40 text-cyan-100 hover:border-cyan-200 hover:bg-cyan-400/10 focus:ring-cyan-300",
  } as const;
  const sizes = {
    sm: "h-8 px-3 text-xs",
    md: "h-10 px-4 text-sm",
  } as const;

  return <button className={clsx(base, variants[variant], sizes[size], className)} {...props} />;
}
