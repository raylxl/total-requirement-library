#!/usr/bin/env python3
"""Validate requirement metadata, scope and required files."""

from __future__ import annotations

import hashlib
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    raise SystemExit("PyYAML is required: python -m pip install pyyaml")


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_DIR = ROOT / "03_需求"
TENANTS_FILE = ROOT / "02_主数据" / "租户.yaml"
PRODUCTS_FILE = ROOT / "02_主数据" / "产品线.yaml"
STANDARDS_DIR = ROOT / "07_域标准"

REQ_ID_PATTERN = re.compile(r"^REQ-\d{8}-\d{3}$")
CASE_ID_PATTERN = re.compile(r"^TC-[A-Z]{3}-\d{6}$")
CAPTURE_ID_PATTERN = re.compile(r"^CAP-\d{8}-\d{3}$")
SOURCE_VERSION_ID_PATTERN = re.compile(r"^SV-\d{8}-\d{3}$")
DOMAIN_STANDARD_ID_PATTERN = re.compile(r"^STD-[A-Z0-9][A-Z0-9-]*$")
PRODUCT_LINE_ID_PATTERN = re.compile(r"^PL-[A-Z0-9][A-Z0-9-]*$")
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_FILES = [
    "requirement.yaml",
    "README.md",
    "需求理解说明.md",
    "变更记录.md",
    "用例与验证关联.md",
    "过程材料",
    "原文与附件",
    "原文与附件/原始需求",
    "原文与附件/图片",
    "原文与附件/附件",
    "原文与附件/来源清单.md",
]
STATUS_VALUES = {"DRAFT", "IN_REVIEW", "APPROVED", "IMPLEMENTED", "CLOSED", "ARCHIVED"}
SCOPE_TYPES = {
    "TENANT_PRODUCT",
    "TENANT_COMMON",
    "CROSS_TENANT_PLATFORM",
    "PRODUCT_COMMON",
    "PENDING_SCOPE",
}
CAPTURE_RESULTS = {
    "INITIAL",
    "NO_CONTENT_CHANGE",
    "METADATA_ONLY",
    "ATTACHMENT_CHANGED",
    "CONTENT_CHANGED",
}
SOURCE_VERSION_RESULTS = {"INITIAL", "ATTACHMENT_CHANGED", "CONTENT_CHANGED"}
MIGRATION_STATUSES = {"NOT_STARTED", "IN_PROGRESS", "MAPPED", "COMPLETED"}
PRODUCT_STATUS_VALUES = {"ACTIVE", "INACTIVE", "ARCHIVED"}
PRODUCT_TENANT_SCOPES = {"SINGLE_TENANT", "MULTI_TENANT"}
PRODUCT_TENANT_ASSIGNMENTS = {"FIXED_LIST", "REQUIREMENT_LEVEL"}


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path.relative_to(ROOT)} must contain a YAML object")
    return data


def require_list(data: dict[str, Any], field: str, location: str) -> list[Any]:
    value = data.get(field)
    if not isinstance(value, list):
        raise ValueError(f"{location}.{field} must be a list")
    return value


def require_object(data: dict[str, Any], field: str, location: str) -> dict[str, Any]:
    value = data.get(field)
    if not isinstance(value, dict):
        raise ValueError(f"{location}.{field} must be an object")
    return value


def require_text(data: dict[str, Any], field: str, location: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location}.{field} must be a non-empty string")
    return value


def require_iso_time(value: Any, location: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location} must be an ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{location} is not a valid ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{location} must include a timezone offset")
    return parsed


def require_hash(value: Any, location: str) -> None:
    if not isinstance(value, str) or not HASH_PATTERN.match(value):
        raise ValueError(f"{location} must be a lowercase SHA-256 hash")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_hash(data: bytes) -> str:
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    normalized_lines = [line.rstrip() for line in text.split("\n")]
    normalized = "\n".join(normalized_lines).strip()
    while "\n\n\n" in normalized:
        normalized = normalized.replace("\n\n\n", "\n\n")
    return sha256_bytes(normalized.encode("utf-8"))


