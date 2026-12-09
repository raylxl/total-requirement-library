#!/usr/bin/env python3
"""Rebuild human-readable requirement and domain-standard indexes."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    raise SystemExit("PyYAML is required: python -m pip install pyyaml")


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_DIR = ROOT / "03_需求"
INDEX_DIR = ROOT / "05_索引"
STANDARDS_DIR = ROOT / "07_域标准"
TENANTS_FILE = ROOT / "02_主数据" / "租户.yaml"
PRODUCTS_FILE = ROOT / "02_主数据" / "产品线.yaml"


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a YAML object")
    return data


def load_names(path: Path, key: str) -> dict[str, str]:
    data = load_yaml(path)
    return {
        item["code"]: item["name"]
        for item in data.get(key, [])
        if isinstance(item, dict) and item.get("code") and item.get("name")
    }


def load_requirements() -> list[dict[str, Any]]:
    requirements = []
    for folder in sorted(REQUIREMENTS_DIR.iterdir()):
        metadata = folder / "requirement.yaml"
        if folder.is_dir() and metadata.exists():
            requirements.append(load_yaml(metadata))
    return sorted(requirements, key=lambda item: str(item.get("id", "")))


def table_cell(value: Any) -> str:
    text = str(value if value is not None else "")
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()


def label_codes(codes: list[str], names: dict[str, str]) -> str:
    labels = [names.get(code, code) for code in codes]
    return "、".join(labels) if labels else "PENDING_SCOPE"


def requirement_line(
    meta: dict[str, Any],
    tenant_names: dict[str, str],
    product_names: dict[str, str],
) -> str:
    requirement_id = meta.get("id", "UNKNOWN")
    title = meta.get("title", "未命名需求")
    status = meta.get("status", "UNKNOWN")
    source_version = meta.get("current_source_version") or "PENDING"
    scope = meta.get("scope", {})
    tenant_codes = scope.get("tenant_codes", ["PENDING_SCOPE"])
    product_codes = scope.get("product_line_codes", ["PENDING_SCOPE"])
    return (
        f"| [{table_cell(requirement_id)}](../03_需求/{requirement_id}/README.md) "
        f"| {table_cell(title)} | `{table_cell(status)}` | `{table_cell(source_version)}` "
        f"| {table_cell(label_codes(tenant_codes, tenant_names))} "
        f"| {table_cell(label_codes(product_codes, product_names))} |"
    )


def requirement_header() -> list[str]:
    return [
        "| 需求编号 | 标题 | 状态 | 现行原文 | 租户 | 产品线 |",
        "|---|---|---|---|---|---|",
    ]


def write_all(
    requirements: list[dict[str, Any]],
    tenant_names: dict[str, str],
    product_names: dict[str, str],
) -> None:
    lines = [
        "# 全部需求",
        "",
        "> 本文件由 `06_工具/rebuild_index.py` 生成，请勿手工编辑。",
        "",
    ]
    lines.extend(requirement_header())
    lines.extend(
        requirement_line(meta, tenant_names, product_names) for meta in requirements
    )
    if not requirements:
        lines.append("| - | 当前没有登记需求 | - | - | - | - |")
    (INDEX_DIR / "全部需求.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_grouped(
    name: str,
    requirements: list[dict[str, Any]],
    scope_key: str,
    tenant_names: dict[str, str],
    product_names: dict[str, str],
    empty_message: str,
) -> None:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for meta in requirements:
        scope = meta.get("scope", {})
        codes = scope.get(scope_key, ["PENDING_SCOPE"])
        for code in dict.fromkeys(codes):
            groups[code].append(meta)

    lines = [
        f"# {name}",
        "",
        "> 本文件由 `06_工具/rebuild_index.py` 生成，请勿手工编辑。",
        "",
    ]
    if not groups:
        lines.append(empty_message)
    for code in sorted(groups):
        display_name = (
            tenant_names.get(code)
            if scope_key == "tenant_codes"
            else product_names.get(code)
        ) or code
        lines.extend(
            [
                f"## {table_cell(display_name)} (`{table_cell(code)}`)",
                "",
            ]
        )
        lines.extend(requirement_header())
        lines.extend(
            requirement_line(meta, tenant_names, product_names)
            for meta in groups[code]
        )
        lines.append("")
    (INDEX_DIR / f"{name}.md").write_text(
        "\n".join(lines).rstrip() + "\n",
        encoding="utf-8",
    )


def read_front_matter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError(f"{path} must start with YAML front matter")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"{path} has invalid YAML front matter")
    data = yaml.safe_load(parts[1])
    if not isinstance(data, dict):
        raise ValueError(f"{path} front matter must be a YAML object")
    return data


def load_standards() -> list[tuple[Path, dict[str, Any]]]:
    standards: list[tuple[Path, dict[str, Any]]] = []
    if not STANDARDS_DIR.exists():
        return standards
    for path in sorted(STANDARDS_DIR.glob("*.md")):
        if path.name != "README.md":
            standards.append((path, read_front_matter(path)))
    return sorted(standards, key=lambda item: str(item[1].get("id", "")))


def standard_line(path: Path, meta: dict[str, Any]) -> str:
    standard_id = meta.get("id", "UNKNOWN")
    title = meta.get("title", "未命名标准")
    status = meta.get("status", "UNKNOWN")
    version = meta.get("standard_version", "UNKNOWN")
    updated_at = meta.get("updated_at", "")
    requirement_ids = meta.get("requirement_ids", [])
    requirement_links = "、".join(
        f"[{table_cell(requirement_id)}](../03_需求/{requirement_id}/README.md)"
        for requirement_id in requirement_ids
    )
    if not requirement_links:
        requirement_links = "PENDING"
    return (
        f"| [{table_cell(standard_id)}](../07_域标准/{path.name}) "
        f"| {table_cell(title)} | `v{table_cell(version)}` | `{table_cell(status)}` "
        f"| {requirement_links} | {table_cell(updated_at)} |"
    )


def write_standards() -> int:
    standards = load_standards()
    lines = [
        "# 域标准",
        "",
        "> 本文件由 `06_工具/rebuild_index.py` 生成，请勿手工编辑。",
        "",
        "| 标准编号 | 标题 | 版本 | 状态 | 关联需求 | 更新时间 |",
        "|---|---|---|---|---|---|",
    ]
    lines.extend(standard_line(path, meta) for path, meta in standards)
    if not standards:
        lines.append("| - | 当前没有登记域标准 | - | - | - | - |")
    (INDEX_DIR / "域标准.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(standards)


def main() -> int:
    tenant_names = load_names(TENANTS_FILE, "tenants")
    product_names = load_names(PRODUCTS_FILE, "product_lines")
    requirements = load_requirements()
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    write_all(requirements, tenant_names, product_names)
    write_grouped(
        "按租户",
        requirements,
        "tenant_codes",
        tenant_names,
        product_names,
        "当前没有登记需求。",
    )
    write_grouped(
        "按产品线",
        requirements,
        "product_line_codes",
        tenant_names,
        product_names,
        "产品线主数据尚未立项，当前没有可展示的产品线分组。",
    )
    standard_count = write_standards()
    print(f"OK requirements={len(requirements)} standards={standard_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
