# Pipe comparison: Model vs EdgeWise19 vs EdgeWise26

Compares pipes extracted from point clouds (EdgeWise) against a finished Revit
model. For every pipe in the **Model** group it reports whether **EdgeWise19**
and **EdgeWise26** found a pipe in the same place, how long that pipe is,
whether the two lengths agree, and what the two runs missed or invented.

Runs as a pyRevit button or as a Dynamo Python node. Same engine behind both.

Sibling of [`../matcher`](../matcher/README.md): that tool reconciles the P&ID
component list against the Revit model by tag and size, this one reconciles
pipe runs against the point-cloud extractions by location and length.

```
pipe_matcher/
├── PipeCompare.extension/                 pyRevit extension
│   ├── lib/pipe_compare/                  the engine (shared by both hosts)
│   │   ├── config.py                      ← all tolerances and group names
│   │   ├── collect.py                     reads pipes from Revit + links
│   │   ├── grouping.py                    works out which pipe is in which group
│   │   ├── matching.py                    the geometric comparison
│   │   ├── report.py                      tables, CSV, summary text
│   │   ├── runner.py                      run(doc) -> everything
│   │   └── vectors.py / units.py / model.py
│   └── PipeCompare.tab/QA.panel/Compare Pipes.pushbutton/script.py
├── dynamo/PipeCompare_DynamoNode.py       Dynamo node that uses lib/
├── dist/PipeCompare_Dynamo_standalone.py  single-file Dynamo node, no install
└── tools/bundle_dynamo.py                 regenerates the standalone file
```

---

## Install

### pyRevit (recommended)

1. Copy the whole `PipeCompare.extension` folder to your pyRevit extensions
   directory, e.g. `%APPDATA%\pyRevit\Extensions\PipeCompare.extension`, or add
   this repo folder under *pyRevit → Settings → Custom Extension Directories*.
2. Reload pyRevit. A **PipeCompare** tab appears with a **Compare Pipes** button.
3. Open the model that has all three pipe groups in it (or the host model with
   the EdgeWise files linked in) and press the button.

Shift-click the button to set the group source and the two main tolerances for
a single run without editing any file.

### Dynamo

Easiest: open `dist/PipeCompare_Dynamo_standalone.py`, copy everything, paste
it into a **Python Script** node, and set the node to **5 inputs**:

| Input | Meaning | Typical |
|---|---|---|
| IN[0] | group source | `auto` |
| IN[1] | axis tolerance, mm | `150` |
| IN[2] | length tolerance, mm | `50` |
| IN[3] | write CSV | `true` |
| IN[4] | run | `true` |

The node outputs a Dictionary. Pull values out with *Dictionary.ValueAtKey*:
`summary_text`, `summary_headers`, `summary_rows`, `detail_headers`,
`detail_rows`, `extra_headers`, `extra_rows`, `log`, `csv_files`,
`not_found_ids`, `length_mismatch_ids`, `fragmented_ids`,
`not_found_elements`, `length_mismatch_elements`.

The two `*_elements` keys hand back real Dynamo elements, so you can feed them
straight into *Element.OverrideColorInView* and colour the misses red.

Alternative: use `dynamo/PipeCompare_DynamoNode.py` instead and wire the path
of `PipeCompare.extension\lib` into `IN[0]` (6 inputs, the rest shift by one).
That version imports the library instead of embedding it, so edits to
`config.py` take effect without re-pasting. After editing the library, run
`python tools/bundle_dynamo.py` to refresh the standalone file.

Works in both the IronPython 2.7 and the CPython3 Dynamo engines.

---

## How the three groups are identified

The script does **not** assume where the words `Model`, `EdgeWise19` and
`EdgeWise26` are written. On the first run it scans every plausible carrier -
workset, piping system type, system name, system classification, design
option, link name, phase, comments, mark, type name, family name, level - and
uses whichever one best separates the three names. The log tells you what it
picked:

```
Group source requested : auto
Group source used      : workset
  EdgeWise19     5 pipes
  EdgeWise26     3 pipes
  Model          4 pipes
```

