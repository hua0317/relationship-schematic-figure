---
name: relationship-schematic-figure
description: >-
  科研示意图（流程图/结构关系图/概念图）生成与保源编辑，绘图与核对分离：从案例材料
  （论文/协议文字、PDF、源数据、既有图源文件）中提取实体与关系（包含、并列、上下游、
  因果、时序、反馈），写成带逐字证据的 schematic_spec.json，由确定性脚本完成分层布局、
  关系语义端点映射、图例-图面-数据一致生成、可编辑 SVG 输出与 PNG/PDF/EPS/SVG/TIFF
  导出及期刊参数检查（分辨率、字体嵌入、线宽、色彩空间），并由独立核对脚本做硬性门禁
  （覆盖、证据逐字命中、图例自洽、语义一致、分组位置、数值与单位溯源）。另在副本上
  完成"改数据→重渲染→同步更新"与"改标签→再导出"两项回路证明，回答"改动数据后图能否
  同步更新"。也支持对既有 SVG 做保源编辑并留修改记录。适用于"画流程图""画结构关系
  示意图""按材料改这张图""数据变了图要跟着变"等指令。
  Use for scientific schematic/flowchart/relationship-diagram generation and
  source-preserving editing with relation-type grounding (sequence/causal/
  containment/feedback), deterministic layered editable SVG rendering, multi-format
  export (PNG/PDF/EPS/SVG/TIFF) with journal-parameter checks, a hard verification
  gate, and runtime proofs of data-driven re-rendering and editability.
---

# 科研示意图生成与编辑（绘图与核对分离）

## 用途与触发条件

当任务提供固定科研材料（方法/协议/论文文字、PDF、源数据表、既有图源文件）并要求完成
**科研示意图的生成或编辑**——实验流程图、系统结构关系图、概念框架图、包含/并列/上下游/
因果/时序关系的可视化——时使用本 Skill。核心方法：**先把关系写成结构化规格，再确定性
渲染，最后机器核对**——图上的每个实体、每条关系、每个数值与单位都必须来自规格，规格
里的每条都必须带材料中的逐字证据；布局、端点样式、图例、导出由脚本完成，核对由独立
脚本完成，与绘制分离。目标对应本题评分的四件事：

- **元素画对**：步骤/阶段/组分/输入输出/概念分型不混用（type 决定形状），命名以材料
  为准，不引入材料外元素。
- **关系画准**：sequence（时序/流程）、cause（因果，必须带关系标签）、contains（包含，
  绘为嵌套容器）、feedback（反馈回弧）、annotates（注释虚线）五种语义各有可区分画法
  （见 `docs/drawing_spec.md`），证据强度用线宽编码且必须进图例。
- **方向与分组对**：层级拓扑序由有向关系（sequence/cause）推导，不允许逆向主线；
  并列支路同层排列；容器分组约束成员位置；反馈以回弧表示。
- **可复核、可再导出、数据同步**：每个图元带 `node:<实体ID>` / `edge:<关系ID>` 的
  SVG id；图例由同一规格自动生成（图例-图面-数据一致由构造保证）；改数据后重跑
  build 即同步更新——流水线在副本上自动运行**数据驱动重渲染证明**
  （`data_driven_proof.json`：改一个数值→重渲染→新值出现、旧值消失、其余元素不变）
  与**可编辑性回路证明**（`editability_proof.json`：改标签→再导出→像素检查）。

## 输入与运行环境约定

- 案例输入：`/input/case.json` 与 `/input/task.md`；材料在 `/input/` 下（用脚本递归
  清点，不要凭文件名猜测内容——实际文件是事实依据）。
- 工作目录 `/app/work`；最终交付 `/app/output/result.json`（必须）及其引用的全部产物
  （SVG 源文件、各格式导出件、规格、核对报告、两份回路证明、修改记录）。
- 本 Skill 脚本位于 SKILL.md 同级 `scripts/`（评测平台上为 `/skills/weekly-skill/`，
  下文记作 `$SK`）。脚本仅用 Python 3 标准库；PDF 文本按 pdftotext → PyMuPDF → pypdf
  顺序探测；导出按 cairosvg → rsvg-convert → inkscape → chromium → matplotlib 顺序
  探测，EPS/TIFF 有专用后端，全部缺失时如实记录，不假装已导出。