def directory_manifest_hash(directory: Path | None, location: str) -> str:
    entries: list[dict[str, str]] = []
    if directory is not None:
        if not directory.is_dir():
            raise ValueError(f"{location} does not exist: {directory}")
        for path in sorted(item for item in directory.rglob("*") if item.is_file()):
            entries.append(
                {
                    "path": path.relative_to(directory).as_posix(),
                    "sha256": sha256_file(path),
                }
            )
    payload = yaml.safe_dump(
        entries,
        allow_unicode=True,
        sort_keys=True,
    ).encode("utf-8")
    return sha256_bytes(payload)


def safe_requirement_path(requirement_dir: Path, relative: str, location: str) -> Path:
    candidate = (requirement_dir / relative).resolve()
    root = requirement_dir.resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"{location} escapes the requirement directory: {relative}")
    return candidate


def read_front_matter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{path.relative_to(ROOT)} must start with YAML front matter")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"{path.relative_to(ROOT)} has invalid YAML front matter")
    data = yaml.safe_load(parts[1])
    if not isinstance(data, dict):
        raise ValueError(f"{path.relative_to(ROOT)} front matter must be an object")
    return data


def validate_scope(
    meta: dict[str, Any],
    tenant_codes: set[str],
    product_codes: set[str],
    location: str,
) -> None:
    scope = meta.get("scope")
    if not isinstance(scope, dict):
        raise ValueError(f"{location}.scope must be an object")

    scope_type = scope.get("type")
    if scope_type not in SCOPE_TYPES:
        raise ValueError(f"{location}.scope.type is invalid: {scope_type}")

    tenants = require_list(scope, "tenant_codes", f"{location}.scope")
    products = require_list(scope, "product_line_codes", f"{location}.scope")
    if not tenants:
        raise ValueError(f"{location}.scope.tenant_codes must not be empty")
    if not products:
        raise ValueError(f"{location}.scope.product_line_codes must not be empty")
    if len(set(tenants)) != len(tenants) or len(set(products)) != len(products):
        raise ValueError(f"{location}.scope contains duplicate codes")

    for tenant in tenants:
        if tenant in {"ALL", "PENDING_SCOPE"}:
            continue
        if tenant not in tenant_codes:
            raise ValueError(f"{location}.scope has unknown tenant code: {tenant}")
    for product in products:
        if product in {"ALL", "PENDING_SCOPE"}:
            continue
        if product not in product_codes:
            raise ValueError(f"{location}.scope has unknown product line code: {product}")

    if "PENDING_SCOPE" in tenants and len(tenants) != 1:
        raise ValueError(f"{location}.scope PENDING_SCOPE must stand alone")
    if "PENDING_SCOPE" in products and len(products) != 1:
        raise ValueError(f"{location}.scope product PENDING_SCOPE must stand alone")
    if scope_type == "PENDING_SCOPE" and (
        tenants != ["PENDING_SCOPE"] or products != ["PENDING_SCOPE"]
    ):
        raise ValueError(f"{location}.scope PENDING_SCOPE values do not match scope.type")


