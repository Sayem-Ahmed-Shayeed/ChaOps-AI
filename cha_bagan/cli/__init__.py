"""`sardar`: ChaOps-AI as a command-line tool.

    sardar up                     the API, the worker and the web app on one port, then opens the browser
    sardar investigate A          load a scenario and print the four answers in the terminal
    sardar ask INC-0001 "why?"    Ask Sardar a question about one incident, as on its page
    sardar scenarios              the scenarios that can be loaded
    sardar init                   set up the working folder: Claude key and live telemetry addresses
    sardar doctor                 what Sardar will use, and what is missing
    sardar scorecard              every scenario against the organisers' expected answers
    sardar reset                  delete the local database

Every command runs the same code as the web app: the same pipeline, worker, store and safety gates.
Standard library only, besides what the API already needs.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from cha_bagan import __version__, paths

from . import show

ACTOR = "sardar-cli"
LIVE_KEYS = ("PROMETHEUS", "LOKI", "TEMPO")


# ---------------------------------------------------------------------------- the working folder


def ensure_home() -> Path:
    """In an installed copy, fill the working folder from the bundle once. A checkout uses the repo."""
    home = paths.REPO_ROOT
    if not paths.INSTALLED:
        return home
    home.mkdir(parents=True, exist_ok=True)
    for name in ("config", "prompts"):
        if not (home / name).exists():
            shutil.copytree(paths.BUNDLED_DIR / name, home / name)
    env = home / ".env"
    if not env.exists() and (paths.BUNDLED_DIR / ".env.example").is_file():
        shutil.copyfile(paths.BUNDLED_DIR / ".env.example", env)
    (home / "data").mkdir(exist_ok=True)
    return home


def _env_lines() -> list[str]:
    env = paths.REPO_ROOT / ".env"
    return env.read_text(encoding="utf-8").splitlines() if env.is_file() else []


def load_env() -> None:
    """Export the CHA_BAGAN_* settings from .env (live telemetry addresses). The API key stays where it is."""
    for line in _env_lines():
        name, sep, value = line.partition("=")
        name = name.strip()
        if sep and name.startswith("CHA_BAGAN_"):
            os.environ.setdefault(name, value.strip().strip('"').strip("'"))


def _set_env_values(values: dict[str, str]) -> None:
    lines, done = _env_lines(), set()
    for i, line in enumerate(lines):
        name = line.partition("=")[0].strip()
        if name in values:
            lines[i] = f"{name}={values[name]}"
            done.add(name)
    lines += [f"{name}={value}" for name, value in values.items() if name not in done]
    (paths.REPO_ROOT / ".env").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _key_is_set() -> bool:
    from cha_bagan.adapters.reasoning.claude import _api_key

    return bool(_api_key())


def open_store():
    from cha_bagan.adapters.config_files import database_path
    from cha_bagan.adapters.telemetry_live import LiveTelemetryStore

    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return LiveTelemetryStore(path)


# ---------------------------------------------------------------------------- commands


def cmd_up(args: argparse.Namespace) -> int:
    s = show.style_for()
    if _port_in_use(args.host, args.port):
        print(s.red(f"Port {args.port} is already in use. Stop what runs there, or use --port."))
        return 1
    import uvicorn

    web_ready = (paths.WEB_DIST_DIR / "index.html").is_file()
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    open_store()  # creates the database before two processes race for it
    worker = subprocess.Popen([sys.executable, "-m", "cha_bagan.worker"], cwd=paths.REPO_ROOT, env=os.environ.copy())
    print(s.bold("Sardar is up.") + f"  Web app and API: {s.cyan(url)}   API docs: {url}/api/docs")
    if not web_ready:
        print(s.amber("The web app is not built here, so only the API runs. Build it with: cd web && npm run build"))
    print(s.dim("Worker started. Press Ctrl+C to stop everything."))
    if web_ready and not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    try:
        uvicorn.run("cha_bagan.cli.web:create", factory=True, host=args.host, port=args.port, log_level="warning")
    except KeyboardInterrupt:
        pass
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
        print("Sardar stopped.")
    return 0


def _port_in_use(host: str, port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1" if host == "0.0.0.0" else host, port)) == 0


def _open_when_ready(url: str) -> None:
    for _ in range(60):
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.5)


def cmd_scenarios(args: argparse.Namespace) -> int:
    from cha_bagan.adapters.fixtures.catalog import list_scenarios

    s = show.style_for()
    for info in list_scenarios():
        if info.part == "agentic":
            continue
        reading = f"[{info.reading}]" if info.reading else ""
        print(f"  {s.bold(info.id):<24} {reading:<12} {s.dim(info.title or '')}")
    print(s.dim("\nRun one with: sardar investigate <id>   (Part I ids take --reading part1 or corrected)"))
    return 0


def cmd_investigate(args: argparse.Namespace) -> int:
    from cha_bagan.adapters.fixtures.catalog import find_scenario
    from cha_bagan.app.commands import Refused, decide_attribution
    from cha_bagan.app.runs import start_run
    from cha_bagan.app.settings import current_settings, save_settings
    from cha_bagan.worker.jobs import run_once

    # With --json, stdout carries one JSON document (a list of incidents) and the progress lines go to stderr
    s = show.style_for(sys.stderr if args.json else sys.stdout)

    def note(text: str) -> None:
        print(text, file=sys.stderr if args.json else sys.stdout)

    store = open_store()
    if args.ai:
        save_settings(store, {"reasoning_adapter": args.ai}, ACTOR, "platform_engineer")
    info = find_scenario(args.scenario, args.reading)
    if info is None or info.part == "agentic":
        note(s.red(f"No scenario {args.scenario!r} with reading {args.reading!r}. See: sardar scenarios"))
        return 1
    adapter = current_settings(store).get("reasoning_adapter")
    using = "Claude, checked by the rules" if adapter == "llm" and _key_is_set() else "the rules engine"
    note(s.dim(f"Loading {info.path} as a new run. Reasoning: {using}."))
    started = time.monotonic()
    run_id = start_run(store, info)
    while store.job_status(run_id) in ("queued", "running"):
        if not run_once(store):  # a running `sardar up` worker may take the job instead
            time.sleep(0.3)
        if time.monotonic() - started > args.timeout:
            note(s.red(f"Still analysing after {args.timeout} s. It goes on in the background."))
            return 1
    took = time.monotonic() - started
    if store.job_status(run_id) == "failed":
        note(s.red(f"The analysis failed: {store.job_reason(run_id)}"))
        return 1
    incident_ids = store.incident_ids(run_id)
    note(s.dim(f"{run_id} analysed in {took:.1f} s."))
    if args.json:
        print(json.dumps([store.incident(i) for i in incident_ids], indent=2, default=str))
        return 0
    if not incident_ids:
        print(s.green("No incident: ") + (store.job_reason(run_id) or "the objective holds."))
        return 0
    for incident_id in incident_ids:
        data = store.incident(incident_id)
        show.incident(s, data)
        attribution = data.get("attribution") or {}
        confirmable = attribution.get("status") != "declined" and attribution.get("cause")
        if data.get("status") in ("NEEDS_REVIEW", "ATTRIBUTED") and confirmable:
            if args.confirm or (sys.stdin.isatty() and not args.no_input and _ask("Confirm this cause?")):
                try:
                    decide_attribution(store, incident_id, "confirm", "confirmed in the terminal", ACTOR, "sre")
                except Refused as problem:
                    print(s.red(f"Not confirmed: {problem}"))
                    continue
                data = store.incident(incident_id)
                print(s.dim(f"Cause confirmed by {ACTOR} (recorded in the incident history)."))
                show.safe_fix(s, data)
                print()
        if data.get("plan"):
            print(s.dim(f"Dry-run, approve and run the fix in the web app: sardar up, then open {incident_id}."))
        else:
            print(s.dim(f"See the evidence and history in the web app: sardar up, then open {incident_id}."))
        print(s.dim(f'Ask about it: sardar ask {incident_id} "why is this the cause?"'))
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    """Ask Sardar, as on the incident page: the same read-only answer from the incident's checked record."""
    from cha_bagan.app import chat
    from cha_bagan.app.settings import current_settings

    s = show.style_for(sys.stdout)
    store = open_store()
    stored = store.incident(args.incident)
    if stored is None:
        print(s.red(f"No incident {args.incident!r}. Load one first: sardar investigate A"))
        return 1
    question = " ".join(args.question).strip()
    if not question or len(question) > 500:
        print(s.red("Ask one question of 1 to 500 characters."))
        return 1
    lang = args.lang or str(current_settings(store).get("language", "en"))
    reply = chat.ask(store, stored, question, [], lang if lang in ("en", "bn") else "en")
    if args.json:
        print(json.dumps(reply, indent=2, ensure_ascii=False))
        return 0
    source = "Claude, checked against the record" if reply.get("source") == "claude" else "the rules"
    print(s.bold(f"Sardar on {args.incident}") + s.dim(f"  (answered by {source})"))
    print()
    print(reply.get("answer", ""))
    if reply.get("evidence_ids"):
        print()
        print(s.dim("Evidence: " + ", ".join(str(e) for e in reply["evidence_ids"])))
    if reply.get("note"):
        print(s.amber(reply["note"]))
    return 0


