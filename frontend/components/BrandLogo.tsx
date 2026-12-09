'use client';

import { useId } from 'react';

/**
 * Single authoritative geometric paths for the Apollo AgriNexus identity:
 * an architectural A-monogram intersected in negative space by twin contour
 * irrigation/water-flow arcs.
 */
const A_MONOGRAM_PATH =
  'M30.7 13.6 Q32 11.1 33.3 13.6 L48.6 47.4 Q49.1 48.5 47.9 48.5 L40.1 48.5 Q39.2 48.5 38.8 47.5 L32.8 33.5 Q32 31.6 31.2 33.5 L25.2 47.5 Q24.8 48.5 23.9 48.5 L16.1 48.5 Q14.9 48.5 15.4 47.4 Z';
const CONTOUR_ARC_UPPER = 'M9.5 36.2 Q31.5 49.4 54.5 30.2';
const CONTOUR_ARC_LOWER = 'M12.5 46.8 Q34.0 58.2 51.8 41.2';

export interface BrandLogoProps {
  /** 'lockup' renders symbol + Apollo AgriNexus wordmark; 'symbol' renders the standalone transparent mark; 'app-icon' renders the rounded forest tile emblem. */
  variant?: 'lockup' | 'symbol' | 'app-icon';
  /** Tone controls adaptive colors; 'auto' follows light/dark mode cleanly, 'mono' uses currentColor. */
  tone?: 'auto' | 'light' | 'dark' | 'mono';
  /** Style of the mark inside 'lockup' variant. */
  markStyle?: 'app-icon' | 'symbol';
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl';
  className?: string;
}

const SYMBOL_PX: Record<NonNullable<BrandLogoProps['size']>, number> = {
  xs: 20,
  sm: 24,
  md: 32,
  lg: 40,
  xl: 56,
};

const TEXT_CLASSES: Record<NonNullable<BrandLogoProps['size']>, string> = {
  xs: 'text-xs',
  sm: 'text-sm',
  md: 'text-[15px]',
  lg: 'text-lg',
  xl: 'text-xl',
};

export function BrandMark({
  framed = true,
  tone = 'auto',
  size = 'md',
  decorative = false,
  className = '',
}: {
  framed?: boolean;
  tone?: 'auto' | 'light' | 'dark' | 'mono';
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl';
  decorative?: boolean;
  className?: string;
}) {
  const rawId = useId();
  const maskId = `aa-cut-${rawId.replace(/[^a-zA-Z0-9_-]/g, '')}`;
  const px = SYMBOL_PX[size];

  const aFillClass = framed
    ? 'fill-white'
    : tone === 'mono'
      ? 'fill-current'
      : tone === 'dark'
        ? 'fill-agri-50'
        : tone === 'light'
          ? 'fill-agri-800'
          : 'fill-agri-800 dark:fill-agri-50';

  const arcStrokeClass = framed
    ? 'stroke-[#76cb89]'
    : tone === 'mono'
      ? 'stroke-current'
      : tone === 'dark'
        ? 'stroke-[#76cb89]'
        : tone === 'light'
          ? 'stroke-agri-500'
          : 'stroke-agri-500 dark:stroke-[#76cb89]';

  return (
    <svg
      width={px}
      height={px}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : 'Apollo AgriNexus'}
      aria-hidden={decorative ? true : undefined}
      className={`shrink-0 select-none ${className}`}
    >
      <defs>
        <mask id={maskId} maskUnits="userSpaceOnUse">
          <rect width="64" height="64" fill="#ffffff" />
          <path
            d={CONTOUR_ARC_UPPER}
            stroke="#000000"
            strokeWidth="8.4"
            strokeLinecap="round"
            fill="none"
          />
          <path
            d={CONTOUR_ARC_LOWER}
            stroke="#000000"
            strokeWidth="8.0"
            strokeLinecap="round"
            fill="none"
          />
        </mask>
      </defs>

      {framed && (
        <rect
          width="64"
          height="64"
          rx="14"
          className="fill-agri-800 stroke-agri-600/40"
          strokeWidth="1.25"
        />
      )}

      <path mask={`url(#${maskId})`} d={A_MONOGRAM_PATH} className={aFillClass} />
      <path
        d={CONTOUR_ARC_UPPER}
        className={arcStrokeClass}
        strokeWidth="4.4"
        strokeLinecap="round"
      />
      <path
        d={CONTOUR_ARC_LOWER}
        className={arcStrokeClass}
        strokeWidth="4.2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function BrandLogo({
  variant = 'lockup',
  tone = 'auto',
  markStyle = 'app-icon',
  size = 'md',
  className = '',
}: BrandLogoProps) {
  if (variant === 'symbol' || variant === 'app-icon') {
    return (
      <BrandMark
        framed={variant === 'app-icon'}
        tone={tone}
        size={size}
        className={className}
      />
    );
  }

  const wordmarkTone =
    tone === 'dark'
      ? 'text-[#e8efe9]'
      : tone === 'light'
        ? 'text-[#172118]'
        : tone === 'mono'
          ? 'text-current'
          : 'text-[var(--text)]';

  return (
    <span className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <BrandMark framed={markStyle === 'app-icon'} tone={tone} size={size} decorative />
      <span
        className={`font-semibold tracking-tight leading-none whitespace-nowrap ${TEXT_CLASSES[size]} ${wordmarkTone}`}
      >
        Apollo AgriNexus
      </span>
    </span>
  );
}
