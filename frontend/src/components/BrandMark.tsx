/** The A of AETHER as a line that changes direction at a station. */
export function BrandMark({ size = 34 }: { size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden className="shrink-0">
      <path d="M5 28 16 8l11 20" fill="none" stroke="#f2b705" strokeWidth="5.5" strokeLinejoin="round" />
      <circle cx="16" cy="8" r="5" fill="#fff" stroke="#14213b" strokeWidth="2.5" />
    </svg>
  );
}
