import React from 'react';
import { Loader2 } from 'lucide-react';

const VARIANTS = {
  primary:
    'bg-violet-700 text-white shadow-xs hover:bg-violet-600 focus-visible:ring-violet-500/40',
  navy:
    'bg-[#0B1221] text-white shadow-xs hover:bg-slate-800 focus-visible:ring-slate-700/40',
  secondary:
    'bg-violet-50 text-violet-800 border border-violet-200/80 hover:bg-violet-100/80 focus-visible:ring-violet-500/30',
  outline:
    'bg-white text-slate-700 border border-slate-200 shadow-2xs hover:bg-slate-50 hover:border-slate-300 focus-visible:ring-slate-400/30',
  ghost:
    'bg-transparent text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:ring-slate-400/30',
  danger:
    'bg-rose-600 text-white shadow-xs hover:bg-rose-500 focus-visible:ring-rose-500/40',
};

const SIZES = {
  xs: 'px-2.5 py-1.5 text-xs rounded-lg gap-1.5',
  sm: 'px-3 py-1.5 text-xs rounded-xl gap-1.5',
  md: 'px-4 py-2.5 text-sm rounded-xl gap-2',
  lg: 'px-5 py-3 text-sm rounded-xl gap-2',
};

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  icon: Icon,
  className = '',
  type = 'button',
  ...props
}) {
  const isDisabled = disabled || loading;
  return (
    <button
      type={type}
      disabled={isDisabled}
      className={`inline-flex items-center justify-center font-semibold transition focus:outline-none focus-visible:ring-4 ${
        VARIANTS[variant] || VARIANTS.primary
      } ${SIZES[size] || SIZES.md} ${
        isDisabled ? 'opacity-55 cursor-not-allowed' : 'cursor-pointer active:scale-[0.99]'
      } ${className}`}
      {...props}
    >
      {loading ? (
        <Loader2 className="h-4 w-4 animate-spin shrink-0" />
      ) : Icon ? (
        <Icon className="h-4 w-4 shrink-0" />
      ) : null}
      {children}
    </button>
  );
}