def validate_product_master(
    product_data: dict[str, Any],
    tenant_codes: set[str],
) -> set[str]:
    entries = require_list(product_data, "product_lines", "产品线主数据")
    product_codes: set[str] = set()
    for index, entry in enumerate(entries):
        location = f"产品线主数据.product_lines[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{location} must be an object")

        code = require_text(entry, "code", location)
        if not PRODUCT_LINE_ID_PATTERN.match(code):
            raise ValueError(f"{location}.code is invalid: {code}")
        if code in product_codes:
            raise ValueError(f"产品线主数据存在重复编码: {code}")
        product_codes.add(code)

        for field in ("slug", "name", "source"):
            require_text(entry, field, location)
        status = require_text(entry, "status", location)
        if status not in PRODUCT_STATUS_VALUES:
            raise ValueError(f"{location}.status is invalid: {status}")

        tenant_scope = require_text(entry, "tenant_scope", location)
        if tenant_scope not in PRODUCT_TENANT_SCOPES:
            raise ValueError(f"{location}.tenant_scope is invalid: {tenant_scope}")
        tenant_assignment = require_text(entry, "tenant_assignment", location)
        if tenant_assignment not in PRODUCT_TENANT_ASSIGNMENTS:
            raise ValueError(
                f"{location}.tenant_assignment is invalid: {tenant_assignment}"
            )

        product_tenants = require_list(entry, "tenant_codes", location)
        if len(set(product_tenants)) != len(product_tenants):
            raise ValueError(f"{location}.tenant_codes contains duplicate codes")
        for tenant_code in product_tenants:
            if not isinstance(tenant_code, str):
                raise ValueError(f"{location}.tenant_codes must contain strings")
            if tenant_code not in tenant_codes:
                raise ValueError(
                    f"{location} has unknown tenant code: {tenant_code}"
                )

        if tenant_scope == "SINGLE_TENANT" and len(product_tenants) != 1:
            raise ValueError(
                f"{location} SINGLE_TENANT must declare exactly one tenant"
            )
        if tenant_assignment == "FIXED_LIST" and not product_tenants:
            raise ValueError(
                f"{location} FIXED_LIST must declare at least one tenant"
            )
    return product_codes


def validate_metadata_sections(meta: dict[str, Any], location: str) -> None:
    if meta.get("schema_version") != 2:
        raise ValueError(f"{location}.schema_version must be 2")

    created = require_iso_time(meta.get("created_at"), f"{location}.created_at")
    updated = require_iso_time(meta.get("updated_at"), f"{location}.updated_at")
    if updated < created:
        raise ValueError(f"{location}.updated_at must not be earlier than created_at")

    source = require_object(meta, "source", location)
    for field in ("system", "received_at"):
        require_text(source, field, f"{location}.source")
    require_iso_time(source.get("received_at"), f"{location}.source.received_at")
    if source.get("source_url") is not None and not isinstance(source["source_url"], str):
        raise ValueError(f"{location}.source.source_url must be a string or null")
    if source.get("external_id") is not None and not isinstance(source["external_id"], str):
        raise ValueError(f"{location}.source.external_id must be a string or null")
    for legacy in require_list(source, "legacy_paths", f"{location}.source"):
        if not isinstance(legacy, str):
            raise ValueError(f"{location}.source.legacy_paths must contain strings")

    classification = require_object(meta, "classification", location)
    for field in ("domains", "menus"):
        require_list(classification, field, f"{location}.classification")

    governance = require_object(meta, "governance", location)
    if not isinstance(governance.get("decision_status"), str):
        raise ValueError(f"{location}.governance.decision_status must be a string")

    migration = require_object(meta, "migration", location)
    if migration.get("status") not in MIGRATION_STATUSES:
        raise ValueError(f"{location}.migration.status is invalid")
    for field in ("legacy_paths", "mapping_notes"):
        require_list(migration, field, f"{location}.migration")


