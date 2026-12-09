#!/usr/bin/env python3
"""Inventory legacy requirement files without moving or modifying them."""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT.parent / "需求用例库" / "需求文档"
DEFAULT_OUTPUT_DIR = ROOT / "05_索引" / "派生视图"

VERSION_PATTERN = re.compile(r"(?:^|[_\s-])v(\d+)$", re.IGNORECASE)
PROCESS_SUFFIXES = (
    "_待产品确认清单",
    "_代码核实答复",
    "_需求接收卡",
    "_提问清单",
    "_答疑会话记录",
    "_回刷造数清单",
    "_需求理解说明",
    "_理解分析",
    "_需求差异分析报告",
    "_差异分析报告",
    "_分析报告",
    "_分析",
    "_逆向稿",
    "_verify",
)
DERIVED_MARKERS = ("合并需求", "模块需求汇总", "需求汇总", "整体理解")


@dataclass(frozen=True)
class Record:
    relative_path: str
    size: int
    sha256: str
    extension: str
    material_type: str
    suggested_req_id: str
    suggested_target: str
    version_hint: str
    duplicate_group: str
    pair_status: str
    pair_original: str
    mapping_status: str = "PENDING"
    notes: str = ""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def table_cell(value: object) -> str:
    text = str(value if value is not None else "")
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()


def normalize_family(value: str) -> str:
    value = value.replace("（", "(").replace("）", ")")
    value = value.replace("？", "?").replace("　", " ")
    value = re.sub(r"\s+", " ", value).strip(" _.-")
    previous = None
    while value != previous:
        previous = value
        value = VERSION_PATTERN.sub("", value)
        for suffix in PROCESS_SUFFIXES:
            if value.endswith(suffix):
                value = value[: -len(suffix)]
        value = value.rstrip(" _.-")
    return value or "UNNAMED"


def family_key(relative: PurePosixPath) -> str:
    if len(relative.parts) >= 3 and relative.parts[0] == "images":
        return normalize_family(relative.parts[1])
    if len(relative.parts) >= 2 and re.search(
        r"_v\d+$", relative.parts[-2], re.IGNORECASE
    ):
        return normalize_family(relative.parts[-2])
    for part in reversed(relative.parts[:-1]):
        if part.endswith("_images"):
            return normalize_family(part[: -len("_images")])
        if part.endswith("_attachments"):
            return normalize_family(part[: -len("_attachments")])
    return normalize_family(relative.stem)


def version_hint(relative: PurePosixPath) -> str:
    for part in reversed(relative.parts):
        match = re.search(r"(?:^|[_\s-])v(\d+)(?:_|\b)", part, re.IGNORECASE)
        if match:
            return f"v{int(match.group(1))}"
    return "未标记"


def is_under(relative: PurePosixPath, directory_name: str) -> bool:
    return directory_name in relative.parts[:-1]


def get_image_root(relative: PurePosixPath) -> PurePosixPath | None:
    if len(relative.parts) >= 3 and relative.parts[0] == "images":
        return PurePosixPath(*relative.parts[:2])
    if relative.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
        if len(relative.parts) >= 2 and re.search(
            r"_v\d+$", relative.parts[-2], re.IGNORECASE
        ):
            return PurePosixPath(*relative.parts[:-1])
    for index, part in enumerate(relative.parts[:-1]):
        if part.endswith("_images"):
            return PurePosixPath(*relative.parts[: index + 1])
    return None


def get_attachment_root(relative: PurePosixPath) -> PurePosixPath | None:
    for index, part in enumerate(relative.parts[:-1]):
        if part.endswith("_attachments"):
            return PurePosixPath(*relative.parts[: index + 1])
    return None


