# 失败模式分析：无 Skill 的 Agent 在科研示意图任务上的典型错误与对策

本文件说明本 Skill 的设计动机。每一条"失败模式"都对应一个脚本级机制，
并在 `selfcheck.py` 的合成回归题集中有对应负例。

## 1. 内容层面

| 失败模式 | 表现 | 本 Skill 的对策 | 对应检查 |
|---|---|---|---|
| 凭记忆编关系 | 图面出现材料里没有的步骤、组件或因果 | 规格是唯一事实来源，每条实体/关系必须带逐字 `evidence.quote` | `evidence`：逐字命中，找不到即 error |
| 关系类型混用 | 把时序（sequence）与因果（cause）画成同一种线，或把注释画成流向 | 五种关系类型各有固定端点/线型表（`docs/drawing_spec.md`），渲染与核对共用同一张表 | `semantics`：marker/dash/label 不一致即 error |
| 方向猜错 | 材料未说明先后，Agent 按"常识"排上下游 | 层级只从有向关系推导；无方向证据时必须改 annotates 或标 inferred | `evidence` + `uncertainties` 强制登记 |
| 包含关系画成箭头 | 把"由…组成"画成一条流程线 | `contains` 不画线，绘为容器嵌套，并与 `entities[].group` 交叉校验 | `groups`：contains 与 group 矛盾即 error |
| 数值/单位无出处 | 图上写 "25 million reads" 但材料里是别的数，或单位凭空补 | 数值与单位**分别**回查语料；不做任何换算 | `numbers`：数值与单位逐项溯源 |
| 图例与图面脱节 | 手写图例，改了图忘了改图例 | 图例由实际用法自动生成，且双向核对 | `legend`：用了没条目 / 有条目没用 都是 error |
| 分组重叠 | 换行后同一分组的成员被一个巨大框罩住 | 容器按 (分组, 行) 聚类分块绘制 | `groups`：成员必须完整落在其框内 |

## 2. 可编辑性与数据同步层面（本题核心）

| 失败模式 | 表现 | 本 Skill 的对策 |
|---|---|---|
| 声称可编辑但没验证 | result 里写"SVG 可编辑"，实际文本已转曲或无 id | `prove_editability.py` 在副本上真做 改标签→再导出→像素检查，写 `editability_proof.json`；`check_schematic.py` 要求文本为 `<text>` |
| 声称数据同步但没演示 | 写"改数据图会更新"，但只有人工重绘能力 | `prove_datadriven.py` 在副本上真做 改数值→重渲染→断言新值出现/旧值消失/元素 id 不变/更新后仍过门禁，写 `data_driven_proof.json` |
| 改图与改规格不同步 | 直接编辑 SVG，规格留着旧语义 | 模式 A 下语义核对使用规格，图面与规格矛盾即 error（特性） |
| 外部图硬套结构 | 对外部 SVG 强行跑完整门禁，全是误报 | `--svg-level basic` 明确跳过结构类检查并记录 warning |

## 3. 导出与期刊参数层面

| 失败模式 | 表现 | 对策 |
|---|---|---|
| 假导出 | 把 SVG 改名成 .png/.pdf | `export_report.json` 记录真实工具链；SVG 交付走 `source-is-svg` 明确标记 |
| 空白导出件 | 导出成功但内容空白 | PNG/TIFF 像素检查（非白占比），空白即 error |
| 字体未嵌入 | EPS 用 Type 3 位图字体，期刊退回 | 回退链设置 `ps.fonttype=42`；报告记录实际后端 |
| 分辨率不足 | 位图 72 dpi 交稿 | `--min-dpi` 门禁（默认 150，任务要求 300 时传 300） |
| 色彩空间谎报 | 声称已转 CMYK | 只声明 sRGB，CMYK 需求写入 `exceptions` |

## 4. 流程与预算层面

| 失败模式 | 表现 | 对策 |
|---|---|---|
| 超时零交付 | 精修图面直到预算耗尽 | `extract_case.py` 第一步就写诚实 stub `result.json`；快速路径 5 条命令；修复轮次上限 2 |
| 编排耗预算 | 反复试错脚本参数 | `run_pipeline.py` 一键串起全部阶段，退出码即门禁结果 |
| JSON 转义损坏 | 长文本手嵌进 answers.json 导致截断 | `@file:` 引用由 `build_result.py` 内联 |
| 直接交付草稿 | 启发式草稿含错误关系 | 草稿带 `_draft` 标记，SKILL.md 明令禁止未审校交付；`selfcheck.py` 只验证草稿引用的逐字性，不把它当正例 |
| 不可复现 | 同样输入两次运行出不同图 | 纯 stdlib 确定性渲染 + `spec_resolved.json` 冻结 + 字节级重渲染断言 |

## 回归题集（`selfcheck.py`，36 例）

正例：门禁通过、回弧绘制、contains 无边元素、annotates 虚线无端点、字节级确定性、
数据变更同步且仍过门禁、连字符断词引用容错、数值格式容错（42.0↔42）、别名归一化只
出 warning、未声明分组自动补容器、cause 缺标签只出 warning、inferred 豁免且计数、
草稿引用逐字、环状流程展开为不同层级并记 warning、编辑应用、外部 SVG basic 模式通过
并记录跳过项。

负例（每项必须被检出且退出码为 1）：假引用、缺 source_file、非法关系类型、未知端点、
重复实体 id、数值无出处、单位无出处、SVG 缺节点、annotates 被加箭头、成员越出容器、
contains 与 group 矛盾、图例条目缺失、导出失败、位图 dpi 不足、数字子串假命中
（2.4 不得命中 42）。编辑端另含"文件缺失（rc=2）"与"改不中（rc=1）"两类拒绝路径。