def validate_source_history(meta: dict[str, Any], requirement_dir: Path, location: str) -> None:
    source_versions = require_list(meta, "source_versions", location)
    version_ids: set[str] = set()
    for index, version in enumerate(source_versions):
        item_location = f"{location}.source_versions[{index}]"
        if not isinstance(version, dict):
            raise ValueError(f"{item_location} must be an object")
        version_id = require_text(version, "id", item_location)
        if not SOURCE_VERSION_ID_PATTERN.match(version_id):
            raise ValueError(f"{item_location}.id is invalid: {version_id}")
        if version_id in version_ids:
            raise ValueError(f"{location} has duplicate source version id: {version_id}")
        version_ids.add(version_id)

        require_iso_time(version.get("captured_at"), f"{item_location}.captured_at")
        for field in ("external_version_id", "source_url"):
            if version.get(field) is not None and not isinstance(version[field], str):
                raise ValueError(f"{item_location}.{field} must be a string or null")
        require_hash(version.get("content_sha256"), f"{item_location}.content_sha256")
        require_hash(version.get("normalized_sha256"), f"{item_location}.normalized_sha256")
        require_hash(
            version.get("image_manifest_sha256"),
            f"{item_location}.image_manifest_sha256",
        )
        require_hash(
            version.get("attachment_manifest_sha256"),
            f"{item_location}.attachment_manifest_sha256",
        )
        if version.get("compare_result") not in SOURCE_VERSION_RESULTS:
            raise ValueError(f"{item_location}.compare_result is invalid")

        original_path = require_text(version, "original_path", item_location)
        original = safe_requirement_path(
            requirement_dir, original_path, f"{item_location}.original_path"
        )
        if not original.is_file():
            raise ValueError(f"{item_location}.original_path does not exist: {original_path}")
        if sha256_file(original) != version["content_sha256"]:
            raise ValueError(f"{item_location}.original_path content hash mismatch")
        original_root = (requirement_dir / "原文与附件" / "原始需求").resolve()
        if original_root not in original.parents:
            raise ValueError(
                f"{item_location}.original_path must be under 原文与附件/原始需求"
            )

        image_dir = version.get("image_dir")
        if image_dir is not None:
            if not isinstance(image_dir, str):
                raise ValueError(f"{item_location}.image_dir must be a string or null")
            image_path = safe_requirement_path(
                requirement_dir, image_dir, f"{item_location}.image_dir"
            )
            if not image_path.is_dir():
                raise ValueError(f"{item_location}.image_dir does not exist: {image_dir}")
            image_root = (requirement_dir / "原文与附件" / "图片").resolve()
            if image_root not in image_path.parents:
                raise ValueError(
                    f"{item_location}.image_dir must be under 原文与附件/图片"
                )
            if directory_manifest_hash(image_path, f"{item_location}.image_dir") != version[
                "image_manifest_sha256"
            ]:
                raise ValueError(f"{item_location}.image_manifest_sha256 mismatch")
        elif directory_manifest_hash(None, f"{item_location}.image_dir") != version[
            "image_manifest_sha256"
        ]:
            raise ValueError(f"{item_location}.image_manifest_sha256 mismatch")

        attachment_dir = version.get("attachment_dir")
        if attachment_dir is not None:
            if not isinstance(attachment_dir, str):
                raise ValueError(f"{item_location}.attachment_dir must be a string or null")
            attachment_path = safe_requirement_path(
                requirement_dir,
                attachment_dir,
                f"{item_location}.attachment_dir",
            )
            if not attachment_path.is_dir():
                raise ValueError(
                    f"{item_location}.attachment_dir does not exist: {attachment_dir}"
                )
            attachment_root = (requirement_dir / "原文与附件" / "附件").resolve()
            if attachment_root not in attachment_path.parents:
                raise ValueError(
                    f"{item_location}.attachment_dir must be under 原文与附件/附件"
                )
            if directory_manifest_hash(
                attachment_path, f"{item_location}.attachment_dir"
            ) != version["attachment_manifest_sha256"]:
                raise ValueError(f"{item_location}.attachment_manifest_sha256 mismatch")
        elif directory_manifest_hash(None, f"{item_location}.attachment_dir") != version[
            "attachment_manifest_sha256"
        ]:
            raise ValueError(f"{item_location}.attachment_manifest_sha256 mismatch")

    current = meta.get("current_source_version")
    if current is not None:
        if not isinstance(current, str) or current not in version_ids:
            raise ValueError(
                f"{location}.current_source_version must reference a source version"
            )

    capture_events = require_list(meta, "capture_events", location)
    capture_ids: set[str] = set()
    for index, event in enumerate(capture_events):
        item_location = f"{location}.capture_events[{index}]"
        if not isinstance(event, dict):
            raise ValueError(f"{item_location} must be an object")
        event_id = require_text(event, "id", item_location)
        if not CAPTURE_ID_PATTERN.match(event_id):
            raise ValueError(f"{item_location}.id is invalid: {event_id}")
        if event_id in capture_ids:
            raise ValueError(f"{location} has duplicate capture event id: {event_id}")
        capture_ids.add(event_id)

        require_iso_time(event.get("captured_at"), f"{item_location}.captured_at")
        for field in ("source_url", "external_version_id", "compared_to_version"):
            if event.get(field) is not None and not isinstance(event[field], str):
                raise ValueError(f"{item_location}.{field} must be a string or null")
        candidate_path = require_text(event, "candidate_path", item_location)
        candidate = safe_requirement_path(
            requirement_dir, candidate_path, f"{item_location}.candidate_path"
        )
        if not candidate.is_file():
            raise ValueError(
                f"{item_location}.candidate_path does not exist: {candidate_path}"
            )
        capture_root = (requirement_dir / "过程材料" / "采集核查").resolve()
        if capture_root not in candidate.parents:
            raise ValueError(
                f"{item_location}.candidate_path must be under 过程材料/采集核查"
            )
        candidate_data = candidate.read_bytes()
        if sha256_bytes(candidate_data) != event["content_sha256"]:
            raise ValueError(f"{item_location}.content_sha256 mismatch")
        if normalized_text_hash(candidate_data) != event["normalized_sha256"]:
            raise ValueError(f"{item_location}.normalized_sha256 mismatch")
        require_hash(event.get("content_sha256"), f"{item_location}.content_sha256")
        require_hash(event.get("normalized_sha256"), f"{item_location}.normalized_sha256")
        require_hash(
            event.get("image_manifest_sha256"),
            f"{item_location}.image_manifest_sha256",
        )
        require_hash(
            event.get("attachment_manifest_sha256"),
            f"{item_location}.attachment_manifest_sha256",
        )
        if event.get("result") not in CAPTURE_RESULTS:
            raise ValueError(f"{item_location}.result is invalid")
        promoted = event.get("promoted_version")
        if promoted is not None and (
            not isinstance(promoted, str) or promoted not in version_ids
        ):
            raise ValueError(
                f"{item_location}.promoted_version must reference a source version"
            )


