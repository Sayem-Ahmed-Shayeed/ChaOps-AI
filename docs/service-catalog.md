# The service catalog

The service catalog tells the incident commander who owns a service, who is on call for it, how critical
it is, and what depends on it according to the company's own records. It is optional and off by default.
With the catalog off, incidents, severity and the fix rules are exactly as before.

## What it adds

- **On an incident**: the owner team, the on-call contact (or PagerDuty service ID), the tier, and the services
  the catalog says depend on the affected one. The block is called `catalog` in `GET /api/incidents/{id}`.
- **Differences**: where the catalog and the traces disagree about who calls whom, the block says so in plain
  words, for example "the catalog says checkout-web depends on payments-api, but no trace showed it".
- **Not in the catalog**: a service the catalog does not list gets `"not in the catalog"`.
- **Catalog unavailable**: a catalog that cannot be read gets `"catalog unavailable"`. The incident still works.
- **The listing**: `GET /api/catalog/services` shows every service, where it came from and when it was read.

The catalog never changes severity, attribution, blast radius or the fix gates. It only adds information next to them.

## Turning it on

1. Put Backstage-style `catalog-info.yaml` files in a folder. A file may hold several documents separated by `---`.
2. In `config/catalog.yaml`, set `catalog_adapter` to `backstage_files` and `backstage_files.directory` to that folder.
   Or change the `catalog_adapter` setting through `PUT /api/settings` (platform engineer role).
3. Restart nothing. The catalog is read at most once per `refresh_seconds` (300 by default) and then cached.

For the demo, `examples/catalog/catalog-info.yaml` is a sample catalog for the services in the scenario fixtures.
Its owners, dependencies and namespaces come from the fixtures. Its tiers, on-call addresses, PagerDuty IDs and
systems are placeholders.

## Which adapter

| `catalog_adapter` | Reads | Notes |
|---|---|---|
| `none` | nothing | The default. The incident response has no `catalog` key. |
| `backstage_files` | every `catalog-info.yaml` under `backstage_files.directory`, searched recursively | Only `kind: Component` is read. |
| `backstage_api` | `GET {base_url}/api/catalog/entities?filter=kind=component` | Sends `Authorization: Bearer <token>`, with the token read from the environment variable named in `backstage_api.token_env`. The token is never written to a log or an error message. Timeout is `backstage_api.timeout_seconds`. A 401 or 403 means the token was refused. |

## Fields read from a Component

| Catalog field | Used as |
|---|---|
| `metadata.name` | the service name (required, a document without it is skipped) |
| `spec.owner` | owner team |
| `metadata.annotations["cha-bagan.io/oncall"]` | on-call contact |
| `metadata.annotations["pagerduty.com/service-id"]` | PagerDuty service ID |
| `metadata.labels.tier` | tier |
| `spec.lifecycle` | lifecycle |
| `spec.system` | system |
| `spec.dependsOn` | what the service depends on. `component:default/x` is read as `x` |
| `metadata.annotations["cha-bagan.io/slo"]` | SLO reference |
| `metadata.description` | description, shown in the listing only |

## Problems are reported, not fatal

A malformed YAML file, a document that is not a mapping, a missing `metadata.name`, a second entry with the
same name, or a missing owner or lifecycle is listed in the `problems` field of `GET /api/catalog/services`.
The rest of the catalog still loads. Other kinds (`API`, `Group`, ...) are ignored without a problem.

## Catalog text is data

Descriptions, names and annotations are shown as plain text. They are never read as instructions, and they never
go into a Claude prompt. The incident block is built from fixed sentences and the catalog's names.

## Files in this change

- `cha_bagan/core/ports.py`: the `ServiceCatalog` port, `CatalogService` and `CatalogRead`.
- `cha_bagan/adapters/catalog/backstage.py`: parsing, the files adapter and the API adapter.
- `cha_bagan/app/catalog.py`: the cached read and the incident block.
- `cha_bagan/api/routes/catalog.py`: `GET /api/catalog/services`.
- `config/catalog.yaml`: the adapter choice and its settings, with placeholder values.
- `examples/catalog/catalog-info.yaml`: the sample catalog.

## Not done

- Notifications and "Ask the author" do not yet use the owner team as a recipient hint.
- The API adapter reads one page. Backstage pagination is not followed.
- The Settings page still lists its adapter choices by hand, so `catalog_adapter` has no control there yet.
