"""The service catalog from Backstage (ports.ServiceCatalog). Owner: Tomal.

Two adapters, chosen by `catalog_adapter` in config/catalog.yaml:

- backstage_files: every catalog-info.yaml under a configured folder. A file may hold several documents.
- backstage_api: GET {base_url}/api/catalog/entities?filter=kind=component with a bearer token read from an
  environment variable. The token is never logged or put in an error message.

Only `kind: Component` is read. Anything else is ignored. A broken file or a document with a missing
field is reported in `problems` and skipped, never fatal. Every value is data: text from the catalog is
kept as it is and is never run as an instruction. Standard library only, plus the project's YAML reader.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from cha_bagan.adapters.config_files import read_yaml_documents
from cha_bagan.core.config import ConfigError
from cha_bagan.core.ports import CatalogRead, CatalogService, CatalogUnavailable

MAX_REPLY_BYTES = 5_000_000
FILE_NAMES = ("catalog-info.yaml", "catalog-info.yml")


def _text(value: Any) -> str | None:
    """A non-empty string, or None. Numbers are written as text. Anything else is not a value."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _ref(value: Any) -> str | None:
    """A Backstage entity reference such as component:default/ledger-service, reduced to the name."""
    text = _text(value)
    if text is None:
        return None
    tail = text.split(":", 1)[-1]  # drop the kind
    return tail.rsplit("/", 1)[-1] or None  # drop the namespace


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def parse_documents(documents: Iterable[Any], source: str, label: str) -> tuple[list[CatalogService], list[str]]:
    """Turn parsed YAML documents into services. Returns the services and one line per problem."""
    services: list[CatalogService] = []
    problems: list[str] = []
    for number, doc in enumerate(documents, start=1):
        where = f"{label}, document {number}"
        if doc is None:
            continue  # an empty document between two separators
        if not isinstance(doc, dict):
            problems.append(f"{where}: not a mapping, skipped")
            continue
        if doc.get("kind") != "Component":
            continue  # other kinds are not services and are not reported
        meta = _mapping(doc.get("metadata"))
        spec = _mapping(doc.get("spec"))
        annotations = _mapping(meta.get("annotations"))
        labels = _mapping(meta.get("labels"))
        name = _text(meta.get("name"))
        if name is None:
            problems.append(f"{where}: metadata.name is missing, skipped")
            continue
        missing = [key for key, value in (("spec.owner", spec.get("owner")), ("spec.lifecycle", spec.get("lifecycle")))
                   if _text(value) is None]
        if missing:
            problems.append(f"{where} ({name}): missing {', '.join(missing)}")
        raw_deps = spec.get("dependsOn") or []
        if not isinstance(raw_deps, list):
            problems.append(f"{where} ({name}): spec.dependsOn is not a list, ignored")
            raw_deps = []
        depends = tuple(dict.fromkeys(d for d in (_ref(item) for item in raw_deps) if d))
        if any(service.name == name for service in services):
            problems.append(f"{where} ({name}): a second entry with the same name, skipped")
            continue
        services.append(CatalogService(
            name=name,
            owner_team=_text(spec.get("owner")),
            oncall=_text(annotations.get("cha-bagan.io/oncall")),
            pagerduty_service_id=_text(annotations.get("pagerduty.com/service-id")),
            tier=_text(labels.get("tier")),
            lifecycle=_text(spec.get("lifecycle")),
            system=_text(spec.get("system")),
            depends_on=depends,
            slo_ref=_text(annotations.get("cha-bagan.io/slo")),
            source=source,
            description=_text(meta.get("description")),
        ))
    return services, problems


class BackstageFiles:
    name = "backstage_files"

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def read(self, now: datetime) -> CatalogRead:
        root = self.directory
        if not root.is_dir():
            raise CatalogUnavailable(f"the folder {root.name} does not exist")
        services: list[CatalogService] = []
        problems: list[str] = []
        paths = sorted(p for p in root.rglob("*") if p.is_file() and p.name in FILE_NAMES)
        for path in paths:
            label = path.relative_to(root).as_posix()
            try:
                documents = read_yaml_documents(path, label)
            except ConfigError as exc:
                problems.append(f"{label}: {exc}")
                continue
            except OSError as exc:
                problems.append(f"{label}: could not be read ({type(exc).__name__})")
                continue
            found, notes = parse_documents(documents, label, label)
            for service in found:
                if any(seen.name == service.name for seen in services):
                    problems.append(f"{label} ({service.name}): the name is already in another file, skipped")
                    continue
                services.append(service)
            problems.extend(notes)
        return CatalogRead(self.name, root.name, now, tuple(services), tuple(problems))


class BackstageApi:
    name = "backstage_api"

    def __init__(self, base_url: str, token_env: str | None, timeout_s: float) -> None:
        self.base_url = (base_url or "").strip()
        self.token_env = token_env
        self.timeout_s = timeout_s

    def read(self, now: datetime) -> CatalogRead:
        if not self.base_url.startswith(("http://", "https://")):
            raise CatalogUnavailable("base_url is not set in config/catalog.yaml")
        url = self.base_url.rstrip("/") + "/api/catalog/entities?filter=kind=component"
        headers = {"Accept": "application/json"}
        token = os.environ.get(self.token_env, "") if self.token_env else ""
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as reply:
                body = reply.read(MAX_REPLY_BYTES + 1)
        except urllib.error.HTTPError as exc:  # before URLError, which it extends
            if exc.code in (401, 403):
                raise CatalogUnavailable(f"HTTP {exc.code}: the catalog refused the token") from None
            raise CatalogUnavailable(f"HTTP {exc.code} from the catalog") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise CatalogUnavailable(f"no answer within {self.timeout_s:g}s ({type(exc).__name__})") from None
        if len(body) > MAX_REPLY_BYTES:
            raise CatalogUnavailable("the catalog reply is too large")
        try:
            entities = json.loads(body)
        except ValueError:
            raise CatalogUnavailable("the catalog reply is not JSON") from None
        if not isinstance(entities, list):
            raise CatalogUnavailable("the catalog reply is not a list of entities")
        services, problems = parse_documents(entities, "backstage_api", "catalog reply")
        return CatalogRead(self.name, "backstage_api", now, tuple(services), tuple(problems))


def make_catalog(adapter: str, config: dict[str, Any], root: Path) -> BackstageFiles | BackstageApi | None:
    """The adapter the setting names, configured from config/catalog.yaml. None when the catalog is off."""
    if adapter == "backstage_files":
        folder = _mapping(config.get("backstage_files")).get("directory") or "examples/catalog"
        path = Path(str(folder))
        return BackstageFiles(path if path.is_absolute() else root / path)
    if adapter == "backstage_api":
        api = _mapping(config.get("backstage_api"))
        timeout = api.get("timeout_seconds", 5)
        return BackstageApi(str(api.get("base_url") or ""), _text(api.get("token_env")), float(timeout))
    return None