Matching is forgiving: case, spaces, underscores, dashes and dots are ignored,
so `EDGE_WISE 19`, `EdgeWise-19` and `edgewise19` all land in `EdgeWise19`.
Longer names win over shorter ones, so `EdgeWise26` is never swallowed by
`Model` in a value like `EdgeWise26 Model`.

If a group comes out empty, the log prints the values that *are* present in
each source, so you can see what to use. Then either pin the source in
`config.py`:

```python
GROUP_SOURCE = "workset"              # or system_type, link_name, ...
GROUP_SOURCE = "param:Pipe Source"    # any instance or type parameter by name
```

or add your spelling to the aliases:

```python
GROUP_ALIASES = {
    "Model": ["Model", "Design", "AsDesigned"],
    "EdgeWise19": ["EdgeWise19", "EW19", "Scan19"],
    "EdgeWise26": ["EdgeWise26", "EW26", "Scan26"],
}
```

If the EdgeWise exports are **linked files** rather than worksets, leave
`INCLUDE_LINKS = True` (the default). Link pipes are read through the link's
transform, so they are compared in host coordinates, and the group name comes
from the link name.

---

## What counts as "the same pipe"

A model pipe and an EdgeWise pipe are treated as the same physical run when all
of this holds:

1. **Near parallel** - angle between the axes ≤ `ANGLE_TOL_DEG` (7°).
2. **Close** - perpendicular distance between the axes ≤ `AXIS_OFFSET_TOL_MM`
   (150 mm). This is the knob you will touch most.
3. **Overlapping** - the EdgeWise pipe, projected onto the model pipe's axis,
   overlaps it by at least `OVERLAP_MIN_MM` (50 mm) **and** at least
   `OVERLAP_MIN_RATIO` (25 %) of the shorter of the two pipes.
4. **Same size**, only if you switch `REQUIRE_DIAMETER_MATCH = True`. By
   default the diameter difference is reported but never rejects a match.

Point-cloud extraction habitually chops one modelled run into several
segments, so **a model pipe may match many EdgeWise pipes**. All of them are
kept. Their overlaps are then unioned along the model axis, which gives an
honest coverage figure instead of double counting:

- `Coverage %` ≥ 50 → **FOUND**
- 5 % … 50 % → **PARTIAL**
- below 5 %, or nothing matched → **NOT_FOUND**

`Found Length` is the sum of the true lengths of the matched segments, which is
what gets compared against the model length. A difference up to
`max(LENGTH_TOL_MM, LENGTH_TOL_RATIO × model length)` (50 mm or 2 %) counts as
**EQUAL**, otherwise **SHORTER** / **LONGER**.

Matching is not brute force: pipes are put in a uniform grid hash first
(`GRID_CELL_FT`), so only pipes in neighbouring cells are tested. Tens of
thousands of pipes stay workable.

---

## Output

Three CSV files next to the `.rvt` (or on the Desktop if the model is not
saved), plus the same tables in the pyRevit output window.

**`*_detail.csv`** - one row per model pipe: id, system, level, type,
diameter, length, both endpoints, then for each EdgeWise group:

| Column | Meaning |
|---|---|
| Status | FOUND / PARTIAL / NOT_FOUND |
| Matched Pipes | how many EdgeWise segments make up this run |
| Found Length | sum of the true lengths of those segments |
| Covered Length | how much of the model pipe they actually cover |
| Coverage % | Covered Length / model length |
| Length Delta, % | Found Length − model length |
| Length Check | EQUAL / SHORTER / LONGER |
| Max Offset | worst perpendicular distance of a matched axis |
| Diameter Delta | best match diameter − model diameter |
| Flags | `FRAGMENTED`, `SHARED`, `DIAMETER`, `CURVED` |
| Matched Ids | the EdgeWise element ids, so you can select them |

`SHARED` means that EdgeWise pipe was also claimed by another model pipe -
usually two short modelled pipes against one long extracted one. Worth an eye,
because the length delta is then counted twice.

**`*_summary.csv`** - one column per EdgeWise group: pipes in the group, how
many model pipes were found / partial / missing, detection rate, how many
lengths are equal / shorter / longer, total matched length, model length
coverage, mean absolute length delta, mean axis offset, fragmented and shared
counts, diameter mismatches, and the extra pipes.