def classify_material(relative: PurePosixPath) -> str:
    name = relative.name
    lower_name = name.lower()
    extension = relative.suffix.lower()

    if is_under(relative, "历史版本"):
        return "历史快照"
    if name in {"_index.json", ".extractor_state.json"}:
        return "可重建缓存"
    if any(
        re.search(r"_采集_v\d+$", part, re.IGNORECASE)
        for part in relative.parts[:-1]
    ):
        return "采集诊断"
    if "_diag" in lower_name or name.endswith("_parse_diag.py"):
        return "采集诊断"
    if "知识库学习" in name:
        return "知识材料"
    if any(marker in name for marker in DERIVED_MARKERS):
        return "派生视图"
    if len(relative.parts) >= 3 and relative.parts[0] == "images":
        return "图片附件"
    if get_image_root(relative) is not None:
        return "图片附件"
    if get_attachment_root(relative) is not None:
        return "业务附件"
    if "需求理解说明" in name:
        return "需求理解说明"
    if "需求接收卡" in name:
        return "过程材料/需求接收卡"
    if "待产品确认清单" in name:
        return "过程材料/待产品确认清单"
    if "代码核实答复" in name:
        return "过程材料/代码核实答复"
    if "提问清单" in name or "答疑" in name:
        return "过程材料/答疑记录"
    if "回刷造数清单" in name:
        return "过程材料/验证准备"
    if any(marker in name for marker in ("逆向稿", "分析", "_verify")):
        return "过程材料/推导与校验"
    if "用例编写标准" in name:
        return "域标准"
    if extension in {".xlsx", ".xls", ".xmind", ".pdf", ".doc", ".docx", ".zip"}:
        return "业务附件"
    if extension == ".md":
        return "蓝湖原文候选"
    return "未分类"


def suggested_target(relative: PurePosixPath, material_type: str) -> tuple[str, str]:
    family = family_key(relative)
    filename = relative.name
    image_root = get_image_root(relative)
    attachment_root = get_attachment_root(relative)
    if material_type == "蓝湖原文候选":
        return (
            "UNASSIGNED",
            f"03_需求/<REQ-ID>/原文与附件/原始需求/{filename}",
        )
    if material_type == "图片附件" and image_root is not None:
        image_relative = PurePosixPath(*relative.parts[len(image_root.parts) :])
        return (
            "UNASSIGNED",
            f"03_需求/<REQ-ID>/原文与附件/图片/<SV-ID>/{image_relative.as_posix()}",
        )
    if material_type == "业务附件" and attachment_root is not None:
        attachment_relative = PurePosixPath(
            *relative.parts[len(attachment_root.parts) :]
        )
        return (
            "UNASSIGNED",
            f"03_需求/<REQ-ID>/原文与附件/附件/<SV-ID>/{attachment_relative.as_posix()}",
        )
    targets = {
        "需求理解说明": f"03_需求/<REQ-ID>/需求理解说明.md（合并活正本）",
        "过程材料/需求接收卡": "03_需求/<REQ-ID>/过程材料/需求接收卡.md",
        "过程材料/待产品确认清单": (
            "03_需求/<REQ-ID>/过程材料/待产品确认清单.md"
        ),
        "过程材料/代码核实答复": "03_需求/<REQ-ID>/过程材料/代码核实答复.md",
        "过程材料/答疑记录": "03_需求/<REQ-ID>/过程材料/答疑记录/",
        "过程材料/验证准备": "03_需求/<REQ-ID>/过程材料/验证准备/",
        "过程材料/推导与校验": "03_需求/<REQ-ID>/过程材料/推导与校验/",
        "域标准": f"07_域标准/{filename}",
        "派生视图": f"05_索引/派生视图/{filename}",
        "业务附件": "03_需求/<REQ-ID>/原文与附件/附件/<SV-ID>/",
        "历史快照": "历史版本归档区（不进入需求正本）",
        "知识材料": "知识库（不进入需求正本）",
        "可重建缓存": "不迁移，按需重建",
        "采集诊断": "过程材料/采集核查/（待确认）",
        "未分类": "待人工判定",
    }
    return "UNASSIGNED", targets.get(material_type, "待人工判定")


