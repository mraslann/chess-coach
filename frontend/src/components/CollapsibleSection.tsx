import { useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";

export interface CollapsibleSectionProps {
  title: string;
  summary?: ReactNode;
  defaultOpen?: boolean;
  id?: string;
  className?: string;
  children: ReactNode;
}

/**
 * Shared Warm Study Room progressive-disclosure block.
 * Shows a calm title + optional 1-line tabular summary when collapsed,
 * revealing full breakdowns cleanly on demand.
 */
export function CollapsibleSection({
  title,
  summary,
  defaultOpen = false,
  id,
  className = "",
  children,
}: CollapsibleSectionProps) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <section
      aria-labelledby={id}
      className={`border-t border-[#23201C] ${className}`.trim()}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="w-full py-4 flex items-center justify-between gap-3 text-left group cursor-pointer"
      >
        <div className="min-w-0 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <h2
            id={id}
            className="text-[15px] font-semibold text-[#EFECE6] group-hover:text-[#F5DFB6] transition-colors"
          >
            {title}
          </h2>
          {summary && (
            <span className="text-[12.5px] text-[#8E887E] tabular">
              {summary}
            </span>
          )}
        </div>
        <span className="inline-flex items-center gap-1 text-[12px] text-[#8E887E] group-hover:text-[#EFECE6] shrink-0 transition-colors">
          <span>{open ? "Hide" : "Show"}</span>
          {open ? (
            <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
          )}
        </span>
      </button>
      {open && <div className="pb-6">{children}</div>}
    </section>
  );
}
