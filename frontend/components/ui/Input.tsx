import { forwardRef, useId, type InputHTMLAttributes } from "react";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  hint?: string;
  error?: string;
  hideLabel?: boolean;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { label, hint, error, hideLabel = false, id, className = "", ...rest },
  ref,
) {
  const generatedId = useId();
  const inputId = id || generatedId;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const errorId = error ? `${inputId}-error` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(" ") || undefined;

  return (
    <div className="space-y-1.5">
      <label
        htmlFor={inputId}
        className={
          hideLabel
            ? "sr-only"
            : "block text-sm font-medium text-charcoal tracking-[-0.01em]"
        }
      >
        {label}
      </label>
      <input
        ref={ref}
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={[
          "block w-full h-11 rounded-xl border bg-surface px-3.5 text-[15px] text-charcoal placeholder:text-charcoal-subtle/80 transition-colors duration-150",
          "disabled:bg-ivory-deep/50 disabled:text-charcoal-subtle disabled:cursor-not-allowed",
          error
            ? "border-danger focus:border-danger"
            : "border-border-strong hover:border-charcoal-subtle focus:border-accent",
          className,
        ]
          .filter(Boolean)
          .join(" ")}
        {...rest}
      />
      {error && (
        <p id={errorId} role="alert" className="text-xs font-medium text-danger">
          {error}
        </p>
      )}
      {hint && !error && (
        <p id={hintId} className="text-xs text-charcoal-subtle leading-relaxed">
          {hint}
        </p>
      )}
    </div>
  );
});