- 预算约定：extract_case.py 会立即写一份诚实的 partial `result.json`；此后任何阶段
  失败都要让 `result.json` 反映真实状态。先完成单幅主图闭环，再改进细节。

## 标准流程

### 快速路径（先照此跑通，再按需读细节）

预算有限（64 次模型调用 / 900 秒）。全流程只需 **5 条命令**，中间文件全部就绪：

```bash
SK=/skills/weekly-skill
# 1) 解析案例（立即写诚实 stub result.json + spec/answers 骨架）
python $SK/scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --answers /app/work/answers.json --spec /app/work/schematic_spec.json
# 2) 你来做的事（唯一需要科学判断的一步）：阅读 parsed/fulltext_*.md 与
#    workorder_*.json，把 /app/work/schematic_spec.json 填成完整规格（见第 2 步）。
#    可先用启发式草稿加速（必须逐条审校后再用，禁止直接交付草稿）：
#    python $SK/scripts/draft_spec.py --parsed /app/work/parsed \
#        --out /app/work/spec_draft.json
# 3) 一条命令跑完 渲染→导出→门禁→content_map→两份回路证明（退出码即门禁结果）
python $SK/scripts/run_pipeline.py --spec /app/work/schematic_spec.json \
    --parsed /app/work/parsed --figure-dir /app/work/figure \
    --check-dir /app/work/check --formats png,pdf
# 4) 门禁非 0 时按 check_report.json 的 errors 逐条修 spec 后重跑上一条；
#    最多修 2 轮，仍不过则以 status=partial 交付并列出剩余 errors
# 5) 填 answers.json 的 result 字段（骨架已按契约预填）并组装交付
python $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/figure/figure.svg --include /app/work/figure/figure.png \
    --include /app/work/figure/figure.pdf --include /app/work/schematic_spec.json \
    --include /app/work/content_map.json \
    --include /app/work/check/check_report.json \
    --include /app/work/figure/export_report.json \
    --include /app/work/figure/change_records.json \
    --include /app/work/figure/editability_proof.json \
    --include /app/work/figure/data_driven_proof.json
```

**预算纪律**：脚本调用之外，你的模型调用应主要用于第 2 步（阅读材料 + 写规格）。
导出格式按任务要求填 `--formats`（如 `png,pdf,eps,tiff,svg`）；门禁修复不超过 2 轮；
剩余时间不足 5 分钟时，立即跳到第 5 步按当前真实状态交付，不要卡在修图上。

### 0. 读题

读 `/input/task.md` 与 `/input/case.json`：记录 `case_id`、`output_contract` 全部字段、
要求的图类型（流程图/结构关系图/概念图/图编辑）、目标导出格式与尺寸、期刊参数
（分辨率、字体嵌入、线宽、色彩空间）、图面要素要求（图例、标注、单位、子图编号）。
若 `/input/`（或其 `artifacts/` 子目录）含 `*-workorder.json` 等工单文件，它是对图面的
正式要求，必须逐条阅读——extract_case.py 会把它转存到 `parsed/workorder_*.json`。
任务说明、workorder 与材料冲突时以实际材料为准，冲突写入 `uncertainties`。

### 1. 解析案例（一条命令）

```bash
python $SK/scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --answers /app/work/answers.json --spec /app/work/schematic_spec.json
```

`--output` 立即写诚实 stub `result.json`（契约字段为 null、状态 partial）；
`--answers` 预生成答案骨架；`--spec` 预生成规格骨架（结构就位，你只填内容）。

先读 `/app/work/parsed/summary.json`：确认材料清单、各材料角色（描述来源/源数据/
既有图源文件）、建议模式（generate/edit）、后端与全部警告。产物：

- `materials.json`：全部输入文件及角色猜测；逐个确认。
- `fulltext_*.md`：每份描述来源的全文，含 `<!-- pN -->` 页码标记，证据定位以此为准。
- `datafiles.json`：源数据文件（CSV/TSV/JSON/XLSX）的列名与前几行，数值编码据此设计。
- `sources.json`：检测到的既有可编辑图源（SVG/drawio/XML）；存在时进入编辑模式。

### 2. 写规格（绘制前必须完成，本 Skill 的核心）

