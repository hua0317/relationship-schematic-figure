# relationship-schematic-figure

科研示意图（实验流程图、系统结构关系图、概念框架图）的**生成与保源编辑** Skill。
适用于 Bohrium 周赛 Skill authoring 题《科研示意图生成与编辑》（workorder
`editable_relationship_schematic`）。

## 方法：规格 → 确定性渲染 → 机器核对

本 Skill 不让模型直接"画"图。模型只做一件需要判断的事：把材料里的实体与关系写成
`schematic_spec.json`，并为每一条附上材料中的**逐字引用**。之后：

1. `build_schematic.py`（纯 Python 标准库）把规格渲染成分层、可编辑、带 id 的 SVG
   与 `layout.json`。同样的规格永远得到同样的图。
2. `export_figure.py` 按后端探测链导出 PNG/PDF/EPS/TIFF/SVG 并写导出报告。
3. `check_schematic.py` 独立于渲染器重新推导全部期望并核对，有任何 error 即退出码 1，
   图不得作为正式结果交付。
4. `run_pipeline.py` 把上述步骤串成一条命令，并自动完成两项**回路证明**（见下）。

## 关系语义（对应题目的关系类型要求）

| 规格 `relations[].type` | 画法 | 说明 |
|---|---|---|
| `sequence` | 实线 + 实心箭头 | 时序/流程先后，参与层级拓扑排序 |
| `cause` | 实线 + 实心箭头 + 必填标签 | 因果/驱动，标签写材料中的机制动词 |
| `contains` | 容器嵌套（不画线） | 包含关系；与 `entities[].group` 交叉校验 |
| `feedback` | 曲线回弧 | `"feedback": true` 触发；跨行时走行间通道折线避障 |
| `annotates` | 虚线、无端点箭头 | 注释/关联，不表示流向 |

证据强度（strong/moderate/weak/**putative**）用线宽编码，putative 自动虚线；
`encoding` + 实际用法自动生成图例，因此**图例—图面—数据三者一致由构造保证**。

## 两项回路证明（本题的两个关键问题）

- **`editability_proof.json`**（`prove_editability.py`）：在副本上真实执行
  改标签 → 再导出 PNG → 像素检查，证明"能打开源文件、改一处、重导出"。
- **`data_driven_proof.json`**（`prove_datadriven.py`）：在副本上真实执行
  改数据值 → 重渲染 → 断言新值出现、旧显示串消失、元素 id 集合不变、更新后的图
  **仍然通过门禁**；同时断言同一规格两次渲染字节一致。这就是"改动数据后图能否
  同步更新"的可验证答案，而不是声明。

两份证明都是非致命的（status 如实记录），失败时不得在结果中声称相应能力。

## 导出与期刊参数

后端探测链：cairosvg → rsvg-convert → inkscape → chromium → matplotlib 回退。

- PNG/TIFF：位图，记录 dpi 并做像素检查（空白图判 error）。
- PDF/EPS：矢量；EPS 回退时设置 `ps.fonttype=42` 以嵌入可缩放字体。
- SVG：交付源文件本身（报告记 `source-is-svg`，不复制不覆盖）。
- 核对端检查 dpi 下限（`--min-dpi`）、最小线宽；字体嵌入与色彩空间（sRGB，
  CMYK 需排版端转换）以明确记录的形式交付，不谎称已完成。

## 快速上手

```bash
SK=/skills/weekly-skill
python $SK/scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --answers /app/work/answers.json --spec /app/work/schematic_spec.json
# 编辑 schematic_spec.json：实体/关系全部来自材料，逐条带逐字证据
python $SK/scripts/run_pipeline.py --spec /app/work/schematic_spec.json \
    --parsed /app/work/parsed --figure-dir /app/work/figure \
    --check-dir /app/work/check --formats png,pdf
python $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/figure/figure.svg --include /app/work/figure/figure.png
```

自测：`python $SK/scripts/selfcheck.py`（36 例合成回归：正例通过 + 负例必须全部
检出 + 数据更新重绘回归 + 环状流程层级展开 + 编辑模式），退出码 0 为全绿。

## 依赖

- Python 3.8+，**仅需标准库**即可完成 解析/渲染/核对/内容映射。
- 导出为可选增强：cairosvg / rsvg-convert / inkscape / chromium 任一；
  全部缺失时 matplotlib（含 Pillow）回退，结果如实记录。
- PDF 文本：pdftotext → PyMuPDF → pypdf 顺序探测。

## 适用范围与限制

- 适用：实验流程、方法管线、系统结构、概念框架类示意图；含包含、并列、上下游、
  因果、时序、反馈六类关系；支持多面板（分 spec 渲染）与外部 SVG 保源编辑。
- 不适用：需要精确坐标的定量图表（应使用绘图库直接画数据图）、显微图像、
  需要 CMYK 分色的最终印刷件。
- 不生成材料之外的实体、关系、数值或单位；不通过门禁的图稿一律标 `partial`
  并列出剩余 errors；不含任何预制答案。

## 文件结构

```
SKILL.md                      触发条件与标准流程（评测平台读取此文件）
scripts/                      14 个纯标准库脚本（见 SKILL.md 文件清单）
docs/drawing_spec.md          绘图规范：分型、关系语义表、编码、导出与期刊参数
docs/failure_analysis.md      失败模式 → 对策 → 回归题集映射
templates/schematic_spec.json 规格骨架（含逐字证据写法示例）
templates/edits.json          编辑操作骨架
templates/checklist.md        交稿自查清单
examples/minimal_example.md   最小调用示例（合成数据，非正式案例结果）
```
