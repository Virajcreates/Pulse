interface PulseLogoProps {
  compact?: boolean;
}

export function PulseLogo({ compact = false }: PulseLogoProps) {
  return (
    <div className="flex items-center gap-2.5">
      <svg
        viewBox="0 0 32 32"
        className="h-8 w-8 shrink-0"
        role="img"
        aria-label="Pulse Logo"
      >
        <rect
          x="0.5"
          y="0.5"
          width="31"
          height="31"
          rx="7"
          fill="#0F172A"
          stroke="rgba(255,255,255,0.14)"
          strokeWidth="1"
        />
        <path
          d="M6 20 H10.5 L13.5 13 L16.5 22 L19.5 15.5 H21.5"
          fill="none"
          stroke="#F8FAFC"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M21.5 15.5 L25.5 10.5"
          fill="none"
          stroke="#10B981"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <circle cx="25.5" cy="10.5" r="2.2" fill="#10B981" />
      </svg>
      <div className="flex flex-col leading-none">
        <span className="text-[15px] font-semibold tracking-[-0.02em] text-[var(--text-primary)]">
          Pulse
        </span>
        {!compact && (
          <span className="mt-0.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--text-tertiary)]">
            RISK DIAGNOSTICS
          </span>
        )}
      </div>
    </div>
  );
}
