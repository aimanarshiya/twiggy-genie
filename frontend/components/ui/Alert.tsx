import type { ReactNode } from "react";

type AlertVariant = "error" | "warning" | "success" | "info";

export interface AlertProps {
  variant?: AlertVariant;
  title?: string;
  requestId?: string | null;
  children: ReactNode;
  className?: string;
}

const VARIANT_CLASSES: Record<AlertVariant, string> = {
  error: "bg-danger-soft border-danger-border text-danger",
  warning: "bg-warn-soft border-warn-border text-warn",
  success: "bg-diet-green-soft border-diet-green-border text-diet-green",
  info: "bg-ivory-deep/65 border-border text-charcoal-muted",
};

export function Alert({
  variant = "info",
  title,
  requestId,
  children,
  className = "",
}: AlertProps) {
  const role = variant === "error" || variant === "warning" ? "alert" : "status";

  return (
    <div
      role={role}
      className={[
        "min-w-0 rounded-xl border px-4 py-3 text-sm leading-relaxed break-words",
        VARIANT_CLASSES[variant],
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {title && <p className="font-semibold mb-0.5">{title}</p>}
      <div className="min-w-0 [overflow-wrap:anywhere]">{children}</div>
      {requestId && (
        <p className="mt-1.5 text-[11px] opacity-75 font-mono break-all">
          Ref: {requestId}
        </p>
      )}
    </div>
  );
}
