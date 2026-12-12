"""Cyclemark local command line."""
import argparse
from contextlib import closing
import json
import sys

from .ledger.service import Store
from .workbench.contracts import OPERATIONS
from .workbench.observe import bench, demo, fuzz, temporary_demo
from .workbench.service import Workbench, serve


def positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def parse():
    parser = argparse.ArgumentParser(prog="cyclemark")
    parser.add_argument("--database", default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo")
    action = sub.add_parser("action")
    action.add_argument("name", choices=OPERATIONS)
    action.add_argument("payload", help='JSON body or "-" for standard input')
    metrics = sub.add_parser("bench")
    metrics.add_argument("--size", type=positive, default=1000)
    metrics.add_argument("--runs", type=positive, default=5)
    trial = sub.add_parser("fuzz")
    trial.add_argument("--size", type=positive, default=80)
    trial.add_argument("--turns", type=positive, default=10)
    trial.add_argument("--seed", type=int, default=11)
    gateway = sub.add_parser("serve")
    gateway.add_argument("--host", default="127.0.0.1")
    gateway.add_argument("--port", type=int, default=24330)
    return parser.parse_args()


def main():
    args = parse()
    if args.command == "serve":
        serve(args.host, args.port, args.database or "/tmp/cyclemark.db")
        return 0
    if args.command == "action":
        text = sys.stdin.read() if args.payload == "-" else args.payload
        try:
            payload = json.loads(text)
            if not isinstance(payload, dict):
                raise ValueError("action payload must be an object")
            with closing(Store(args.database or "cyclemark.db")) as store:
                response = Workbench(store).action(args.name, payload)
            print(response.encode().decode())
            return 0 if response.status == 200 else 1
        except (OSError, ValueError) as error:
            print(json.dumps({"error": str(error)}), file=sys.stderr)
            return 1
    if args.command == "demo":
        value = demo(args.database) if args.database else temporary_demo()
    elif args.command == "bench":
        value = bench(args.size, args.runs)
    else:
        value = fuzz(args.size, args.turns, args.seed)
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
