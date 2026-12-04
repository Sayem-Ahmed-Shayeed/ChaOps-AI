// Display helpers. Times are stored in UTC and always shown in BST (+06:00, PLAN.md section 6).

const ZONE = "Asia/Dhaka"; // Bangladesh Standard Time, +06:00 all year

const timeFmt = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const timeSecFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: ZONE,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
const dateTimeFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: ZONE,
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

function parse(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** "02:05 BST" */
export function bstTime(iso: string | null | undefined, seconds = false): string {
  const d = parse(iso);
  if (!d) return "unknown";
  return `${(seconds ? timeSecFmt : timeFmt).format(d)} BST`;
}

/** "3 Dec, 02:05 BST" */
export function bstDateTime(iso: string | null | undefined): string {
  const d = parse(iso);
  if (!d) return "unknown";
  return `${dateTimeFmt.format(d)} BST`;
}

/**
 * A rate as a percentage. Small rates keep their precision: 0.07% must never read as 0.7%
 * (PLAN.md 12.11). Pass `digits` to force a fixed number of decimals.
 */
export function percent(rate: number | null | undefined, digits?: number): string {
  if (rate === null || rate === undefined || Number.isNaN(rate)) return "no data";
  const pct = rate * 100;
  if (digits !== undefined) return `${pct.toFixed(digits)}%`;
  if (pct === 0) return "0%";
  const abs = Math.abs(pct);
  return `${pct.toFixed(abs >= 1 ? 1 : abs >= 0.1 ? 2 : 3)}%`;
}

/** A burn rate: "142×", "11.8×", "0.7×". */
export function burnX(burn: number | null | undefined): string {
  if (burn === null || burn === undefined || Number.isNaN(burn)) return "n/a";
  if (Math.abs(burn) >= 100) return `${Math.round(burn)}×`;
  return `${Number(burn.toFixed(1))}×`;
}

/** 30000 -> "30,000" */
export function count(n: number | null | undefined): string {
  if (n === null || n === undefined) return "n/a";
  return n.toLocaleString("en-US");
}

/** "AWAITING_APPROVAL" -> "Awaiting approval", "pool_overflow" -> "Pool overflow" */
// Kept in capitals by words(): "ai_unavailable" reads "AI unavailable", not "Ai unavailable".
const ACRONYMS = new Set(["ai", "slo", "sli", "pr", "id", "llm"]);

export function words(token: string | null | undefined): string {
  if (!token) return "";
  const s = token
    .replace(/[_-]+/g, " ")
    .toLowerCase()
    .split(" ")
    .map((w) => (ACRONYMS.has(w) ? w.toUpperCase() : w))
    .join(" ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** "assumed:rate_held" -> "assumed, rate held" */
/** Text from the API as a sentence: the first letter in capitals. The rest is left as the API wrote it. */
export function sentence(text: string | null | undefined): string {
  if (!text) return "";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function sourceLabel(source: string | null | undefined): string {
  if (!source) return "";
  const [kind, detail] = source.split(":");
  return detail ? `${kind}, ${words(detail).toLowerCase()}` : kind;
}

const stampFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: ZONE,
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const dayKeyFmt = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit" });
const dayLabelFmt = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, weekday: "short" });
const shortDateFmt = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, weekday: "short", day: "numeric", month: "short" });

/** "SAT 5 DEC · 01:52": the mono date line above a page title. */
export function bstStamp(iso: string | null | undefined): string {
  const d = parse(iso);
  if (!d) return "";
  const parts = Object.fromEntries(stampFmt.formatToParts(d).map((p) => [p.type, p.value]));
  return `${parts.weekday} ${parts.day} ${parts.month} · ${parts.hour}:${parts.minute}`.toUpperCase();
}

/** "2026-12-05", the BST calendar day of a time. */
export function bstDayKey(iso: string | Date | null | undefined): string {
  const d = iso instanceof Date ? iso : parse(iso);
  return d ? dayKeyFmt.format(d) : "";
}

/** "Sat", the BST weekday of a time. */
export function bstWeekday(d: Date): string {
  return dayLabelFmt.format(d);
}

/** "Sat 5 Dec" */
export function bstShortDate(iso: string | Date | null | undefined): string {
  const d = iso instanceof Date ? iso : parse(iso);
  return d ? shortDateFmt.format(d) : "";
}
