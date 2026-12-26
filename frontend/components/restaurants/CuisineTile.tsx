import type { ReactNode } from "react";

interface TileStyle {
  bg: string;
  fg: string;
  border: string;
  monogram: string;
}

const CUISINE_STYLES: Record<string, TileStyle> = {
  Biryani: { bg: "bg-[#F8EFE4]", fg: "text-[#8C4A1C]", border: "border-[#E9D7C2]", monogram: "BR" },
  Chinese: { bg: "bg-[#F9ECEA]", fg: "text-[#9A3427]", border: "border-[#ECCEC8]", monogram: "CH" },
  Desserts: { bg: "bg-[#F8EEF1]", fg: "text-[#8D3B56]", border: "border-[#EBD1DA]", monogram: "DS" },
  Healthy: { bg: "bg-diet-green-soft", fg: "text-diet-green", border: "border-diet-green-border", monogram: "HL" },
  "North Indian": { bg: "bg-[#F7EFE6]", fg: "text-[#7A4420]", border: "border-[#E7D5C1]", monogram: "NI" },
  Seafood: { bg: "bg-[#ECF3F5]", fg: "text-[#2A5E6E]", border: "border-[#CBE0E6]", monogram: "SF" },
  "South Indian": { bg: "bg-[#F3F4E8]", fg: "text-[#4D5D1E]", border: "border-[#DDE0C3]", monogram: "SI" },
  "Street Food": { bg: "bg-[#FAF1E4]", fg: "text-[#8F5312]", border: "border-[#ECD9BD]", monogram: "ST" },
};

const DEFAULT_STYLE: TileStyle = {
  bg: "bg-ivory-deep",
  fg: "text-charcoal-muted",
  border: "border-border",
  monogram: "TG",
};

function getMonogram(cuisine: string): string {
  const known = CUISINE_STYLES[cuisine];
  if (known) return known.monogram;
  const parts = cuisine.trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return cuisine.slice(0, 2).toUpperCase() || "TG";
}

export function CuisineTile({
  cuisine,
  children,
}: {
  cuisine: string;
  children?: ReactNode;
}) {
  const style = CUISINE_STYLES[cuisine] ?? DEFAULT_STYLE;
  const monogram = getMonogram(cuisine);

  return (
    <div
      className={[
        "relative flex min-h-[5.75rem] items-end justify-end rounded-xl border px-3.5 sm:px-4 py-3 overflow-hidden",
        style.bg,
        style.border,
      ].join(" ")}
    >
      {/* Decorative typographic monogram pinned behind content so it never causes overflow */}
      <span
        aria-hidden="true"
        className={`pointer-events-none select-none absolute left-3 -bottom-2 font-display text-5xl sm:text-6xl font-bold tracking-[-0.06em] leading-none opacity-[0.14] ${style.fg}`}
      >
        {monogram}
      </span>
      <div className="relative z-10 flex max-w-full flex-col items-end gap-1.5 text-right min-w-0">
        <span className={`text-[11px] font-semibold uppercase tracking-[0.08em] break-words ${style.fg}`}>
          {cuisine}
        </span>
        {children}
      </div>
    </div>
  );
}
