# Motive session HDF5 layout 

One file **per session**: `<animal>_<date>_motive.h5`
(e.g. `eb08_20260425_motive.h5`, in `paths["data_processed_motive"]`).

Built by `notebooks/preprocess_motive.py` in two passes:

| pass | function | what it writes |
|---|---|---|
| 1 | `motive.write_session_file` | `/<sub>/raw/*` datasets, empty `/<sub>/processed/*` skeleton, all attributes |
| 2 | `motive.process_session_file` | fills `/<sub>/processed/*` (interpolation + Euler angles) |

`N` below = number of frames in that subsession (e.g. 295423). All arrays within a
subsession share the same `N`; different subsessions have different `N`.

---

## Tree

```
eb08_20260425_motive.h5
│
├── @ROOT ATTRS ......................... Sessions google-sheet row + derived
│
├── eb08_20260425_1/ .................... one group per subsession = Motive "Take Name"
│   ├── @SUBSESSION ATTRS ............... CSV self-meta + SubSessions sheet row + frame-duration stats
│   │
│   ├── raw/ ............................ verbatim parse of the Motive CSV, never modified
│   │   ├── frame ....................... (N,) int64
│   │   ├── time_s ...................... (N,) float64
│   │   ├── rigid_bodies/
│   │   │   └── rat/ .................... one group per rigid body (name from CSV)
│   │   │       ├── rot_x ............... (N,) float64  ┐
│   │   │       ├── rot_y ............... (N,) float64  │ quaternion, scalar-LAST
│   │   │       ├── rot_z ............... (N,) float64  │ (x, y, z, w)
│   │   │       ├── rot_w ............... (N,) float64  ┘
│   │   │       ├── pos_x ............... (N,) float64
│   │   │       ├── pos_y ............... (N,) float64  (height)
│   │   │       └── pos_z ............... (N,) float64
│   │   └── markers/
│   │       ├── rat_1/ .................. one group per marker, "<parentbody>_<num>"
│   │       │   ├── pos_x ............... (N,) float64
│   │       │   ├── pos_y ............... (N,) float64
│   │       │   └── pos_z ............... (N,) float64
│   │       ├── rat_2/  ...  (same 3 datasets)
│   │       └── ...
│   │
│   └── processed/ ...................... same layout as raw + 3 derived angle datasets
│       ├── frame ....................... (N,) int64   @LostFramesPct @Interpolation
│       ├── time_s ...................... (N,) float64 @LostFramesPct @Interpolation
│       ├── rigid_bodies/
│       │   └── rat/ .................... 10 datasets (raw's 7 + roll/pitch/yaw)
│       │       ├── rot_x ............... (N,) float64  ┐
│       │       ├── rot_y ............... (N,) float64  │ quaternion, scalar-LAST
│       │       ├── rot_z ............... (N,) float64  │ (x, y, z, w)
│       │       ├── rot_w ............... (N,) float64  ┘
│       │       ├── pos_x ............... (N,) float64
│       │       ├── pos_y ............... (N,) float64  (height)
│       │       ├── pos_z ............... (N,) float64
│       │       ├── roll ................ (N,) float64  ┐ derived from the
│       │       ├── pitch ............... (N,) float64  │ SLERP-filled quat,
│       │       └── yaw ................. (N,) float64  ┘ 'zxy' intrinsic, degrees
│       └── markers/
│           ├── rat_1/ .................. same 3 datasets as raw
│           │   ├── pos_x ............... (N,) float64
│           │   ├── pos_y ............... (N,) float64
│           │   └── pos_z ............... (N,) float64
│           ├── rat_2/  ...  (same 3 datasets)
│           └── ...
│
├── eb08_20260425_2/ .................... same structure
├── ...
└── eb08_20260425_7/
```

---

## Attributes

### Root (`f.attrs`) — from the `Sessions` sheet + session name

| attr | dtype | example | source |
|---|---|---|---|
| `Animal` | str | `'eb08'` | derived from session string |
| `RecDate` | str | `'20260425'` | derived from session string |
| `Experiment` | str | `'open_field_remapping'` | sheet |
| `Condition` | str | `'foraging'` | sheet |
| `ConditionDetails` | str | `'pellet_rate_s=45'` | sheet |
| `Ephys` | str | `'neuropixel2.0_hpc'` | sheet |
| `TTL` | str | `'continuous'` | sheet |
| `Comments` | str | `''` (NaN → `''`) | sheet |

### Subsession group (`f['<sub>'].attrs`)

Three sources merged into one flat namespace:

**a) Motive CSV self-meta** (`get_meta`, always written — strings, straight from the CSV header):

`Format Version` `Take Name` `Take Notes` `Capture Frame Rate` `Export Frame Rate`
`Capture Start Time` `Capture Start Frame` `Total Frames in Take` `Total Exported Frames`
`Rotation Type` `Length Units` `Coordinate Space`

plus two floats computed from the last timestamp: `Duration_s`, `Duration_m`.

> ⚠️ The Motive-derived numeric fields are **strings** (`'120.000000'`, `'295423'`) —
> cast them before use. Only `Duration_s` / `Duration_m` are real float64.

