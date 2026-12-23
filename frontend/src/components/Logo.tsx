/** A record sheet with an approval tick that crosses its edge. */
export function Logo({ size = "md" }: { size?: "md" | "lg" }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className={size === "lg" ? "h-8 w-8" : "h-7 w-7"} aria-hidden>
        <path d="M6 3h14l6 6v7M26 24v5H6V3" fill="none" stroke="#1b2733" strokeWidth="2.4" strokeLinejoin="miter" />
        <path d="M11 11h7" stroke="#1b2733" strokeWidth="2.4" />
        <path d="M11 18.5l5 5L30 11.5" fill="none" stroke="#0b6b66" strokeWidth="3.2" />
      </svg>
      <span className={size === "lg" ? "text-xl font-semibold text-ink" : "text-base font-semibold text-ink"}>SafetyPulse</span>
    </span>
  );
}

/** Shown once on every screen. */
export const SIMULATION_LABEL = "Independent portfolio simulation | Fictional records.";
