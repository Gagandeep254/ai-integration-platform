"""Command line for the platform.

    aiplatform tools
    aiplatform run blog '{"topic": "Python virtual environments"}'
    aiplatform run launch-kit '{"topic": "RAG for beginners", "sender_name": "Gagandeep"}'
    aiplatform history
    aiplatform show JOB_ID
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime

from pydantic import ValidationError

from aiplatform.models import Job
from aiplatform.runner import Platform, UnknownTool


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aiplatform", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("tools", help="list the tools and workflows")
    run = sub.add_parser("run", help="run a tool or workflow")
    run.add_argument("tool")
    run.add_argument("request", help="the request as JSON (or @file.json)")
    run.add_argument("--json", action="store_true", help="print the whole job as JSON")
    hist = sub.add_parser("history", help="recent jobs")
    hist.add_argument("--tool")
    hist.add_argument("--limit", type=int, default=20)
    show = sub.add_parser("show", help="one job's result")
    show.add_argument("job_id")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    platform = Platform()

    if args.command == "tools":
        for t in platform.tools.values():
            print(f"{t.key:12} {t.kind:9} ~{t.minutes} min  {t.name}: {t.description}")
    elif args.command == "run":
        text = args.request
        if text.startswith("@"):
            with open(text[1:], encoding="utf-8") as fh:
                text = fh.read()
        try:
            platform.validate(args.tool, json.loads(text))
        except UnknownTool:
            sys.exit(f"unknown tool '{args.tool}'; run 'aiplatform tools'")
        except (ValidationError, json.JSONDecodeError) as exc:
            sys.exit(f"invalid request: {exc}")
        job = platform.submit(args.tool, json.loads(text))
        seen = 0
        while True:  # print progress as it arrives
            current = platform.get(job.id)
            for line in current.progress[seen:]:
                print(f"· {line.message}", file=sys.stderr)
            seen = len(current.progress)
            if current.state in {"done", "failed"}:
                break
            time.sleep(1)
        print_job(current, as_json=args.json)
    elif args.command == "history":
        for j in platform.history(tool=args.tool, limit=args.limit):
            when = datetime.fromtimestamp(j.created).strftime("%Y-%m-%d %H:%M")
            score = j.summary.score if j.summary and j.summary.score is not None else "–"
            print(f"{j.id}  {when}  {j.tool:10} {j.state:7} {score!s:>3}  {j.title[:60]}")
    elif args.command == "show":
        job = platform.get(args.job_id)
        if job is None:
            sys.exit("job not found")
        print_job(job, as_json=False)
    platform.shutdown()


def print_job(job: Job, *, as_json: bool) -> None:
    if as_json:
        print(job.model_dump_json(indent=2))
        return
    if job.state == "failed":
        sys.exit(f"failed: {job.error}")
    s = job.summary
    print(s.text)
    ready = "ready" if s.ready else "needs work" if s.ready is not None else ""
    print(f"\n--- {s.title} · score {s.score if s.score is not None else '–'}/100 · {ready} "
          f"· {job.seconds:.0f}s · job {job.id}", file=sys.stderr)
    for key, value in s.stats.items():
        print(f"    {key}: {value}", file=sys.stderr)


if __name__ == "__main__":
    main()