**阅读策略**：按摘要 → 图题注 → 流程/方法段落 的顺序选读 `fulltext_*.md`（有
`<!-- pN -->` 页码标记可跳读），其余位置用关键词定位后只读上下文，不要从头顺序通读。
源数据看 `datafiles.json` 的列名与样例行即可，数值在图上出现时再回查原文。

按 `/app/work/schematic_spec.json` 骨架填写（schema 与全部字段约定见
`docs/drawing_spec.md`）。**引用保真规则**（违反即被门禁判 error）：

- `quote` 必须从 `parsed/fulltext_*.md`（或 case_fields）**复制**，不要凭阅读
  记忆重写；长度 5–25 个词；不得加省略号或改动标点；PDF 断行连字符与连字
  （ﬁ/ﬂ）已被归一化容错，但措辞本身必须逐字。
- `source_file` 必须等于 `parsed/materials.json` 中某个文件的名字（basename，
  如 `protocol.md`）；写错名字同样判 error。

字段填写：

- `entities[]`：每个元素一条：`id`（短横线小写）、`label`（图面文字）、`type` ∈
  stage|step|component|input|output|concept|entity（决定形状）、可选 `group`（引用
  `groups[]` 的 id，绘为容器/相位带）、`sublabel`（方法/工具等次级标注）、
  `data`（`{value, metric}` 数值注释）与 `unit`（单位——**数值与单位都会被门禁
  逐条溯源**，材料里没有的一律不写）。每条必须带 `evidence`。
- `relations[]`：每条关系一条：`source`/`target` 为实体 id（contains 的 source 为
  组 id），`type` ∈ sequence|cause|contains|feedback|annotates（别名如 leads to、
  consists of 会被双侧一致归一化并记 warning），`label`（cause 必填，写材料中的
  机制动词），`strength`（strong|moderate|weak|putative，映射线宽；putative 自动
  虚线），`feedback: true` 自动绘回弧。同样必须带逐字 `evidence`。材料未明说方向时：
  不允许猜方向——改为 annotates 或标 `"evidence_status": "inferred"` 并记入
  `uncertainties`。
- `groups[]`：`{id, label, kind}`；kind=phase 时按成员所在层聚类绘制容器框。
  包含关系既可用 `entity.group` 也可用 `contains` 关系声明，两者必须一致
  （不一致即 error）。
- `canvas.direction`：LR（左→右流程）或 TB（上→下层级）；超宽时 LR 自动蛇形换行，
  组容器按行分块不重叠。
- `encoding`：线宽映射、虚线样式、`node_fill.categorical`（按组着色）等；**图例由
  脚本从本声明与实体/关系实际用法自动生成，不要手写图例**，这是图例-图面-数据
  一致性的来源。
- `title`/`notes`：标题不得含材料外论断。

材料不足以支撑某实体或某条关系时：删除它，或标 `"evidence_status": "inferred"` 并
记入 `uncertainties`。**不得**新增材料外的实体、关系、数值、单位或命名。

**启发式草稿（仅作加速）**：`draft_spec.py` 从 parsed 语料保守挖掘草稿（触发词
then/followed by/leads to/consists of 等，否定句跳过），全部引用逐字来自语料、带
`_draft` 标记。用它时**必须逐条审校**：删错边、修正实体类型与分组、补缺失主线——
草稿只解决"从哪开始"，关系判断由你完成。**不得**把未审校草稿直接交付。

### 3. 生成与导出（一条命令，可重复）

> 快速路径已用 `run_pipeline.py` 把本步与第 4 步合并为一条命令；分开执行的场景
> （如只改样式重渲染、分面板多图）再用下面的单步命令。

```bash
python $SK/scripts/build_schematic.py --spec /app/work/schematic_spec.json \
    --outdir /app/work/figure
python $SK/scripts/export_figure.py --svg /app/work/figure/figure.svg \
    --outdir /app/work/figure --formats png,pdf,eps,tiff,svg
```

`build_schematic.py` 确定性地产出：

- `figure.svg`：分层（layer-groups / layer-edges / layer-nodes / layer-legend），
  每图元带 `node:<id>` / `edge:<id>`，文本为真实 `<text>`（不转曲），字体族可替换。
