import type { ReactNode } from "react";

/** A quiet page header: one title, one line of context, optional actions on the right.
 *  (The section and sub-tab already say where you are, so there is no eyebrow or banner.) */
export function PageHeader({ title, subtitle, right, children }:
  { eyebrow?: string; title: ReactNode; subtitle?: ReactNode; right?: ReactNode; children?: ReactNode }) {
  return (
    <section className="pb-2 pt-2">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0 max-w-[820px]">
          <h1 className="text-[30px] leading-tight text-ink">{title}</h1>
          {subtitle && <div className="mt-1.5 text-[16px] leading-relaxed text-ink-mute">{subtitle}</div>}
        </div>
        {right && <div className="shrink-0">{right}</div>}
      </div>
      {children && <div className="mt-4">{children}</div>}
    </section>
  );
}

/** The navy band every main page opens with, the same as the home page. Content below overlaps its lower edge. */
export function PageBand({ title, subtitle, right, back, width = "max-w-[1400px]", overlap = true, children }:
  { title: ReactNode; subtitle?: ReactNode; right?: ReactNode; back?: ReactNode; width?: string; overlap?: boolean; children?: ReactNode }) {
  return (
    <section className="relative overflow-hidden bg-accent-700 text-white">
      <div aria-hidden className="pointer-events-none absolute -bottom-40 left-1/4 h-[320px] w-[520px] rounded-full bg-accent-500/50 blur-3xl" />
      <div aria-hidden className="absolute inset-x-0 bottom-0 h-1 bg-gradient-to-r from-sun-500 via-[#c2577a] to-[#3b8a8c]" />
      <div className={`relative mx-auto ${width} px-8 ${overlap ? "pb-14" : "pb-9"} pt-9`}>
        {back && <div className="mb-3 text-sm text-accent-100">{back}</div>}
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0 max-w-[760px]">
            <h1 className="text-[36px] leading-tight text-white">{title}</h1>
            {subtitle && <div className="mt-1.5 text-[15px] leading-relaxed text-accent-100">{subtitle}</div>}
          </div>
          {right && <div className="shrink-0">{right}</div>}
        </div>
        {children && <div className="mt-4">{children}</div>}
      </div>
    </section>
  );
}