**`*_extra_pipes.csv`** - EdgeWise pipes that matched no model pipe at all,
with their length and midpoint. Either the model is missing something or the
extraction produced noise.

The pyRevit button also prints clickable lists of the problem pipes (missing
from both runs, missing from one, length mismatch, fragmented) and offers to
select any of those sets in the model.

---

## Reconciling the count with a Revit pipe schedule

A Revit schedule counts every element of the Pipes category. This tool compares
the ones that have usable geometry **and** a recognised group name, so the two
numbers can differ. Every run prints the arithmetic:

```
Reconciliation, host model only (compare with a Revit pipe schedule):
     98  pipes in the Pipes category
      2  skipped, no usable geometry
      1  in no recognised group
     95  in group Model
```

Both deductions are listed by element id, in the log and as clickable links
under *Pipes not compared*, so you can go and look at the pipes themselves.

The three reasons a pipe is deducted:

| Reason | What it means | What to do |
|---|---|---|
| `no location curve` | The element has no centre line to compare. Rare, usually a damaged element. | Inspect the id; delete or redraw it. |
| `zero length` | Start and end coincide. | Delete it; Revit keeps these after some edits. |
| `shorter than MIN_PIPE_LENGTH_MM` | Below the sliver floor, 10 mm by default. The reported length tells you how short. | Lower `MIN_PIPE_LENGTH_MM` to include it. |
| in no recognised group | Its group value matched none of the three names - e.g. a pipe left on a `Sprinkler WIP` workset. | Add the value to `GROUP_ALIASES`, or move the pipe. |

Differences that are **not** the tool's doing, worth checking on the schedule
side if the first number still disagrees:

- A schedule obeys the view's **phase filter**, so demolished or future pipes
  may be hidden from it.
- A schedule shows only the **primary design option**; the collector reads
  every option.
- *Itemize every instance* off, or a schedule **filter**, changes the row count
  without changing the element count.
- A schedule with *Include elements in linked files* on counts link pipes too;
  the reconciliation above is host-only and reports link pipes separately.

## Tuning

Everything lives in `PipeCompare.extension/lib/pipe_compare/config.py`, in
millimetres and degrees.

| Symptom | Fix |
|---|---|
| Real pipes report NOT_FOUND | raise `AXIS_OFFSET_TOL_MM` (try 250–400) and `ANGLE_TOL_DEG` |
| Different pipes get paired up | lower `AXIS_OFFSET_TOL_MM`, raise `OVERLAP_MIN_RATIO`, set `REQUIRE_DIAMETER_MATCH = True` |
| Lots of FRAGMENTED rows | normal for point-cloud data; judge by `Coverage %` rather than `Matched Pipes` |
| Too many SHORTER verdicts by a few mm | raise `LENGTH_TOL_MM` / `LENGTH_TOL_RATIO` |
| Riser pipes match the wrong floor | lower `AXIS_OFFSET_TOL_MM`; for vertical pipes this is a horizontal tolerance |
| Slow on a huge model | raise `GRID_CELL_FT` to 20, or compare one group at a time via `COMPARE_GROUPS` |

Report in other units with `OUTPUT_UNIT = "mm" | "m" | "ft" | "in"`; the
internal maths always stays in Revit's decimal feet.

---

## Scope and limits

- Only pipes (`OST_PipeCurves`). Fittings, accessories and insulation are
  ignored. Flex pipes are off by default; switch `INCLUDE_FLEX_PIPES = True`
  to include them, approximated by their chord and flagged `CURVED`.
- The comparison is centre-line based. Two concentric pipes of different
  diameter in the same place are a match with a reported diameter delta, not a
  miss.
- Read-only. No transaction is opened, nothing in the model is modified. The
  only side effect is writing CSV files, and selecting elements if you ask for
  it in pyRevit.
- Lengths come from the pipe's location curve, which is the centre line
  including the stretch inside fittings - the same figure Revit shows in the
  Length parameter.
- Tested against a synthetic model covering exact matches, fragmented matches,
  partial coverage, off-axis rejects and unmatched extras. Revit version
  differences in `ElementId` (`Value` vs `IntegerValue`) and in the units API
  are handled, so it runs on old and new releases alike.