- `layout.json`：全部几何与样式解析结果（核对与编辑共用）。
- `spec_resolved.json`：解析后的规格快照——**冻结它即冻结重复运行一致性**：同一
  案例重复运行必须产出相同的实体集、关系集、图例项与分组结构。**改动
  schematic_spec.json 中的数据值后重跑本命令，图面同步更新**（流水线在副本上
  自动验证这一性质并留痕）。

`export_figure.py` 按探测链导出 PNG（默认 300 dpi）/PDF/EPS/TIFF/SVG，写
`export_report.json`（每种格式：工具、尺寸、DPI、成功与否），并对 PNG 做**像素检查**
（`pixel_inspection`：宽高、非白像素占比、是否空白——空白图会在第 4 步被判 error）。
EPS/TIFF 无专用后端时落到 matplotlib 矢量/栅格回退（`ps.fonttype=42` 保证 EPS
字体嵌入），SVG 交付即源文件本身（`source-is-svg`，不重不覆盖）。探测链全失败时
如实记录失败原因，**不得**把 SVG 改名冒充其他格式。

**分面板与多图**：任务要求多面板（子图编号 a/b/c）或多张图时，不要塞进一张图——
为每个面板写一份独立 spec（`schematic_spec_<panel>.json`），分别运行
build/export/check（用 `--svg-name figure_<panel>.svg` 与独立 `--outdir`，如
`/app/work/figure_<panel>/`）；面板编号写进各 spec 的 `title`（如 "Workflow (a)
wet-lab phase"）；result 的契约字段描述主图，其余面板文件全部 `--include` 进
`/app/output/` 并在 `content_map` 与 notes 中说明面板划分依据。

### 3E. 编辑模式（材料含既有图源文件或 task.md 要求改图时）

`extract_case.py` 在 `sources.json` 中列出检测到的可编辑源（SVG/drawio/XML）。编辑
一律走"保源编辑"：按 `templates/edits.json` 写 `/app/work/edits.json`（rename-label /
set-fill / set-stroke / set-marker / move 等操作，每条带理由与证据），然后：

```bash
python $SK/scripts/edit_svg.py --source <既有图.svg> --edits /app/work/edits.json \
    --outdir /app/work/figure
python $SK/scripts/export_figure.py --svg /app/work/figure/figure_edited.svg \
    --outdir /app/work/figure --formats png,pdf
```

脚本只改指定元素，其余元素保持原样；`change_records.json` 逐条记录改前/改后/是否
命中（未命中即 error 并说明）。编辑分两种子模式：

- **A. 在本 Skill 生成图上编辑（优先）**：先按第 2–3 步从材料生成规范图，再把任务
  要求的修改作为 edits 应用在生成图上；核对走完整门禁（`run_pipeline.py --no-build
  --svg .../figure_edited.svg --change-records ...`）。**改端点/改语义时必须同步改
  spec**，否则语义检查会拦住（这是特性：图面不得与规格矛盾）。
- **B. 直接编辑外部 SVG**（任务明确要求保留原图布局时）：外部图没有 node:/edge:
  结构，核对用 `--svg-level basic`（跳过覆盖/图例/语义/分组/数值组，保留 spec
  证据、SVG 可解析、文本可编辑、导出与编辑记录检查），并在 `uncertainties` 说明
  "原图为外部来源，未重建语义结构，图面科学内容以编辑记录与原文核对为准"。

既有图只有位图（PNG/TIFF）而无源文件时：按材料内容重绘为可编辑 SVG（回到第 2 步），
并在 `uncertainties` 明确说明"原图无可编辑源，按可见内容重绘，细节以重绘为准"。

### 4. 机器核对（必须通过，硬性门禁）

```bash
python $SK/scripts/check_schematic.py --spec /app/work/schematic_spec.json \
    --svg /app/work/figure/figure.svg --layout /app/work/figure/layout.json \
    --parsed /app/work/parsed --export-report /app/work/figure/export_report.json \
    --outdir /app/work/check
# 编辑模式 A：--svg 指向 figure_edited.svg，另加 --change-records
# 编辑模式 B（外部 SVG）：省略 --layout，加 --svg-level basic 与 --change-records
```

核对项（error / warning 两级，**存在任何 error 时退出码为 1**）：

