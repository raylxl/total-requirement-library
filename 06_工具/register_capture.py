#!/usr/bin/env python3
"""Register a requirement capture and optionally promote it as current source."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    raise SystemExit("PyYAML is required: python -m pip install pyyaml")


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_DIR = ROOT / "03_需求"
REQ_PATTERN = re.compile(r"^REQ-\d{8}-\d{3}$")
CAPTURE_PATTERN = re.compile(r"^CAP-(\d{8})-(\d{3})$")
SOURCE_VERSION_PATTERN = re.compile(r"^SV-(\d{8})-(\d{3})$")


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise SystemExit(f"YAML root must be an object: {path}")
    return data


def write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalized_text_hash(data: bytes) -> str:
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    normalized_lines = [line.rstrip() for line in text.split("\n")]
    normalized = "\n".join(normalized_lines).strip()
    while "\n\n\n" in normalized:
        normalized = normalized.replace("\n\n\n", "\n\n")
    return sha256_bytes(normalized.encode("utf-8"))


def directory_manifest(
    directory: Path | None,
    label: str,
) -> tuple[str, list[dict[str, str]]]:
    entries: list[dict[str, str]] = []
    if directory is not None:
        if not directory.is_dir():
            raise SystemExit(f"{label} directory does not exist: {directory}")
        for path in sorted(item for item in directory.rglob("*") if item.is_file()):
            entries.append(
                {
                    "path": path.relative_to(directory).as_posix(),
                    "sha256": sha256_bytes(path.read_bytes()),
                }
            )
    payload = yaml.safe_dump(entries, allow_unicode=True, sort_keys=True).encode("utf-8")
    return sha256_bytes(payload), entries


def next_id(records: list[dict[str, Any]], now: datetime, pattern: re.Pattern[str], prefix: str) -> str:
    date_part = now.strftime("%Y%m%d")
    used: list[int] = []
    for record in records:
        value = record.get("id")
        if not isinstance(value, str):
            continue
        match = pattern.match(value)
        if match and match.group(1) == date_part:
            used.append(int(match.group(2)))
    number = max(used, default=0) + 1
    if number > 999:
        raise SystemExit(f"{prefix} has used all 999 numbers for {date_part}")
    return f"{prefix}-{date_part}-{number:03d}"


def safe_name(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip().strip(".")
    return cleaned or "capture"


def discover_images(candidate: Path, images_dir: Path | None, no_images: bool) -> Path | None:
    if images_dir is not None and no_images:
        raise SystemExit("--images-dir and --no-images cannot be used together")
    if images_dir is not None:
        return images_dir.resolve()
    if no_images:
        return None
    conventional = candidate.parent / f"{candidate.stem}_images"
    return conventional.resolve() if conventional.is_dir() else None


def discover_attachments(
    candidate: Path,
    attachments_dir: Path | None,
    no_attachments: bool,
) -> Path | None:
    if attachments_dir is not None and no_attachments:
        raise SystemExit("--attachments-dir and --no-attachments cannot be used together")
    if attachments_dir is not None:
        return attachments_dir.resolve()
    if no_attachments:
        return None
    conventional = candidate.parent / f"{candidate.stem}_attachments"
    return conventional.resolve() if conventional.is_dir() else None


def current_version(meta: dict[str, Any]) -> dict[str, Any] | None:
    current_id = meta.get("current_source_version")
    if current_id is None:
        return None
    for version in meta.get("source_versions", []):
        if isinstance(version, dict) and version.get("id") == current_id:
            return version
    raise SystemExit(f"current_source_version does not exist: {current_id}")


def classify_capture(
    meta: dict[str, Any],
    content_hash: str,
    normalized_hash: str,
    image_hash: str,
    attachment_hash: str,
) -> tuple[str, str | None]:
    version = current_version(meta)
    if version is None:
        return "INITIAL", None

    version_id = str(version["id"])
    old_content = version.get("content_sha256")
    old_normalized = version.get("normalized_sha256")
    old_images = version.get("image_manifest_sha256")
    old_attachments = version.get("attachment_manifest_sha256")
    if old_attachments is None:
        old_attachments = directory_manifest(None, "attachment")[0]
    if normalized_hash != old_normalized:
        return "CONTENT_CHANGED", version_id
    if image_hash != old_images:
        return "ATTACHMENT_CHANGED", version_id
    if attachment_hash != old_attachments:
        return "ATTACHMENT_CHANGED", version_id
    if content_hash != old_content:
        return "METADATA_ONLY", version_id
    return "NO_CONTENT_CHANGE", version_id


def append_change_log(
    path: Path,
    captured_at: datetime,
    source_version_id: str,
    result: str,
    note: str,
) -> None:
    row = (
        f"| {captured_at.date().isoformat()} | register_capture.py | 原文更新 | "
        f"现行原文推进到 `{source_version_id}` | "
        f"采集结果 `{result}`；{note or '无备注'} | 需求理解、域标准、关联用例与验证结果 |"
    )
    text = path.read_text(encoding="utf-8").rstrip()
    path.write_text(text + "\n" + row + "\n", encoding="utf-8")


def append_source_row(
    path: Path,
    source_system: str,
    source_url: str | None,
    external_version_id: str | None,
    captured_at: datetime,
    source_version_id: str,
    image_dir: str | None,
    attachment_dir: str | None,
    note: str,
) -> None:
    row = (
        f"| {source_system} | {source_url or '未登记'} | "
        f"{external_version_id or '未登记'} | {captured_at.isoformat(timespec='seconds')} | "
        f"`{source_version_id}` | {image_dir or '无'} | {attachment_dir or '无'} "
        f"| {note or '无'} |"
    )
    text = path.read_text(encoding="utf-8").rstrip()
    path.write_text(text + "\n" + row + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirement", required=True, help="Stable REQ-ID")
    parser.add_argument("--file", required=True, help="Candidate requirement Markdown")
    parser.add_argument("--source-url", help="Source URL for this capture")
    parser.add_argument("--external-version-id", help="Source system version identifier")
    parser.add_argument("--captured-at", help="ISO 8601 capture time")
    parser.add_argument("--images-dir", help="Images directory for this capture")
    parser.add_argument(
        "--no-images",
        action="store_true",
        help="Explicitly record that this capture has no images",
    )
    parser.add_argument(
        "--attachments-dir",
        help="Attachments directory for this capture",
    )
    parser.add_argument(
        "--no-attachments",
        action="store_true",
        help="Explicitly record that this capture has no attachments",
    )
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Promote an initial or substantively changed capture to current source",
    )
    parser.add_argument("--note", default="", help="Capture note")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    requirement_id = args.requirement.strip()
    if not REQ_PATTERN.match(requirement_id):
        raise SystemExit(f"Invalid requirement id: {requirement_id}")

    requirement_dir = REQUIREMENTS_DIR / requirement_id
    metadata_path = requirement_dir / "requirement.yaml"
    if not metadata_path.is_file():
        raise SystemExit(f"Requirement metadata does not exist: {metadata_path}")

    candidate = Path(args.file).expanduser().resolve()
    if not candidate.is_file():
        raise SystemExit(f"Candidate file does not exist: {candidate}")
    if candidate.suffix.lower() != ".md":
        raise SystemExit("Candidate requirement must be a Markdown file.")

    captured_at = (
        datetime.fromisoformat(args.captured_at)
        if args.captured_at
        else datetime.now().astimezone()
    )
    if captured_at.tzinfo is None:
        captured_at = captured_at.astimezone()

    images_dir = discover_images(
        candidate,
        Path(args.images_dir) if args.images_dir else None,
        args.no_images,
    )
    attachments_dir = discover_attachments(
        candidate,
        Path(args.attachments_dir) if args.attachments_dir else None,
        args.no_attachments,
    )
    data = candidate.read_bytes()
    content_hash = sha256_bytes(data)
    normalized_hash = normalized_text_hash(data)
    image_hash, image_entries = directory_manifest(images_dir, "image")
    attachment_hash, attachment_entries = directory_manifest(
        attachments_dir,
        "attachment",
    )

    meta = load_yaml(metadata_path)
    capture_events = meta.setdefault("capture_events", [])
    source_versions = meta.setdefault("source_versions", [])
    if not isinstance(capture_events, list) or not isinstance(source_versions, list):
        raise SystemExit("capture_events and source_versions must be lists")

    result, compared_to = classify_capture(
        meta,
        content_hash,
        normalized_hash,
        image_hash,
        attachment_hash,
    )
    if args.promote and result in {"NO_CONTENT_CHANGE", "METADATA_ONLY"}:
        raise SystemExit(f"Cannot promote capture with result {result}.")

    capture_id = next_id(capture_events, captured_at, CAPTURE_PATTERN, "CAP")
    capture_dir = requirement_dir / "过程材料" / "采集核查"
    capture_dir.mkdir(parents=True, exist_ok=True)
    capture_archive = capture_dir / f"{capture_id}_{safe_name(candidate.name)}"
    shutil.copy2(candidate, capture_archive)
    candidate_relative = capture_archive.relative_to(requirement_dir).as_posix()

    source_version_id: str | None = None
    canonical_path: str | None = None
    canonical_image_dir: str | None = None
    canonical_attachment_dir: str | None = None
    if args.promote:
        source_version_id = next_id(
            source_versions,
            captured_at,
            SOURCE_VERSION_PATTERN,
            "SV",
        )
        source_system = str(meta.get("source", {}).get("system") or "source")
        source_part = safe_name(source_system.replace(" ", "_"))
        external_part = safe_name(args.external_version_id or source_version_id)
        canonical = (
            requirement_dir
            / "原文与附件"
            / "原始需求"
            / f"{captured_at.date().isoformat()}_{source_part}_{external_part}.md"
        )
        canonical.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(candidate, canonical)
        canonical_path = canonical.relative_to(requirement_dir).as_posix()

        if images_dir is not None:
            destination = (
                requirement_dir / "原文与附件" / "图片" / source_version_id
            )
            if destination.exists():
                raise SystemExit(f"Destination image directory exists: {destination}")
            shutil.copytree(images_dir, destination)
            canonical_image_dir = destination.relative_to(requirement_dir).as_posix()

        if attachments_dir is not None:
            destination = (
                requirement_dir / "原文与附件" / "附件" / source_version_id
            )
            if destination.exists():
                raise SystemExit(f"Destination attachment directory exists: {destination}")
            shutil.copytree(attachments_dir, destination)
            canonical_attachment_dir = destination.relative_to(requirement_dir).as_posix()

    source_url = args.source_url or meta.get("source", {}).get("source_url")
    external_version_id = args.external_version_id or meta.get("source", {}).get(
        "external_id"
    )
    capture_events.append(
        {
            "id": capture_id,
            "captured_at": captured_at.isoformat(timespec="seconds"),
            "source_url": source_url,
            "external_version_id": external_version_id,
            "candidate_path": candidate_relative,
            "content_sha256": content_hash,
            "normalized_sha256": normalized_hash,
            "image_manifest_sha256": image_hash,
            "attachment_manifest_sha256": attachment_hash,
            "result": result,
            "compared_to_version": compared_to,
            "promoted_version": source_version_id,
            "note": args.note,
        }
    )

    if args.promote:
        source_versions.append(
            {
                "id": source_version_id,
                "external_version_id": external_version_id,
                "captured_at": captured_at.isoformat(timespec="seconds"),
                "source_url": source_url,
                "original_path": canonical_path,
                "image_dir": canonical_image_dir,
                "attachment_dir": canonical_attachment_dir,
                "content_sha256": content_hash,
                "normalized_sha256": normalized_hash,
                "image_manifest_sha256": image_hash,
                "attachment_manifest_sha256": attachment_hash,
                "compare_result": result,
                "note": args.note,
            }
        )
        meta["current_source_version"] = source_version_id
        meta["updated_at"] = captured_at.isoformat(timespec="seconds")
        meta.setdefault("source", {})["source_url"] = source_url
        meta.setdefault("source", {})["external_id"] = external_version_id
    else:
        meta["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")

    write_yaml(metadata_path, meta)

    if args.promote:
        append_change_log(
            requirement_dir / "变更记录.md",
            captured_at,
            source_version_id,
            result,
            args.note,
        )
        append_source_row(
            requirement_dir / "原文与附件" / "来源清单.md",
            str(meta.get("source", {}).get("system") or "未知来源"),
            source_url,
            external_version_id,
            captured_at,
            source_version_id,
            canonical_image_dir,
            canonical_attachment_dir,
            args.note,
        )

    print(
        f"OK requirement={requirement_id} event={capture_id} result={result} "
        f"promoted={source_version_id or 'NO'} images={len(image_entries)} "
        f"attachments={len(attachment_entries)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