def pair_info(
    relative: PurePosixPath,
    by_relative: dict[str, Path],
    material_type: str,
) -> tuple[str, str]:
    if material_type not in {"图片附件", "业务附件"}:
        return "不适用", ""
    image_root = get_image_root(relative)
    attachment_root = get_attachment_root(relative)
    material_root = image_root or attachment_root
    if material_root is None:
        return "不适用", ""

    expected_dir = material_root.name
    candidates: list[PurePosixPath] = []

    if len(material_root.parts) == 2 and material_root.parts[0] == "images":
        candidates.append(PurePosixPath(f"{expected_dir}.md"))
    elif expected_dir.endswith("_images"):
        base = expected_dir[: -len("_images")]
        candidates.append(material_root.parent / f"{base}.md")
    elif expected_dir.endswith("_attachments"):
        base = expected_dir[: -len("_attachments")]
        candidates.append(material_root.parent / f"{base}.md")
    else:
        candidates.append(material_root.parent / f"{expected_dir}.md")

    for expected_relative in candidates:
        expected = by_relative.get(expected_relative.as_posix())
        if expected is not None:
            return "已配对", expected_relative.as_posix()
    return "缺配对原文", "未找到 " + " 或 ".join(
        candidate.as_posix() for candidate in candidates
    )


def duplicate_groups(records: list[Record]) -> dict[str, str]:
    by_hash: dict[str, list[Record]] = defaultdict(list)
    for record in records:
        by_hash[record.sha256].append(record)
    groups: dict[str, str] = {}
    number = 0
    for digest in sorted(by_hash):
        matches = by_hash[digest]
        if len(matches) < 2:
            continue
        number += 1
        group = f"DUP-{number:04d}"
        for record in matches:
            groups[record.relative_path] = group
    return groups


def scan(source: Path) -> list[Record]:
    files = sorted(path for path in source.rglob("*") if path.is_file())
    by_relative = {path.relative_to(source).as_posix(): path for path in files}
    base_records: list[Record] = []
    for path in files:
        relative = PurePosixPath(path.relative_to(source).as_posix())
        material_type = classify_material(relative)
        req_id, target = suggested_target(relative, material_type)
        pair_status, pair_original = pair_info(
            relative,
            by_relative,
            material_type,
        )
        base_records.append(
            Record(
                relative_path=relative.as_posix(),
                size=path.stat().st_size,
                sha256=sha256_file(path),
                extension=relative.suffix.lower() or "(无扩展名)",
                material_type=material_type,
                suggested_req_id=req_id,
                suggested_target=target,
                version_hint=version_hint(relative),
                duplicate_group="",
                pair_status=pair_status,
                pair_original=pair_original,
            )
        )

    groups = duplicate_groups(base_records)
    return [
        Record(
            relative_path=record.relative_path,
            size=record.size,
            sha256=record.sha256,
            extension=record.extension,
            material_type=record.material_type,
            suggested_req_id=record.suggested_req_id,
            suggested_target=record.suggested_target,
            version_hint=record.version_hint,
            duplicate_group=groups.get(record.relative_path, ""),
            pair_status=record.pair_status,
            pair_original=record.pair_original,
        )
        for record in base_records
    ]


