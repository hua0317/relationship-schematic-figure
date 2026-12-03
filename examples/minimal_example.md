# 最小调用示例（示意输出，非正式案例结果）

本例说明从材料到交付的完整最小闭环。数据为合成夹具，仅用于演示调用方式。

## 材料（`/input/protocol.md` 节选）

```
The sample preparation workflow consists of a front-end phase and an
analysis phase. In the front-end phase, samples are received and logged.
Sample receipt is followed by extraction with buffer B. Extraction then
leads to purification on a spin column. Purification is followed by
quantification; the yield was 42 ng per sample. In the analysis phase,
quantified libraries are loaded onto the instrument. Instrument loading
results in a raw signal file. If the QC report fails, the quantification
step is repeated before continuing.
```

## 规格（`/app/work/schematic_spec.json`，节选）

```json
{
  "title": "Sample prep workflow",
  "canvas": {"width": 1100, "direction": "LR",
             "font_family": "Arial, Helvetica, sans-serif"},
  "groups": [
    {"id": "front-end", "label": "Front-end phase", "kind": "phase"},
    {"id": "analysis", "label": "Analysis phase", "kind": "phase"}
  ],
  "entities": [
    {"id": "receipt", "label": "Sample receipt", "type": "stage",
     "group": "front-end",
     "evidence": {"source_file": "protocol.md", "locator": "p1",
                  "quote": "samples are received and logged"}},
    {"id": "extraction", "label": "Extraction", "type": "step",
     "group": "front-end", "sublabel": "buffer B",
     "evidence": {"source_file": "protocol.md", "locator": "p1",
                  "quote": "extraction with buffer B"}},
    {"id": "quantification", "label": "Quantification", "type": "step",
     "group": "front-end", "data": {"value": "42", "metric": "yield"},
     "unit": "ng",
     "evidence": {"source_file": "protocol.md", "locator": "p1",
                  "quote": "the yield was 42 ng per sample"}},
    {"id": "qc", "label": "QC status", "type": "concept",
     "evidence": {"source_file": "protocol.md", "locator": "p1",
                  "quote": "If the QC report fails"}}
  ],
  "relations": [
    {"id": "r1", "source": "receipt", "target": "extraction",
     "type": "sequence", "strength": "strong",
     "evidence": {"source_file": "protocol.md", "locator": "p1",
                  "quote": "Sample receipt is followed by extraction"}},
    {"id": "r7", "source": "qc", "target": "quantification",
     "type": "sequence", "feedback": true, "label": "QC fail: repeat",
     "strength": "moderate",
     "evidence": {"source_file": "protocol.md", "locator": "p1",
                  "quote": "the quantification step is repeated"}}
  ],
  "encoding": {"node_fill": {"categorical": {"front-end": "#DCE9F7",
                                             "analysis": "#E4F2E1"}}}
}
```

要点：`quote` 逐字复制；数值 `42` 与单位 `ng` 都直接来自材料；反馈通过
`"feedback": true` 声明，渲染为回弧，不参与层级排序。

## 三步命令

```bash
SK=/skills/weekly-skill
python $SK/scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --answers /app/work/answers.json --spec /app/work/schematic_spec.json
# （编辑 schematic_spec.json：实体/关系来自材料，全部带逐字证据）
python $SK/scripts/run_pipeline.py --spec /app/work/schematic_spec.json \
    --parsed /app/work/parsed --figure-dir /app/work/figure \
    --check-dir /app/work/check --formats png,pdf
python $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/figure/figure.svg \
    --include /app/work/figure/figure.png \
    --include /app/work/figure/figure.pdf \
    --include /app/work/schematic_spec.json \
    --include /app/work/content_map.json \
    --include /app/work/check/check_report.json \
    --include /app/work/figure/export_report.json \
    --include /app/work/figure/editability_proof.json \
    --include /app/work/figure/data_driven_proof.json
```

## 一次成功运行的输出

```
[extract] case=…-001 mode=generate materials=3 fulltexts=1 data=0 editable=0
[pipeline] build rc=0 [build] nodes=8 edges=7 groups=2 legend=11 (warnings=0)
[pipeline] export rc=0 [export] png: OK / pdf: OK
[pipeline] check rc=0 [check] status=pass errors=0 warnings=3
[pipeline] content_map rc=0 [cmap] elements=15
[pipeline] editability_proof rc=0 [editproof] status=proven
[pipeline] datadriven_proof rc=0 [datadriven] status=proven
[pipeline] done: gate=pass errors=0 warnings=3
[result] case_id=… status=success fields=… -> /app/output/result.json
```

## 数据变了会怎样

把 `"value": "42"` 改成 `"42.00"`（同一数值、不同显示串）或改成材料里的另一个
数，重跑 `run_pipeline.py`：

- 图面该节点第三行同步变为 `42.00 ng`；
- 其他元素的 id 与样式不变（`data_driven_proof.json` 的
  `structure preserved` 断言）；
- 门禁重新核对新数值仍能在材料中溯源。

这条链路就是本题"改动数据后图能否同步更新"的可验证答案，而不是一句声明。

## 常见拦截示例

| 改动 | 门禁反应 |
|---|---|
| `quote` 写成 `"samples were received"`（材料里没有） | `evidence` error：quote not found verbatim |
| `"unit": "µg"`（材料只写 ng） | `numbers` error：unit not found in source |
| `type: "correlates_with"`（词表外） | `schema` error：invalid type |
| `contains` 指向组 `front-end`，但实体 `group` 写成 `analysis` | `groups` error：contains 与 entity group 矛盾 |
