import type { ReactNode } from "react";

/**
 * Shared Warm Study Room page shell & editorial header grammar.
 * Keeps Overview, Study, Train, and Analyze aligned to one consistent
 * container width, padding cadence, typography scale, and hairline rhythm.
 */
export interface WorkspacePageShellProps {
  ariaLabel?: string;
  children: ReactNode;
}

export function WorkspacePageShell({
  ariaLabel,
  children,
}: WorkspacePageShellProps) {
  return (
    <main aria-label={ariaLabel} className="flex-1 min-w-0 bg-[#121110]">
      <div className="max-w-[1240px] mx-auto w-full px-5 sm:px-10 pt-7 sm:pt-9 pb-[calc(5.5rem+env(safe-area-inset-bottom,0px))] sm:pb-20">
        {children}
      </div>
    </main>
  );
}

export interface PageHeaderProps {
  title: string;
  meta?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}

export function PageHeader({
  title,
  meta,
  subtitle,
  actions,
  children,
}: PageHeaderProps) {
  return (
    <header className="pb-6 border-b border-[#23201C] space-y-4">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-3">
            <h1 className="text-[23px] sm:text-[24px] font-semibold tracking-[-0.022em] text-[#EFECE6] leading-tight">
              {title}
            </h1>
            {meta}
          </div>
          {subtitle && (
            <p className="mt-1.5 text-[13.5px] text-[#8E887E] leading-relaxed tabular">
              {subtitle}
            </p>
          )}
        </div>
        {actions && (
          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            {actions}
          </div>
        )}
      </div>
      {children}
    </header>
  );
}