- **证据逐字命中**：每个实体/关系的 `evidence.quote` 必须在对应来源全文中逐字找到
  （空白归一化后）；`evidence_status=inferred` 的条目豁免但必须在 uncertainties 登记。
- **覆盖**：规格中每个实体在 SVG 中有且仅有一个 `node:<id>`，每条非 contains 关系
  有 `edge:<id>`；反向亦检查（SVG 里不允许出现规格之外的节点/边）。
- **图例自洽**：图面用到的每种形状、端点样式、线宽档、虚线、组色都必须有图例条目；
  图例中每条目必须真的被图面使用。
- **语义-样式一致**：sequence/cause/feedback→实心箭头，annotates→无端点虚线，
  contains→容器嵌套（无 edge 元素），putative→虚线；不一致即 error。
- **分组与方向**：分组节点必须完整落在其容器内；contains 与 entity.group 必须一致；
  层级拓扑序由 sequence/cause 推导，回弧只允许出现在 feedback/逆向关系。
- **数值与单位溯源**：图面出现的每个数值**与其单位**必须在源数据或来源全文中
  出现；找不到即 error。
- **可读性与可编辑**：标签不超形状、无空标签、无重名歧义、字体族已声明、SVG 可解析
  且文本为 `<text>`、非 ASCII 字符逐字形可被字体链覆盖；导出件存在且 dpi/线宽满足
  期刊参数（min-dpi 默认 150，任务另有要求时传参）。
- **回路证明**：`editability_proof.json` 与 `data_driven_proof.json` 由流水线自动生成；
  status=proven 才可在 result 中声称"可编辑/数据可同步"。

**门禁规则：`status: pass`（退出码 0）才允许把图稿写入 `result.json` 的 `result`
字段并复制到 `/app/output/`。** 未通过：修复后重跑 build → check；预算耗尽仍无法
通过时，`result.json` 保持 `status: partial`，在 `uncertainties` 如实列出剩余
errors，绝不把未通过核对的图稿当作正式结果。

### 4.5 重复运行一致性（可靠性要求）

同一案例多次运行必须产出**相同的实体集、关系集、图例项与分组结构**：以
`spec_resolved.json` 为唯一事实来源，渲染阶段不得新增内容；以 check_report 的
`stats`（实体数/关系数/图例项数/分组数）为一致性指纹，两次运行必须一致。可随时用
`python $SK/scripts/selfcheck.py` 复跑内置合成回归题集（正例通过 + 负例全部检出 +
数据更新重绘回归 + 编辑模式，退出码正确），确认渲染与核对脚本本身行为稳定。

### 5. 组装结果

先生成内容映射与来源/修改记录（run_pipeline.py 在门禁通过后自动执行；分开执行时：）

```bash
python $SK/scripts/build_content_map.py --spec /app/work/schematic_spec.json \
    --figure-dir /app/work/figure --out /app/work/content_map.json \
    --export-report /app/work/figure/export_report.json \
    --parsed /app/work/parsed \
    --check-report /app/work/check/check_report.json \
    --change-records-out /app/work/figure/change_records.json
```

再在 `/app/work/answers.json` 骨架上填充 `result`。契约字段名以运行时
`case.json` 的 `output_contract` 为准（extract 阶段已预填骨架；不要凭记忆写字段名）。
常见字段的填写指引：

- 图源类字段（如 `editable_source`）：SVG 源文件说明（分层、node:/edge: id、文本
  不转曲），文件本体用 `--include` 随附；
- 导出类字段（如 `export_artifact`）：各格式说明（工具、DPI、像素检查结论、EPS
  字体嵌入方式），报告随附；
- `content_map`：`"@file:/app/work/content_map.json"`（图元→来源逐条映射）；
- `compliance_checks`：`"@file:/app/work/check/check_report.json"`；
- 可编辑性/数据同步类字段：引用两份回路证明文件；
- `exceptions`：异常/限制说明列表（材料缺失、无法判断、导出降级、CMYK 未转换等；
  无则 `[]`），与 `uncertainties` 保持一致。

**长文本不要手工嵌进 JSON**，用 `@file:` 引用由脚本内联。最后按
`templates/checklist.md` 逐项自查。

## 异常处置

- **材料无方向信息**：相关边改 annotates 或标 inferred，写入 `uncertainties`；
  不得猜上下游。