def write_csv(records: Iterable[Record], path: Path) -> None:
    fieldnames = [
        "relative_path",
        "size",
        "sha256",
        "extension",
        "material_type",
        "suggested_req_id",
        "suggested_target",
        "version_hint",
        "duplicate_group",
        "pair_status",
        "pair_original",
        "mapping_status",
        "notes",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            writer.writerow(record.__dict__)


def group_records(records: list[Record]) -> dict[str, list[Record]]:
    groups: dict[str, list[Record]] = defaultdict(list)
    for record in records:
        groups[family_key(PurePosixPath(record.relative_path))].append(record)
    return groups


def write_markdown(
    records: list[Record],
    path: Path,
    source: Path,
) -> None:
    type_counts = Counter(record.material_type for record in records)
    extension_counts = Counter(record.extension for record in records)
    duplicate_count = len({record.duplicate_group for record in records if record.duplicate_group})
    pair_missing = [record for record in records if record.pair_status == "缺配对原文"]
    groups = group_records(records)
    total_size = sum(record.size for record in records)

    lines = [
        "# 历史需求材料迁移盘点",
        "",
        f"> 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"> 扫描根目录：`{source}`",
        "> 本文件只读盘点，不代表已移动或已立项；正式编号必须在人工确认后分配。",
        "",
        "## 汇总",
        "",
        f"- 文件数：`{len(records)}`",
        f"- 总大小：`{total_size}` 字节",
        f"- 文件哈希重复组：`{duplicate_count}`",
        f"- 缺少配对原文的图片/附件：`{len(pair_missing)}`",
        "",
        "### 材料类型",
        "",
        "| 材料类型 | 文件数 |",
        "|---|---:|",
    ]
    lines.extend(f"| {table_cell(key)} | {value} |" for key, value in type_counts.most_common())
    lines.extend(
        [
            "",
            "### 扩展名",
            "",
            "| 扩展名 | 文件数 |",
            "|---|---:|",
        ]
    )
    lines.extend(
        f"| {table_cell(key)} | {value} |" for key, value in extension_counts.most_common()
    )

    lines.extend(
        [
            "",
            "## 候选需求族",
            "",
            "> 候选族只用于盘点，不等于正式需求编号。每个族需要人工确认是否合并、拆分或废弃。",
            "",
            "| 候选族 | 文件数 | Markdown | 图片 | 附件 | 版本提示 | 重复哈希组 | 建议目标 | 状态 |",
            "|---|---:|---:|---:|---:|---|---:|---|---|",
        ]
    )
    for family in sorted(groups):
        members = groups[family]
        versions = sorted({record.version_hint for record in members if record.version_hint != "未标记"})
        duplicate_groups_for_family = len(
            {record.duplicate_group for record in members if record.duplicate_group}
        )
        suggested = next(
            (
                record.suggested_target
                for record in members
                if record.suggested_target != "待人工判定"
            ),
            "待人工判定",
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    table_cell(family),
                    str(len(members)),
                    str(sum(record.extension == ".md" for record in members)),
                    str(sum(record.material_type == "图片附件" for record in members)),
                    str(
                        sum(
                            record.material_type == "业务附件"
                            for record in members
                        )
                    ),
                    table_cell("、".join(versions) if versions else "未标记"),
                    str(duplicate_groups_for_family),
                    table_cell(suggested),
                    "PENDING",
                ]
            )
            + " |"
        )

    special_types = {
        "历史快照",
        "派生视图",
        "知识材料",
        "可重建缓存",
        "采集诊断",
        "未分类",
    }
    special = [record for record in records if record.material_type in special_types]
    lines.extend(
        [
            "",
            "## 需要人工确认的特殊材料",
            "",
            "| 路径 | 类型 | 处理建议 |",
            "|---|---|---|",
        ]
    )
    if special:
        for record in special[:200]:
            lines.append(
                f"| {table_cell(record.relative_path)} | {table_cell(record.material_type)} "
                f"| {table_cell(record.suggested_target)} |"
            )
        if len(special) > 200:
            lines.append(f"| ... | 其余 {len(special) - 200} 个见 CSV | ... |")
    else:
        lines.append("| - | 无 | - |")

    lines.extend(
        [
            "",
            "## 使用规则",
            "",
            "1. 先在 CSV 中按 `relative_path`、`material_type`、`sha256` 和 `duplicate_group` 评审。",
            "2. 确认需求族和范围后，再用 `new_requirement.py` 分配正式 `REQ-ID`。",
            "3. 原文、图片和附件只能随确认后的原文版本归档；不得从旧目录直接覆盖现行版。",
            "4. 同哈希文件优先合并为一个原文版本并登记多个 `legacy_paths`。",
            "5. 历史快照、派生视图、知识材料和缓存不进入 `03_需求/` 正本。",
            "6. 本工具不会移动源文件，也不会自动写入 `requirement.yaml`。",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Legacy requirement document directory",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for generated inventory files",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Scan and print counts without writing inventory files",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    if not source.is_dir():
        raise SystemExit(f"Source directory does not exist: {source}")

    records = scan(source)
    if args.no_write:
        print(f"OK files={len(records)} source={source} write=NO")
        return 0

    output_dir = args.output_dir.expanduser().resolve()
    csv_path = output_dir / "迁移盘点.csv"
    markdown_path = output_dir / "迁移盘点摘要.md"
    write_csv(records, csv_path)
    write_markdown(records, markdown_path, source)
    print(
        f"OK files={len(records)} csv={csv_path.relative_to(ROOT).as_posix()} "
        f"summary={markdown_path.relative_to(ROOT).as_posix()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
