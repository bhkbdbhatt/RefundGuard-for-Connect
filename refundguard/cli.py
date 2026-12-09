import json
import os
import sys
import time
import uuid
from pathlib import Path

from .audit import AuditLog
from .intercept import Context, LogNotifier, process
from .policy import load_policy, money
from .server import serve
from .store import MemoryStore

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POLICY = ROOT / "policies" / "ecommerce-refund.v1.json"
DEFAULT_SCENARIOS = ROOT / "demo" / "scenarios.json"
DEFAULT_AUDIT = ROOT / "var" / "audit.jsonl"


def load_scenarios(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def build_context(policy_path: str, audit_path: str, secret: str) -> Context:
    Path(audit_path).parent.mkdir(parents=True, exist_ok=True)
    policy = load_policy(policy_path)
    audit = AuditLog(audit_path, secret=secret)
    store = MemoryStore(audit, secret)
    return Context(policy=policy, store=store, secret=secret, notifier=LogNotifier(), audit=audit)


def cmd_demo(args) -> int:
    secret = args.secret or "demo-secret"
    ctx = build_context(args.policy, args.audit, secret)
    scenarios = load_scenarios(Path(args.scenarios))

    print(f"{'scenario':28} {'amount':>10} {'exp.loss':>10}  {'verb':8} decision")
    print("-" * 84)
    # Run-scoped request ids: the store replays the audit on start, so reusing the
    # canned ids would make every later run an idempotent replay instead of a demo.
    run_id = uuid.uuid4().hex[:6]
    for item in scenarios:
        refund = dict(item["refund"])
        refund["request_id"] = f"{refund.get('request_id', 'req')}-{run_id}"
        event = {
            "contact_id": item["contact_id"],
            "customer": item["customer"],
            "refund": refund,
        }
        result = process(event, ctx)
        print(
            f"{item['name'][:28]:28} "
            f"{money(result['amount_cents']):>10} "
            f"{money(result['expected_loss_cents']):>10}  "
            f"{result['action']:8} {result['decision']}"
        )

    ok, detail = ctx.audit.verify()
    print("-" * 84)
    print(f"audit chain: {detail}")
    print(f"audit file : {args.audit}")
    return 0 if ok else 1


def cmd_serve(args) -> int:
    secret = args.secret or "demo-secret"
    ctx = build_context(args.policy, args.audit, secret)
    scenarios = load_scenarios(Path(args.scenarios))
    serve(
        ctx,
        port=args.port,
        scenarios=scenarios,
        slack_signing_secret=args.slack_signing_secret,
    )
    return 0


def cmd_verify(args) -> int:
    if not Path(args.audit).exists():
        print(f"no audit file at {args.audit}")
        return 2
    audit = AuditLog(args.audit, secret=args.secret)
    ok, detail = audit.verify()
    print(detail)
    return 0 if ok else 1


def cmd_export(args) -> int:
    if not Path(args.audit).exists():
        print(f"no audit file at {args.audit}")
        return 2
    sys.stdout.write(AuditLog(args.audit).export_jsonl())
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="refundguard", description=__doc__)
    parser.add_argument("--policy", default=str(DEFAULT_POLICY))
    parser.add_argument("--audit", default=str(DEFAULT_AUDIT))
    parser.add_argument("--scenarios", default=str(DEFAULT_SCENARIOS))
    parser.add_argument("--secret", default=os.environ.get("REFUNDGUARD_SECRET", "demo-secret"))
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="run the canned scenarios and verify the audit chain")
    p_demo.set_defaults(func=cmd_demo)

    p_serve = sub.add_parser("serve", help="start the local demo server")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument(
        "--slack-signing-secret",
        default=os.environ.get("REFUNDGUARD_SLACK_SIGNING_SECRET"),
        help="Slack signing secret (or set REFUNDGUARD_SLACK_SIGNING_SECRET); "
        "/slack/actions is disabled when unset",
    )
    p_serve.set_defaults(func=cmd_serve)

    p_verify = sub.add_parser("verify", help="verify an audit log hash chain")
    p_verify.set_defaults(func=cmd_verify)

    p_export = sub.add_parser("export", help="print an audit log as JSON Lines")
    p_export.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    return args.func(args)