- **数值找不到单位**：只写数值并在 `uncertainties` 说明单位缺失，或两者都不写；
  门禁会把无出处的单位判 error。
- **实体过多图面不可读**（>40 实体或任一层过密）：按材料主线/支线拆多份 spec
  分面板渲染（见第 3 步），或省略 inferred 的次要元素并说明。
- **导出后端缺失**：记录探测链每步结果；EPS 只有 matplotlib 回退时如实注明
  "简化重绘回退（图例面板除外）"；全部失败时交付 SVG + export_report（含失败
  原因），status 记 partial。
- **色彩空间**：SVG/导出默认 sRGB；期刊要求 CMYK 时在 `exceptions` 声明需由
  排版端转换，不谎称已转换。
- **预算紧张**：优先级 (1) extract_case + stub result，(2) 规格主线实体与关系，
  (3) build/export/check 闭环，(4) 多格式导出与细节修饰。

## 本 Skill 不做什么

- 不做统计分析与显著性计算（数值一律来自源数据，不重新计算）。
- 不设计实验、不写论文正文；图注以外不产出散文。
- 不生成材料之外的实体、关系、数值、单位；不把未通过核对的图稿记为成功；
  不把未审校的草稿直接交付。
- 不含任何预制答案；每次运行只处理当次案例实际提供的材料。

## 文件清单

- `scripts/extract_case.py`：案例清点 + 描述来源全文/源数据/既有图源提取 + stub
  result.json + 规格骨架。
- `scripts/build_schematic.py`：规格 → 分层拓扑布局（LR 蛇形换行/容器分块）→ 分层
  可编辑 SVG（语义端点、回弧避障、自动图例、溯源条）。
- `scripts/export_figure.py`：SVG → PNG/PDF/EPS/TIFF/SVG 探测链导出（cairosvg →
  rsvg-convert → inkscape → chromium → matplotlib-fallback，EPS 用 ps.fonttype=42
  嵌入字体，TIFF 走 PNG+Pillow/matplotlib 链），写 export_report.json。
- `scripts/edit_svg.py`：既有 SVG 保源编辑（指定元素级修改，其余不变），写
  change_records.json。
- `scripts/check_schematic.py`：硬性门禁核对（证据命中、覆盖、图例自洽、语义-样式、
  分组位置、数值与单位溯源、期刊参数、可读可编辑），error 时退出码为 1。
- `scripts/fonts.py`：CJK 感知字体回退链与逐字形覆盖检查（matplotlib 可用时）。
- `scripts/selfcheck.py`：内置合成回归题集（正例 + 负例检出 + 数据更新重绘回归 +
  编辑模式）。
- `scripts/run_pipeline.py`：一键流水线（渲染→导出→门禁→content_map→可编辑性
  回路证明→数据驱动重渲染证明），退出码即门禁结果，各阶段留痕。
- `scripts/draft_spec.py`：启发式规格草稿（仅加速；输出带 `_draft` 标记，必须审校）。
- `scripts/prove_editability.py`：副本上 改标签→再导出→像素检查 回路证明。
- `scripts/prove_datadriven.py`：副本上 改数据→重渲染→同步更新 回路证明
  （含确定性重渲染与结构保持检查）。
- `scripts/build_content_map.py`：content_map.json（图元→来源映射）与生成模式记录。
- `scripts/build_result.py`：按 output_contract 组装 result.json（契约字段同时
  写入顶层与 result 对象）。
- `scripts/pixels.py`：导出 PNG 像素检查（Pillow → matplotlib → 纯标准库 PNG 解码）。
- `scripts/common.py`：JSON/文本读写与文本归一化工具。
- `templates/schematic_spec.json`、`templates/edits.json`、`templates/checklist.md`：
  规格骨架、编辑操作骨架、交稿自查清单。
- `docs/drawing_spec.md`：绘图规范（实体分型、关系语义表、分组与方向约定、数值与
  单位规则、配色与编码、导出与期刊参数）。
- `docs/failure_analysis.md`：基础 Agent 在本题上的高频失败模式、对策与回归题集。
- `examples/minimal_example.md`：最小调用示例（示意输出，非正式案例结果）。
- `README.md`：使用与方法说明（依赖、调用步骤、适用范围、限制）。
