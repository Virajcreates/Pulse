import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";

export interface SelectOption<T extends string> {
  value: T;
  label: string;
  disabled?: boolean;
}

interface SelectMenuProps<T extends string> {
  value: T;
  options: Array<SelectOption<T>>;
  onChange: (value: T) => void;
  ariaLabel?: string;
  align?: "left" | "right";
  variant?: "default" | "pill" | "ghost";
  className?: string;
}

export function SelectMenu<T extends string>({
  value,
  options,
  onChange,
  ariaLabel,
  align = "left",
  variant = "default",
  className = ""
}: SelectMenuProps<T>) {
  const [open, setOpen] = useState<boolean>(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  const activeOption = options.find((opt) => opt.value === value);

  const triggerClasses =
    variant === "ghost"
      ? "rounded-full border border-transparent bg-transparent px-2.5 py-1 text-[12px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-recessed)]"
      : variant === "pill"
        ? "rounded-full border border-[var(--border-card)] bg-[var(--bg-card)] px-3.5 py-1.5 text-[12px] font-medium text-[var(--text-primary)] shadow-[0_1px_2px_rgba(0,0,0,0.04)] hover:border-[var(--border-strong)]"
        : "rounded-xl border border-[var(--border-card)] bg-[var(--bg-card)] px-3 py-1.5 text-[12px] font-medium text-[var(--text-primary)] shadow-[0_1px_2px_rgba(0,0,0,0.03)] hover:border-[var(--border-strong)]";

  return (
    <div ref={rootRef} className={`relative inline-block ${className}`}>
      <button
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className={`inline-flex items-center justify-between gap-1.5 transition-all active:scale-[0.98] focus:outline-none ${triggerClasses}`}
      >
        <span className="tabular-nums truncate">{activeOption?.label ?? value}</span>
        <ChevronDown
          strokeWidth={1.75}
          className={`h-3.5 w-3.5 shrink-0 text-[var(--text-tertiary)] transition-transform duration-150 ${
            open ? "rotate-180 text-[var(--text-primary)]" : ""
          }`}
        />
      </button>

      {open && (
        <div
          role="listbox"
          className={`pulse-popover absolute z-50 mt-2 max-h-64 min-w-[184px] overflow-auto rounded-2xl p-1.5 ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {options.map((opt) => {
            const isSelected = opt.value === value;
            return (
              <button
                key={opt.value}
                type="button"
                role="option"
                aria-selected={isSelected}
                disabled={opt.disabled}
                onClick={() => {
                  if (!opt.disabled) {
                    onChange(opt.value);
                    setOpen(false);
                  }
                }}
                className={`group flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2 text-left text-[13px] transition-colors ${
                  opt.disabled
                    ? "cursor-not-allowed text-[var(--text-tertiary)] opacity-45"
                    : isSelected
                      ? "bg-[var(--bg-recessed)] font-medium text-[var(--text-primary)] hover:bg-[var(--action-bg)] hover:text-white"
                      : "text-[var(--text-primary)] hover:bg-[var(--action-bg)] hover:text-white"
                }`}
              >
                <span className="tabular-nums truncate">{opt.label}</span>
                {isSelected && (
                  <Check
                    strokeWidth={2}
                    className="h-3.5 w-3.5 shrink-0 text-[var(--em-fg)] group-hover:text-white"
                  />
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
