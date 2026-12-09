# 总需求库

本仓是独立 Git 正本仓，用于保存需求的原文、需求理解、拍板口径、范围元数据、
过程证据、域标准和变更历史。

测试用例不复制到本仓。需求与用例通过稳定编号建立关联：

- 需求编号：`REQ-YYYYMMDD-NNN`
- 用例编号：沿用 `total-case-library` 中的 `case_id`

## 当前试点

- 需求：`REQ-20261209-001` 冷链云仓-平台价格
- 租户：`T-CCW`
- 产品线：`PL-FIN`（财务产品线）
- 状态：`IN_REVIEW`，治理状态 `OPEN`
- 当前原文：`SV-20261209-001`（`11.30_v2`）
- 关联域标准：`STD-PLATFORM-PRICE`，当前 `DRAFT`
- 关联用例：146 条 `TC-FIN-*`，现存覆盖基于 `11.30_v1`，待按 `11.30_v2` 做影响复核
- 开放项：`Q-001` 累计上限章节性质、`Q-002` 总部收业务仓查看权限

该试点的目标是先验证“原文版本化 + 理解只增不覆盖 + 稳定编号关联 + 域标准复用”这条链路，而不是一次性迁移全部历史需求。

## 核心边界

| 内容 | 正本位置 |
|---|---|
| 需求原文与附件 | 本仓 `03_需求/<REQ-ID>/原文与附件/` |
| 需求理解与拍板口径 | 本仓 `03_需求/<REQ-ID>/需求理解说明.md` |
| 接收卡、答疑、代码核实等过程证据 | 本仓 `03_需求/<REQ-ID>/过程材料/` |
| 需求范围与关联 | 本仓 `03_需求/<REQ-ID>/requirement.yaml` |
| 跨需求复用的用例编写标准 | 本仓 `07_域标准/` |
| 测试用例正文 | `total-case-library` |
| 用例执行结果 | `total-case-library/executions/` |

## 租户与产品线

租户和产品线是两个独立维度，均由 `requirement.yaml` 中的范围字段表达。

- 租户只使用 `02_主数据/租户.yaml` 中的稳定编码。
- 产品线只使用 `02_主数据/产品线.yaml` 中的稳定编码。
- 系统一级菜单不是产品线，不得拿菜单名称代替产品线编码。
- 财务产品线可覆盖多个租户，但每条需求仍须单独声明实际租户范围。
- 未确认范围使用 `PENDING_SCOPE`，不得默认写成 `ALL`。
- 跨租户公共能力必须先明确范围类型，再登记多个租户编码。

## 更新原则

- 蓝湖原文每次采集先登记为采集事件，不直接覆盖现行版。
- 正文和附件没有实质变化时不推进 `current_source_version`。
- 发生实质变化时新增不可变原文版本，并追加 `变更记录.md`。
- 产品答疑和代码核实是决策证据，最终结论回写唯一一份 `需求理解说明.md`。
- 图片与具体原文版本成对归档，不脱离原文单独移动。
- 合并需求、模块汇总、知识学习材料属于派生视图，不进入 `03_需求/`。

浏览入口由索引生成：

- `05_索引/全部需求.md`
- `05_索引/按租户.md`
- `05_索引/按产品线.md`
- `05_索引/域标准.md`

## 目录

```text
total-requirement-library/
├── 00_总索引.md
├── 01_规范/
│   ├── 需求正本规范.md
│   ├── 编号与元数据规范.md
│   ├── 租户与产品线分类.md
│   ├── 变更与审核规范.md
│   └── requirement.schema.yaml
├── 02_主数据/
│   ├── 租户.yaml
│   └── 产品线.yaml
├── 03_需求/
│   └── <REQ-ID>/
│       ├── README.md
│       ├── requirement.yaml
│       ├── 需求理解说明.md
│       ├── 变更记录.md
│       ├── 用例与验证关联.md
│       ├── 过程材料/
│       └── 原文与附件/
│           ├── 原始需求/
│           ├── 图片/
│           ├── 附件/
│           └── 来源清单.md
├── 04_模板/
│   ├── 需求目录/
│   └── 域标准/
├── 05_索引/
│   └── 派生视图/
├── 06_工具/
│   ├── new_requirement.py
│   ├── register_capture.py
│   ├── plan_migration.py
│   ├── rebuild_index.py
│   └── validate_library.py
└── 07_域标准/
```

## 常用命令

```powershell
# 新建需求目录
python 06_工具/new_requirement.py --title "需求标题" --source-system "蓝湖"

# 登记一次需求采集。默认只登记，不推进现行版本
python 06_工具/register_capture.py --requirement REQ-YYYYMMDD-NNN --file "候选原文.md"

# 同时登记候选图片和附件目录
python 06_工具/register_capture.py --requirement REQ-YYYYMMDD-NNN --file "候选原文.md" --images-dir "候选_images" --attachments-dir "候选_attachments"

# 人工确认正文实质变化后，将采集版本提升为现行原文
python 06_工具/register_capture.py --requirement REQ-YYYYMMDD-NNN --file "候选原文.md" --promote

# 只读盘点旧需求目录，生成候选迁移映射，不移动旧文件
python 06_工具/plan_migration.py

# 校验主数据、编号、范围和必需文件
python 06_工具/validate_library.py

# 重建需求索引
python 06_工具/rebuild_index.py
```

## 关联总用例库

在需求的 `requirement.yaml` 中写入 `relations.case_ids`，同时在
`用例与验证关联.md` 中说明验证范围。不得在本仓复制用例正文、执行证据或测试结果台账。

