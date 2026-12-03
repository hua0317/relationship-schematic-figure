# 交稿前自查清单（relationship-schematic-figure）

逐条打勾后再组装 `result.json`。任何一条不满足，就在 `uncertainties` /
`exceptions` 里如实写明，并把 `status` 降为 `partial`。

## 内容正确性

- [ ] `check_report.json` 的 `status` 为 `pass`，`errors` 为空（退出码 0）。
- [ ] 每个实体与每条关系都有 `evidence.{source_file, locator, quote}`，且
      `quote` 为材料逐字片段（不是改写、没有省略号）。
- [ ] 图面元素数量 = 规格数量：`stats.n_entities / n_relations / n_groups`
      与规格一致，SVG 中没有规格之外的节点或边。
- [ ] 关系类型正确区分：sequence/cause 为实线实心箭头且 cause 带机制动词标签；
      annotates 为无端点虚线；contains 绘为容器嵌套（无 edge 元素）；
      feedback 为回弧。
- [ ] 流向与材料一致：主线不存在与材料相反的箭头；层级由 sequence/cause 推导。
- [ ] 分组不矛盾：`entities[].group` 与 `contains` 关系一致，成员完整落在容器内。
- [ ] 数值与单位都有出处：图上每个数字、每个单位都能在源数据或全文中找到。
- [ ] 未新增材料外的实体、关系、数值或命名。

## 图面要素

- [ ] 图例存在且为脚本自动生成（不要手写）：图面用到的形状/端点/线宽/虚线/
      组色全部有图例条目，且每条图例都被实际使用。
- [ ] 标注与单位显示正常：`sublabel`、`data.value + unit` 未溢出形状。
- [ ] 子图编号（若任务要求）：各面板标题含编号，面板划分依据写入 notes。
- [ ] 标题不含材料外论断。

## 交付物与格式

- [ ] 任务要求的每种导出格式都成功（`export_report.json` 中 `success: true`），
      位图 dpi 满足要求（默认 300），EPS 使用字体嵌入后端。
- [ ] 降级导出如实标注：matplotlib 回退、CMYK 未转换等写进 `exceptions`。
- [ ] 源 SVG 随附且未改名冒充其他格式；`--include` 已带上 figure.svg。
- [ ] `content_map.json` 覆盖全部图元并含来源 sha256 版本留痕。
- [ ] `editability_proof.json` 与 `data_driven_proof.json` 为 `proven`；若为
      `failed`，不得在 result 中声称"可编辑/数据可同步"，并在 notes 说明原因。

## 结果组装

- [ ] `case_id` 来自 `/input/case.json`。
- [ ] `output_contract` 的每个字段都在 result.json 中（顶层与 `result{}` 双写），
      缺失的为 `null` 并出现在 `uncertainties`。
- [ ] 长文本用 `@file:` 内联，未手工粘贴进 JSON。
- [ ] `status` 与实际完成度一致：`success` 仅在门禁 pass 且导出齐备时使用。
- [ ] 全部产物已复制到 `/app/output/`（build_result.py 的 `--include`）。

## 一致性（可靠性）

- [ ] 同一规格重复运行产出相同实体/关系/图例/分组（`spec_resolved.json` 为指纹）。
- [ ] 可选：`python $SK/scripts/selfcheck.py` 全绿，证明脚本本身行为稳定。
