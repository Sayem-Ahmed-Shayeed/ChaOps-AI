// The form pieces every settings section uses: a segmented choice, a section, a labelled row and a number field.

import { type ReactNode } from "react";

/** `notBuilt` marks a choice the API does not accept yet: shown, labelled and not clickable. */
type Option<T extends string> = { value: T; label: string; hint?: string; notBuilt?: boolean };

// The API refuses these adapters until Tomal builds them (PLAN.md 10.3). Remove the flag when it accepts them.
const NOT_BUILT_HINT = "Not built yet. The API refuses this choice until the backend has the adapter (PLAN.md 10.3)";

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  disabled,
}: {
  value: T;
  options: Option<T>[];
  onChange: (v: T) => void;
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex flex-wrap overflow-hidden rounded-md ring-1 ring-stone-300" role="radiogroup">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          title={o.notBuilt ? NOT_BUILT_HINT : o.hint}
          disabled={disabled || o.notBuilt}
          onClick={() => value !== o.value && onChange(o.value)}
          className={`px-2.5 py-1 text-xs font-medium ${
            value === o.value
              ? "bg-leaf-700 text-white"
              : o.notBuilt
                ? "cursor-not-allowed bg-stone-50 text-stone-400"
                : "bg-white text-stone-700 hover:bg-leaf-50 disabled:opacity-50"
          }`}
        >
          {o.label}
          {o.notBuilt && <span className="ml-1 font-normal italic">not built yet</span>}
        </button>
      ))}
    </div>
  );
}

export function Section({ title, note, children, tone }: { title: string; note?: string; children: ReactNode; tone?: "danger" }) {
  return (
    <section
      className={`rounded-[var(--radius-card)] border ${tone === "danger" ? "border-red-300 bg-red-50" : "border-stone-200 bg-white"}`}
    >
      <header className="px-6 pt-5 pb-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{title}</h2>
        {note && <p className="text-xs text-stone-500">{note}</p>}
      </header>
      <div className="space-y-4 px-5 py-4">{children}</div>
    </section>
  );
}

export function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <p className="text-sm font-medium text-stone-800">{label}</p>
        {hint && <p className="text-xs text-stone-500">{hint}</p>}
      </div>
      {children}
    </div>
  );
}

export function NumField({
  label,
  value,
  onChange,
  step = 1,
  suffix,
  problem,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  step?: number;
  suffix?: string;
  problem?: string | null;
}) {
  return (
    <label className="block text-xs text-stone-600">
      {label}
      <span className="mt-1 flex items-center gap-1">
        <input
          type="number"
          step={step}
          value={Number.isNaN(value) ? "" : value}
          onChange={(e) => onChange(e.target.valueAsNumber)}
          className={`tabular w-28 rounded-md border bg-white px-2 py-1 text-sm text-stone-900 ${
            problem ? "border-red-400" : "border-stone-300"
          }`}
        />
        {suffix && <span className="text-stone-500">{suffix}</span>}
      </span>
      {problem && <span className="mt-1 block text-red-700">{problem}</span>}
    </label>
  );
}