def validate_domain_standard_references(
    meta: dict[str, Any],
    location: str,
    standard_ids: set[str],
) -> None:
    relations = require_object(meta, "relations", location)
    standards = require_list(relations, "domain_standard_ids", f"{location}.relations")
    for standard_id in standards:
        if not isinstance(standard_id, str) or not DOMAIN_STANDARD_ID_PATTERN.match(
            standard_id
        ):
            raise ValueError(f"{location}.relations has invalid domain standard id")
        if standard_id not in standard_ids:
            raise ValueError(
                f"{location}.relations references unknown domain standard: {standard_id}"
            )


def validate_requirement(
    path: Path,
    tenant_codes: set[str],
    product_codes: set[str],
    seen_ids: set[str],
    standard_ids: set[str],
) -> str:
    meta = load_yaml(path / "requirement.yaml")
    location = str(path.relative_to(ROOT))
    requirement_id = meta.get("id")
    if not isinstance(requirement_id, str) or not REQ_ID_PATTERN.match(requirement_id):
        raise ValueError(f"{location}.id is invalid")
    if path.name != requirement_id:
        raise ValueError(f"{location} directory name must equal requirement id")
    if requirement_id in seen_ids:
        raise ValueError(f"duplicate requirement id: {requirement_id}")
    seen_ids.add(requirement_id)

    if meta.get("status") not in STATUS_VALUES:
        raise ValueError(f"{location}.status is invalid")
    if not isinstance(meta.get("title"), str) or not meta["title"].strip():
        raise ValueError(f"{location}.title must not be empty")
    require_list(meta, "owners", location)
    validate_metadata_sections(meta, location)

    for relative in REQUIRED_FILES:
        if not (path / relative).exists():
            raise ValueError(f"{location} missing required path: {relative}")

    validate_scope(meta, tenant_codes, product_codes, location)
    validate_source_history(meta, path, location)

    relations = meta.get("relations")
    if not isinstance(relations, dict):
        raise ValueError(f"{location}.relations must be an object")
    case_ids = require_list(relations, "case_ids", f"{location}.relations")
    for case_id in case_ids:
        if not isinstance(case_id, str) or not CASE_ID_PATTERN.match(case_id):
            raise ValueError(f"{location}.relations has invalid case_id: {case_id}")
    validate_domain_standard_references(meta, location, standard_ids)
    return requirement_id


