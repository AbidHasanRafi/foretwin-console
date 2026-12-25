"""Command line: ``foretwin-console web`` and ``foretwin-console terminal``."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

DEMO = Path("demo_data")


def _state(path: Path | None) -> Path:
    """The repository to open; without ``--state`` the demo, which is created on first use."""
    if path is None:
        if not DEMO.exists():
            from foretwin_console.demo import build_demo

            print("Creating the synthetic demo data (first run only) ...", flush=True)
            build_demo(DEMO)
        path = DEMO
    if not (path / "base.npz").is_file():
        sys.exit(f"error: no twin repository at {path} (base.npz not found)")
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="foretwin-console", description="Read-only consoles for a ForeTwin repository."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    web = sub.add_parser("web", help="web console in the browser")
    term = sub.add_parser("terminal", help="full-screen text console")
    for p in (web, term):
        p.add_argument("--state", type=Path, help="twin repository folder (default: demo data)")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--no-browser", action="store_true", help="do not open the browser")
    term.add_argument("--version", type=int, help="version to open (default: latest)")
    term.add_argument("--block", type=int, default=0, help="block to select")
    term.add_argument("--light", action="store_true", help="light colour theme")
    args = parser.parse_args(argv)
    state = _state(args.state)

    if args.command == "terminal":
        from foretwin_console.console import run_console

        run_console(state, args.version, args.block, args.light)
        return

    import uvicorn

    from foretwin_console.webapp import create_app

    app = create_app(state)
    url = f"http://{args.host}:{args.port}"
    print(f"ForeTwin web console: {url}  (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        timer = threading.Timer(1.0, webbrowser.open, [url])
        timer.daemon = True
        timer.start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
