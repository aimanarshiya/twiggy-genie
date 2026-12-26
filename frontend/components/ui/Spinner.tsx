export interface SpinnerProps {
  size?: "sm" | "md" | "lg";
  label?: string;
  className?: string;
}

const SIZE_MAP = {
  sm: "h-4 w-4 border-2",
  md: "h-6 w-6 border-2",
  lg: "h-8 w-8 border-[2.5px]",
};

export function Spinner({ size = "md", label, className = "" }: SpinnerProps) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`} role="status">
      <span
        aria-hidden="true"
        className={`${SIZE_MAP[size]} rounded-full border-current/25 border-t-current animate-spin`}
      />
      {label ? (
        <span className="text-sm text-charcoal-muted">{label}</span>
      ) : (
        <span className="sr-only">Loading</span>
      )}
    </span>
  );
}