**b) `SubSessions` sheet row** (best-effort; a missing/broken row is reported and skipped,
everything else still gets written — re-run `motive.update_sheet_attrs` after fixing the sheet):

| attr | dtype | example |
|---|---|---|
| `Task` | str | `'sleep_1'` |
| `LEDcsv` | str | `'DC'` |
| `LEDavi` | str | `'DC'` |
| `Exposure` | int64 | `3000` |
| `Threshold` | int64 | `120` |
| `Comments` | str | `''` |
| `RigidBodies` | vlen-str array | `array(['rat'], dtype=object)` |

**c) Written by `process_session_file`** (pass 2), from real consecutive measured frames:

| attr | dtype | example |
|---|---|---|
| `MinFrameDuration_s` | float64 | `0.008333` |
| `MaxFrameDuration_s` | float64 | `0.008334` |

### Every `processed/` dataset

| attr | dtype | meaning |
|---|---|---|
| `LostFramesPct` | float64 | % of frames that were NaN **in raw**, i.e. before interpolation |
| `Interpolation` | str | `'None'` (no NaNs → copied verbatim) / `'cubic'` (positions) / `'slerp'` (quaternions) / `'linear'` (frame, time_s) |
| `RemainingNaNPct` | float64 | % **still** NaN after interpolation. Always written; `0.0` means the fill succeeded |

Read the three together — that's the point:

| `LostFramesPct` | `RemainingNaNPct` | means |
|---|---|---|
| `0.0` | `0.0` | raw was already clean; `Interpolation` reads `'None'` |
| `> 0` | `0.0` | every gap was short enough and interior — fully repaired |
| `> 0` | `> 0`, less than lost | partially repaired; some gaps exceeded `max_gap_frames` or sat at an edge |
| `> 0` | `== lost` | **nothing was filled** despite `Interpolation` naming a method |

That last row is the case the attribute exists for: `Interpolation: 'cubic'` records what was
*attempted*, not what succeeded, so before `RemainingNaNPct` a total failure was indistinguishable
from a clean fill. Integer arrays (`frame`) can't hold NaN and always report `0.0`.

`raw/` datasets carry **no** attributes.

> ⚠️ `RemainingNaNPct` is written by `process_session_file`. Files processed before
> 2026-07-31 lack it until reprocessed — `eb08_20260425_motive.h5` has been updated.

---

## Conventions worth remembering

- **Every leaf is its own 1-D `(N,)` dataset**, in `raw/` and `processed/` alike — there are
  no 2-D arrays, no compound dtypes, and no DataFrames stored in the file. `pos_x/y/z` are
  three independent datasets, not one `(N, 3)` block. A DataFrame only ever appears at *read*
  time, when `Session.get_rigid_body` / `get_marker` stack the datasets into columns.
- **Quaternion order is scalar-last**: `(rot_x, rot_y, rot_z, rot_w)` — what
  `scipy.spatial.transform.Rotation.from_quat` expects.
- **Euler convention**: `'zxy'` intrinsic, degrees → `roll, pitch, yaw`. Computed from the
  *SLERP-filled* quaternion, so angles stay continuous across short gaps.
- **Interpolation gaps**: only *interior* NaN runs ≤ `max_gap_frames` (default 12, ~0.1 s @ 120 Hz)
  are filled. Leading/trailing gaps and over-long runs stay NaN in `processed/` too —
  check `RemainingNaNPct` rather than assuming `processed/` is gap-free.
- **Zero-norm quaternions** (Motive's "tracking lost" signal, all 4 channels exactly 0) are
  treated as missing during processing; `raw/` keeps them as literal zeros.
- **`raw/` is immutable.** Re-running `process_session_file` overwrites `processed/` only.
- The four `rot_*` datasets of a body share one `valid` mask, so they always report the
  same `LostFramesPct` — a pose is valid only if all four components are present.
- `Comments` appears twice — once at root (session-level) and once per subsession.
- Subsessions are *not* sorted in HDF5 iteration order; `motive.Session.subsessions` sorts
  them by trailing index.
- No smoothing is applied anywhere in this file — that's a separate, on-demand step.

---

## Reading it

```python
from evabox import motive

with motive.Session(path) as s:
    s.attrs  # root attrs dict
    s.subsessions  # ['eb08_20260425_1', ..._2, ...] index-sorted
    s.sub_attrs("eb08_20260425_1")  # subsession attrs dict
    s.rigid_bodies("eb08_20260425_1")  # ['rat']
    s.markers("eb08_20260425_1")  # ['rat_1', 'rat_2', ...]

    rb = s.get_rigid_body(
        "eb08_20260425_1", "rat"
    )  # DataFrame: pos/rot/roll/pitch/yaw + time_s
    mk = s.get_marker("eb08_20260425_1", "rat_1")  # DataFrame: pos_x/y/z + time_s
    rat = s.get_rat("eb08_20260425_1")  # dict: pos, time_s, roll/pitch/yaw, nan_mask

    raw_rb = s.get_rigid_body("eb08_20260425_1", "rat", kind="raw")  # pre-interpolation
```