def load_domain_standards() -> tuple[set[str], dict[str, set[str]]]:
    standard_ids: set[str] = set()
    requirement_refs: dict[str, set[str]] = {}
    if not STANDARDS_DIR.exists():
        return standard_ids, requirement_refs

    for path in sorted(STANDARDS_DIR.glob("*.md")):
        if path.name == "README.md":
            continue
        data = read_front_matter(path)
        location = str(path.relative_to(ROOT))
        standard_id = require_text(data, "id", location)
        if not DOMAIN_STANDARD_ID_PATTERN.match(standard_id):
            raise ValueError(f"{location}.id is invalid: {standard_id}")
        if standard_id in standard_ids:
            raise ValueError(f"duplicate domain standard id: {standard_id}")
        standard_ids.add(standard_id)
        require_text(data, "title", location)
        if data.get("status") not in STATUS_VALUES:
            raise ValueError(f"{location}.status is invalid")
        if not isinstance(data.get("standard_version"), int) or data["standard_version"] < 1:
            raise ValueError(f"{location}.standard_version must be a positive integer")
        require_iso_time(data.get("updated_at"), f"{location}.updated_at")
        require_list(data, "owners", location)
        refs = require_list(data, "requirement_ids", location)
        for requirement_id in refs:
            if not isinstance(requirement_id, str) or not REQ_ID_PATTERN.match(
                requirement_id
            ):
                raise ValueError(
                    f"{location}.requirement_ids has invalid requirement id"
                )
        requirement_refs[standard_id] = set(refs)
    return standard_ids, requirement_refs


def main() -> int:
    tenant_data = load_yaml(TENANTS_FILE)
    tenant_entries = tenant_data.get("tenants", [])
    tenant_codes = {
        entry["code"]
        for entry in tenant_entries
        if isinstance(entry, dict) and isinstance(entry.get("code"), str)
    }
    if len(tenant_codes) != len(tenant_entries):
        raise SystemExit("租户主数据存在缺失或重复编码")

    product_data = load_yaml(PRODUCTS_FILE)
    product_codes = validate_product_master(product_data, tenant_codes)

    standard_ids, standard_requirement_refs = load_domain_standards()
    seen_ids: set[str] = set()
    requirement_count = 0
    for path in sorted(REQUIREMENTS_DIR.iterdir()):
        if not path.is_dir() or not REQ_ID_PATTERN.match(path.name):
            continue
        validate_requirement(
            path,
            tenant_codes,
            product_codes,
            seen_ids,
            standard_ids,
        )
        requirement_count += 1

    for standard_id, refs in standard_requirement_refs.items():
        unknown = sorted(refs - seen_ids)
        if unknown:
            raise ValueError(
                f"domain standard {standard_id} references unknown requirements: "
                + ", ".join(unknown)
            )

    print(
        f"OK tenants={len(tenant_codes)} products={len(product_codes)} "
        f"requirements={requirement_count} standards={len(standard_ids)}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        raise SystemExit(1)

