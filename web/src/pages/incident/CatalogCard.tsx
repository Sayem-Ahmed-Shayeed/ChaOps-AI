// "From the service catalog": who owns the affected service, who is on call, its tier and what depends on it.
// Off when the catalog adapter is none (the block is then absent). Every catalog text is plain data.

import { Badge, Card } from "../../components/ui";
import type { CatalogBlock } from "../../types";

export function CatalogCard({ catalog }: { catalog?: CatalogBlock | null }) {
  if (!catalog) return null;
  const aside = catalog.read_at ? <span className="text-[12px] text-stone-500">read {catalog.read_at}</span> : null;
  return (
    <Card step="3" title="From the service catalog" aside={aside}>
      {catalog.status === "unavailable" && (
        <div className="space-y-2">
          <Badge tone="amber">catalog unavailable</Badge>
          <p className="text-sm text-stone-600">{catalog.reason}</p>
        </div>
      )}
      {catalog.status === "not_listed" && (
        <p className="text-sm text-stone-600">
          <span className="font-mono">{catalog.service}</span> is not in the catalog.
        </p>
      )}
      {catalog.status === "listed" && (
        <div className="space-y-4">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
            <Field label="Owner team" value={catalog.owner_team} />
            <Field label="On call" value={catalog.oncall ?? catalog.pagerduty_service_id} />
            <Field label="Tier" value={catalog.tier} />
            <Field label="Lifecycle" value={catalog.lifecycle} />
          </dl>
          <div>
            <p className="label-mono mb-1.5 text-stone-500">Depends on (catalog)</p>
            <Names names={catalog.depends_on ?? []} empty="nothing listed" />
          </div>
          <div>
            <p className="label-mono mb-1.5 text-stone-500">Depended on by (catalog)</p>
            <Names names={catalog.dependents ?? []} empty="nothing listed" />
          </div>
          {(catalog.differences ?? []).length > 0 && (
            <ul className="space-y-1.5">
              {(catalog.differences ?? []).map((d) => (
                <li key={d.text} className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                  {d.text}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}

function Field({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <dt className="text-stone-500">{label}</dt>
      <dd className="font-medium text-stone-900 [overflow-wrap:anywhere]">{value || "not set"}</dd>
    </div>
  );
}

function Names({ names, empty }: { names: string[]; empty: string }) {
  if (names.length === 0) return <p className="text-sm text-stone-500">{empty}</p>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {names.map((n) => (
        <Badge key={n} tone="sky">
          <span className="font-mono">{n}</span>
        </Badge>
      ))}
    </div>
  );
}
