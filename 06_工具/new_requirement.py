#!/usr/bin/env python3
"""Create a requirement directory from the canonical template."""

from __future__ import annotations

import argparse
import re
import shutil
from datetime import datetime
from pathlib import Path

try:
    import yaml
except ImportError:
    raise SystemExit("PyYAML is required: python -m pip install pyyaml")


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_DIR = ROOT / "03_需求"
TEMPLATE_DIR = ROOT / "04_模板" / "需求目录"
REQ_PATTERN = re.compile(r"^REQ-(\d{8})-(\d{3})$")


def next_requirement_id(now: datetime) -> str:
    date_part = now.strftime("%Y%m%d")
    used = []
    for path in REQUIREMENTS_DIR.iterdir():
        if not path.is_dir():
            continue
        match = REQ_PATTERN.match(path.name)
        if match and match.group(1) == date_part:
            used.append(int(match.group(2)))
    next_number = max(used, default=0) + 1
    if next_number > 999:
        raise SystemExit(f"Date {date_part} already uses all 999 requirement numbers.")
    return f"REQ-{date_part}-{next_number:03d}"


def replace_tokens(path: Path, values: dict[str, str]) -> None:
    text = path.read_text(encoding="utf-8")
    for token, value in values.items():
        text = text.replace("{{" + token + "}}", value)
    path.write_text(text, encoding="utf-8")


def update_metadata(path: Path, args: argparse.Namespace) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"Template is not a YAML object: {path}")

    data["owners"] = [owner.strip() for owner in args.owner if owner.strip()]
    data["source"]["source_url"] = args.source_url
    data["source"]["external_id"] = args.external_id
    data["source"]["legacy_paths"] = [
        legacy.strip() for legacy in args.legacy_path if legacy.strip()
    ]
    data["scope"]["type"] = args.scope_type
    data["scope"]["tenant_codes"] = args.tenant_code
    data["scope"]["product_line_codes"] = args.product_line_code
    data["migration"]["legacy_paths"] = list(data["source"]["legacy_paths"])

    if "PENDING_SCOPE" in args.tenant_code and len(args.tenant_code) != 1:
        raise SystemExit("PENDING_SCOPE cannot be combined with concrete tenant codes.")
    if "PENDING_SCOPE" in args.product_line_code and len(args.product_line_code) != 1:
        raise SystemExit(
            "PENDING_SCOPE cannot be combined with concrete product line codes."
        )

    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", required=True, help="Requirement title")
    parser.add_argument("--source-system", required=True, help="Source system")
    parser.add_argument("--source-url", help="Canonical source URL")
    parser.add_argument("--external-id", help="External source identifier")
    parser.add_argument("--owner", action="append", default=[], help="Requirement owner")
    parser.add_argument(
        "--legacy-path",
        action="append",
        default=[],
        help="Original path before migration",
    )
    parser.add_argument(
        "--scope-type",
        default="PENDING_SCOPE",
        choices=[
            "TENANT_PRODUCT",
            "TENANT_COMMON",
            "CROSS_TENANT_PLATFORM",
            "PRODUCT_COMMON",
            "PENDING_SCOPE",
        ],
    )
    parser.add_argument(
        "--tenant-code",
        action="append",
        default=None,
        help="Tenant code; repeat for multiple tenants",
    )
    parser.add_argument(
        "--product-line-code",
        action="append",
        default=None,
        help="Product line code; repeat for multiple product lines",
    )
    parser.add_argument("--created-at", help="ISO 8601 creation time")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    title = args.title.strip()
    source_system = args.source_system.strip()
    if not title or not source_system:
        raise SystemExit("--title and --source-system must not be empty.")

    now = (
        datetime.fromisoformat(args.created_at)
        if args.created_at
        else datetime.now().astimezone()
    )
    if now.tzinfo is None:
        now = now.astimezone()
    args.tenant_code = args.tenant_code or ["PENDING_SCOPE"]
    args.product_line_code = args.product_line_code or ["PENDING_SCOPE"]
    if args.scope_type == "PENDING_SCOPE" and (
        args.tenant_code != ["PENDING_SCOPE"]
        or args.product_line_code != ["PENDING_SCOPE"]
    ):
        raise SystemExit(
            "--scope-type PENDING_SCOPE requires both range values to be PENDING_SCOPE."
        )

    requirement_id = next_requirement_id(now)
    target = REQUIREMENTS_DIR / requirement_id
    if target.exists():
        raise SystemExit(f"Target already exists: {target}")

    shutil.copytree(TEMPLATE_DIR, target)
    values = {
        "REQ_ID": requirement_id,
        "TITLE": title,
        "STATUS": "DRAFT",
        "SOURCE_SYSTEM": source_system,
        "CREATED_AT": now.isoformat(timespec="seconds"),
        "CREATED_DATE": now.date().isoformat(),
        "TENANT_SCOPE": "、".join(args.tenant_code),
        "PRODUCT_LINE_SCOPE": "、".join(args.product_line_code),
    }
    for path in target.rglob("*"):
        if path.is_file():
            replace_tokens(path, values)
    update_metadata(target / "requirement.yaml", args)

    print(target.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

