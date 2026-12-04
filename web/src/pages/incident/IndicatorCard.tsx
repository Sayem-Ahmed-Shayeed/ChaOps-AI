// Question 1: are real users hurt? The user-visible error rate and what each exclusion removed (R1).

import { NumberLink, type RowsRequest } from "../../components/SourceRows";
import { Badge, Card, EvidenceChip, HonestyChip, Stat } from "../../components/ui";
import { bstTime, count, percent } from "../../format";
import type { HonestyLabel, Indicator } from "../../types";

export function IndicatorCard({
  indicator,
  label,
  onEvidence,
}: {
  indicator: Indicator | null;
  label?: HonestyLabel;
  onEvidence: (id: string) => void;
}) {
  if (!indicator) {
    return (
      <Card step="1" title="Are real users hurt?">
        <p className="text-sm text-stone-600">The indicator has not been computed yet.</p>
      </Card>
    );
  }
  const uv = indicator.user_visible;
  const metrics = indicator.metrics_path;
  const window = indicator.window;
  const failedCounted: RowsRequest = {
    kind: "requests",
    rule: "counted",
    outcome: "error",
    title: "Failed user requests, after the exclusions",
    expected: uv.errors,
  };

  return (
    <Card step="1" title="Are real users hurt?" aside={<HonestyChip label={label} />}>
      {indicator.no_data ? (
        <div className="rounded-lg bg-stone-50 px-4 py-3">
          <p className="font-display text-2xl font-medium tracking-[-0.02em] text-stone-800">No data</p>
          <p className="mt-1 text-sm text-stone-600">
            No requests are left after the exclusions. This is not 0% and not 100%, and it never pages.
          </p>
        </div>
      ) : (
        <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
          <div>
            <p className="tabular font-display text-5xl font-medium tracking-[-0.02em] leading-none text-leaf-900">
              <NumberLink rows={failedCounted}>{percent(uv.error_rate)}</NumberLink>
            </p>
            <p className="mt-1 text-sm text-stone-600">of user requests failed</p>
          </div>
          <dl className="grid flex-1 grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
            <Stat label="Failed / counted">
              <NumberLink rows={failedCounted}>{count(uv.errors)}</NumberLink> /{" "}
              <NumberLink rows={{ kind: "requests", rule: "counted", title: "User requests counted, after the exclusions", expected: uv.total }}>
                {count(uv.total)}
              </NumberLink>
            </Stat>
            <Stat label="Measured at">{indicator.measured_at}</Stat>
            <Stat label="Window">{window ? `${bstTime(window.start)} to ${bstTime(window.end)}` : "unknown"}</Stat>
            <Stat label="Before exclusions" hint="Every request in the file, nothing removed">
              {percent(indicator.raw.error_rate)} (
              <NumberLink
                rows={{ kind: "requests", outcome: "error", title: "Failed requests before the exclusions", expected: indicator.raw.errors }}
              >
                {count(indicator.raw.errors)}
              </NumberLink>{" "}
              /{" "}
              <NumberLink rows={{ kind: "requests", title: "Every request in the file", expected: indicator.raw.total }}>
                {count(indicator.raw.total)}
              </NumberLink>
              )
            </Stat>
          </dl>
        </div>
      )}

      {(indicator.shed_rate ?? 0) > 0 && (
        <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          The edge rate limiter shed <span className="font-semibold">{percent(indicator.shed_rate)}</span> of requests.
          They are removed from the error rate and counted per rule below.
        </p>
      )}
      {indicator.canary && (
        <p className="mt-4 rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-900">
          Canary traffic on its own: {count(indicator.canary.errors)} errors of {count(indicator.canary.total)} (
          {percent(indicator.canary.error_rate)}). It is excluded from the user-visible rate.
        </p>
      )}

      <h3 className="mt-5 text-sm font-semibold text-stone-800">Exclusion rules, in order</h3>
      <p className="text-xs text-stone-500">Each request is removed by the first enabled rule that matches.</p>
      <div className="mt-2 overflow-x-auto">
        <table className="tabular w-full text-sm">
          <thead>
            <tr className="border-b border-stone-200 text-left text-xs text-stone-500">
              <th className="py-1.5 pr-3 font-medium">Rule</th>
              <th className="py-1.5 pr-3 text-right font-medium">Removed requests</th>
              <th className="py-1.5 pr-3 text-right font-medium">Removed errors</th>
              <th className="py-1.5 text-right font-medium">Error rate without this rule</th>
            </tr>
          </thead>
          <tbody>
            {indicator.exclusions.map((rule, i) => (
              <tr key={rule.rule_id} className={`border-b border-stone-100 ${rule.enabled ? "" : "text-stone-400"}`}>
                <td className="py-2 pr-3">
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-stone-400">{i + 1}</span>
                    <span className="font-mono text-xs break-all">{rule.rule_id}</span>
                    {!rule.enabled && <Badge>off</Badge>}
                  </div>
                  <p className="mt-0.5 text-xs text-stone-500">{rule.explanation}</p>
                </td>
                <td className="py-2 pr-3 text-right">
                  <NumberLink
                    rows={{ kind: "requests", rule: rule.rule_id, title: `Requests removed by ${rule.rule_id}`, expected: rule.removed_requests }}
                  >
                    {count(rule.removed_requests)}
                  </NumberLink>
                </td>
                <td className="py-2 pr-3 text-right">
                  <NumberLink
                    rows={{
                      kind: "requests",
                      rule: rule.rule_id,
                      outcome: "error",
                      title: `Failed requests removed by ${rule.rule_id}`,
                      expected: rule.removed_errors,
                    }}
                  >
                    {count(rule.removed_errors)}
                  </NumberLink>
                </td>
                <td className="py-2 text-right">{percent(rule.error_rate_without_rule)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {metrics && (
        <div
          className={`mt-4 flex flex-wrap items-center gap-2 rounded-lg px-3 py-2 text-sm ${
            metrics.agrees ? "bg-leaf-50 text-leaf-900" : "bg-red-50 text-red-900"
          }`}
        >
          <span>
            Metric route: {count(metrics.errors)} / {count(metrics.total)} ({percent(metrics.error_rate)}).{" "}
            {metrics.agrees ? "Agrees with the request route." : "Disagrees with the request route. Both are shown."}
          </span>
          {metrics.evidence_ids.map((id) => (
            <EvidenceChip key={id} id={id} onOpen={onEvidence} />
          ))}
          {metrics.note && <span className="w-full text-xs">{metrics.note}</span>}
        </div>
      )}
    </Card>
  );
}