def _ask(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def cmd_init(args: argparse.Namespace) -> int:
    s = show.style_for()
    home = ensure_home()
    print(s.bold("Sardar setup.") + f" Working folder: {home}")
    print(s.dim("Press Enter to keep what is there. Nothing here is sent anywhere."))
    values: dict[str, str] = {}
    if _key_is_set():
        print("Claude API key: set. " + s.dim("(Leave empty to keep it.)"))
    else:
        print("Claude API key: not set. Without one, the rules engine answers on its own.")
    key = getpass.getpass("Claude API key (hidden): ").strip()
    if key:
        values["ANTHROPIC_API_KEY"] = key
    print("\nLive telemetry. Leave these empty to use the recorded scenario data.")
    for name in LIVE_KEYS:
        env_name = f"CHA_BAGAN_{name}_URL"
        current = os.environ.get(env_name, "")
        answer = input(f"  {name.title()} address{f' [{current}]' if current else ''}: ").strip()
        if answer:
            values[env_name] = answer
    if values:
        _set_env_values(values)
        print(s.green(f"\nSaved to {home / '.env'}") + s.dim(" (git ignores it)."))
    if any(k.endswith("_URL") for k in values):
        print("To read the live addresses, switch Settings -> Telemetry to Live in the web app (sardar up).")
    print("Next: " + s.bold("sardar investigate A") + " or " + s.bold("sardar up"))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from cha_bagan.adapters.config_files import database_path
    from cha_bagan.app.settings import current_settings

    s = show.style_for()
    ok, bad = s.green("ok "), s.red("no ")

    def line(good: bool, text: str) -> None:
        print(f"  {ok if good else bad} {text}")

    print(s.bold(f"Sardar {__version__}") + s.dim(f"  ({'installed' if paths.INSTALLED else 'repo checkout'})"))
    line(paths.CONFIG_DIR.is_dir(), f"settings: {paths.CONFIG_DIR}")
    line(paths.fixtures_dir().is_dir(), f"scenario data: {paths.fixtures_dir()}")
    line((paths.WEB_DIST_DIR / "index.html").is_file(), f"web app: {paths.WEB_DIST_DIR}")
    line(True, f"database: {database_path()}")
    line(_key_is_set(), "Claude API key " + ("set" if _key_is_set() else "not set: the rules engine answers alone"))
    settings = current_settings(open_store())
    print(f"       reasoning: {settings.get('reasoning_adapter')}   telemetry: {settings.get('telemetry_adapter')}")
    for name in LIVE_KEYS:
        print(s.dim(f"       {name.lower()}: {os.environ.get(f'CHA_BAGAN_{name}_URL', '(default, localhost)')}"))
    return 0


def cmd_scorecard(args: argparse.Namespace) -> int:
    from cha_bagan.scorecard.__main__ import main as scorecard

    sys.argv = ["sardar scorecard", *(["--json"] if args.json else [])]
    return scorecard()


def cmd_reset(args: argparse.Namespace) -> int:
    from cha_bagan.adapters.config_files import database_path

    db = database_path()
    if not args.yes and not _ask(f"Delete every incident, run and history in {db}?"):
        print("Nothing deleted.")
        return 1
    for suffix in ("", "-wal", "-shm"):
        Path(f"{db}{suffix}").unlink(missing_ok=True)
    shutil.rmtree(paths.DATA_DIR / "gitops", ignore_errors=True)
    print("Database deleted. It is created again on the next start.")
    return 0


# ---------------------------------------------------------------------------- entry point


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="sardar",
        description="Sardar, an AI incident commander for a service mesh (ChaOps-AI).",
        epilog="Start with: sardar investigate A   or   sardar up",
    )
    top.add_argument("--version", action="version", version=f"sardar {__version__}")
    sub = top.add_subparsers(dest="command", metavar="<command>")

    up = sub.add_parser("up", help="run the API, the worker and the web app, and open the browser")
    up.add_argument("--port", type=int, default=8001)
    up.add_argument("--host", default="127.0.0.1")
    up.add_argument("--no-browser", action="store_true", help="do not open the browser")
    up.set_defaults(run=cmd_up)

    inv = sub.add_parser("investigate", help="load a scenario and print the four answers")
    inv.add_argument("scenario", help="a scenario id, for example A, I or variants/http2 (see: sardar scenarios)")
    inv.add_argument("--reading", choices=("corrected", "part1"), default="corrected",
                     help="for Part I files: which reading of the statement (default: corrected)")
    inv.add_argument("--ai", choices=("llm", "rules"), help="switch the reasoning adapter first (same as Settings)")
    inv.add_argument("--confirm", action="store_true", help="confirm the proposed cause without asking")
    inv.add_argument("--no-input", action="store_true", help="never ask a question")
    inv.add_argument("--json", action="store_true", help="print the incidents as one JSON list (progress goes to stderr)")
    inv.add_argument("--timeout", type=int, default=300, help="seconds to wait for the analysis (default 300)")
    inv.set_defaults(run=cmd_investigate)

    ask = sub.add_parser("ask", help="ask Sardar a question about one incident (read-only)")
    ask.add_argument("incident", help="an incident id, for example INC-0001")
    ask.add_argument("question", nargs="+", help="the question, for example: why is payments-api not the cause")
    ask.add_argument("--lang", choices=("en", "bn"), help="the answer's language (default: the Settings language)")
    ask.add_argument("--json", action="store_true", help="print the answer as JSON")
    ask.set_defaults(run=cmd_ask)

    sub.add_parser("scenarios", help="list the scenarios that can be loaded").set_defaults(run=cmd_scenarios)
    sub.add_parser("init", help="set the Claude key and the live telemetry addresses").set_defaults(run=cmd_init)
    sub.add_parser("doctor", help="show what Sardar will use, and what is missing").set_defaults(run=cmd_doctor)

    card = sub.add_parser("scorecard", help="check every scenario against the expected answers")
    card.add_argument("--json", action="store_true")
    card.set_defaults(run=cmd_scorecard)

    reset = sub.add_parser("reset", help="delete the local database")
    reset.add_argument("--yes", action="store_true", help="do not ask first")
    reset.set_defaults(run=cmd_reset)
    return top


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = parser().parse_args(argv)
    if not getattr(args, "run", None):
        parser().print_help()
        return 0
    ensure_home()
    load_env()
    try:
        return int(args.run(args) or 0)
    except KeyboardInterrupt:
        return 130
