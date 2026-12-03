# 绘图规范（relationship-schematic-figure）

本文件是 `build_schematic.py` 与 `check_schematic.py` 共同遵守的唯一约定。
渲染与核对都从这里取值：规格写什么，图上就画什么；图上有什么，图例里就必须有什么。

## 1. 画布与流向

| 字段 | 取值 | 含义 |
|---|---|---|
| `canvas.direction` | `LR` / `TB` | 主流向：左→右（流程/时序）或上→下（层级/包含）。 |
| `canvas.width` | 像素整数 | LR 模式下决定蛇形换行的宽度；元素过多时自动分行，奇数行反向排列。 |
| `canvas.font_family` | 字体族字符串 | 必须声明；导出与核对都按此回退（Arial/Helvetica 为默认拉丁链）。 |

层级（rank）由有向关系（`sequence` / `cause`，以及未标 `feedback` 的 directed 边）做
拓扑排序推导。图中不存在环状主线：若材料给出循环，须把返回的一条边标
`"feedback": true`，它不参与层级计算并绘为回弧。

## 2. 实体分型（`entities[].type`）

| type | 形状 | 适用 |
|---|---|---|
| `stage` | 圆角胶囊（半高圆端） | 阶段/流程大块（如"预处理阶段"） |
| `step` | 圆角矩形 | 具体步骤/操作 |
| `component` | 直角矩形 | 系统组分/模块 |
| `input` / `output` | 平行四边形 | 输入物料 / 输出产物 |
| `concept` | 椭圆 | 抽象概念/状态/假设 |
| `entity` | 圆角矩形 | 材料未给出上述区分时的默认 |

`label` 为图面主文字；`sublabel` 为次级标注（方法、仪器、试剂），`data.value` +
`unit` 为第三行数值注释。三者都会进入可编辑性检查与字体覆盖检查。

## 3. 关系语义表（`relations[].type`）

| type | 画法 | 约束 |
|---|---|---|
| `sequence` | 实线 + 实心箭头 `mk-arrow` | 表示时序/流程先后；参与层级拓扑排序。 |
| `cause` | 实线 + 实心箭头 `mk-arrow` | 表示因果/驱动；**必须**写 `label`（材料中的机制动词，如 *leads to*）；参与层级排序。 |
| `feedback` | 曲线回弧 + 实心箭头 | 由 `"feedback": true` 触发（自动归入此型）；跨行时走行间通道折线避障。 |
| `contains` | **不画线**：绘为组容器嵌套 | `source` 必须是 `groups[]` 中的 id，`target` 必须是实体；与 `entities[].group` 必须一致，否则 error。 |
| `annotates` | 虚线、**无端点箭头** | 注释/关联说明，不表示流向；不参与层级排序。 |

别名归一化（渲染与核对使用同一张表，因此两侧永远一致）：
`then/followed by/next/subsequent → sequence`；`leads to/results in/causes/drives/
produces/induces → cause`；`includes/comprises/consists of/part of/has part →
contains`；`notes/comment/label → annotates`。命中别名会记 warning，建议直接写规范名。

## 4. 视觉编码

| 变量 | 来源 | 规则 |
|---|---|---|
| 线宽 | `encoding.edge_width_by_strength` | strong 3.0 / moderate 2.0 / weak 1.2 / putative 1.2（默认）；核对会验证实际宽度与映射一致。 |
| 虚线 | `strength = putative` 或 `type = annotates` | putative 用 `encoding.edge_dash_putative`（默认 4,3）；annotates 固定 6,4。 |
| 节点填充 | `encoding.node_fill` | `categorical`（按 group id 取色）优先；否则 `data.value` 存在时按 `domain`/`colors` 发散色带映射。 |
| 文字颜色 | 自动 | 按填充亮度反相（深底白字、浅底黑字），保证对比度。 |
| 关系标签 | `relations[].label` | 白描边（`paint-order: stroke`）压在边中点上方，避免与线混在一起。 |

**图例不可手写。** `build_schematic.py` 从规格与实际用法生成 `layer-legend`，条目类型
包括：出现过的形状、出现过的关系型、用到的线宽档、是否出现虚线、各分组色、
是否使用填充编码。图例右下角的溯源条写明"实体数/关系数、全部带逐字引用"。
`check_schematic.py` 双向核对：图面用了就必须有图例条目，图例声明了就必须被使用。

## 5. 分组容器（`groups[]`）

`{id, label, kind}`；`kind` 目前用 `phase`（阶段）与 `container`（一般容器）。
容器框由成员实际包围盒外扩得到；LR 蛇形换行时，同一分组在每一行各画一个框
（`group_boxes`），避免出现跨越整图的巨大重叠框。核对项：分组节点必须完整落在
其容器内；`contains` 关系必须与 `entities[].group` 一致。

## 6. 数值与单位

- `entities[].data.value` 与 `entities[].unit` 都会逐个回查材料文本（数值做
  边界安全匹配，单位做逐字匹配），找不到即 error。
- `relations[].label` 里的数字同样回查。
- 不做任何换算：材料写 "25 million reads" 就填 `"value": "25", "unit":
  "million reads"`；不要为了"图面整齐"改成 2.5×10⁷——那会失去溯源。
- 无法确定单位时只写数值并计入 `uncertainties`，或整体不写。

## 7. 子图编号与多面板

`canvas.title` 支持任意文本，面板编号直接写进标题（如 `Preprocessing (a)`），
每个面板一份 spec、一份 SVG、一次导出。多面板时不要合并到单张 SVG：面板划分
依据写进 `notes` 与 `content_map`。若任务要求把多面板合为一张图，则在同一
spec 里用 `groups` 表达面板，容器标签写面板号。

## 8. 导出与期刊参数

| 格式 | 后端探测链 | 说明 |
|---|---|---|
| `png` | cairosvg → rsvg-convert → inkscape → chromium → matplotlib 回退 | 默认 300 dpi，写 `pixel_inspection`（宽高/非白占比/是否空白）。 |
| `pdf` | 同上 | 矢量；字体由后端嵌入。 |
| `eps` | cairosvg(svg2ps) → inkscape → matplotlib 回退（`ps.fonttype=42`） | Type 42 嵌入可缩放字体，满足"字体嵌入"要求。 |
| `tiff` | PNG（同链）→ Pillow（`tiff_lzw`，带 dpi）→ matplotlib | 记录 `dpi` 字段。 |
| `svg` | `source-is-svg` | 不复制、不覆盖源文件：源 SVG 即交付物。 |

核对端（`check_schematic.py`）的期刊参数检查：`--min-dpi`（默认 150，任务要求
300 时传 300）约束位图格式；最小线宽 < 0.5 pt 判 error；字体嵌入与色彩空间
（sRGB，CMYK 需排版端转换）以 warning 形式记录，须在 `exceptions` 中如实声明，
不得声称已完成 CMYK 转换。

## 9. 引用保真（最容易被门禁拦下的地方）

- `quote` 从 `parsed/fulltext_*.md` 或 `parsed/case_fields/*.md` 里**复制**，
  5–25 词，不加省略号、不改标点；空白与 PDF 连字/断词连字符已被归一化容错。
- `source_file` 必须是 `parsed/materials.json` 中某文件的 basename。
- 材料确实没说：删除该元素，或标 `"evidence_status": "inferred"`（豁免逐字检查，
  但必须出现在 `uncertainties`）。**不允许**用记忆里的"常识"补关系。
