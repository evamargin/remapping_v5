# Adopt NWB as the canonical data format

Plan agreed 2026-07-31. Reports appended below in date order.

## Context

Eva records Neuropixels 2.0 (Open Ephys) + Motive 3D mocap in rats. Data lived in two hand-rolled
HDF5 schemas built by `evabox` (`*_motive.h5`, `*_spikes.h5`). Mid-refactor of those readers, the
question arose: keep building custom infrastructure, or adopt NWB?

**Decision: adopt NWB.** Reasons in priority order — stop reinventing infrastructure; use existing
tools (pynapple, SpikeInterface, NeuroConv); learn a transferable standard (relevant for a
postdoc); enable collaboration. NWB's `/acquisition` → `/processing` → `/analysis` tiering
independently matches the architecture we had already designed for ourselves, which is a good sign
it is the right shape.

**Posture: trial.** `nwb/` and `derivatives/` are new trees. `raw/` and `processed/` are untouched;
nothing existing moves. Conversion is on demand via a script. If NWB proves itself, it becomes
primary later.

**Scope: new data forward**, `eb08_20260425` as pilot. eb01–eb06 convert only if a specific
analysis needs them — their pipeline parameters were never recorded, so honest provenance cannot be
reconstructed.

**This plan covers the behavior half only.** Ephys, drift analysis, derivatives and pynapple are
deferred; see *Deferred* at the end.

---

## Layout

```
/storage3/eva/data/
  raw/  processed/                         UNCHANGED
  nwb/sub-eb08/
    sub-eb08_ses-20260425_behavior.nwb     canonical, write-once
/storage3/eva/derivatives/                 skeleton only for now
/storage3/eva/results/                     figures
```

DANDI-compatible naming from day one, so `dandi organize` is a no-op later.

### Inside the file

```
/acquisition/                       as Motive exported it — NaNs and zero-quats intact
  Position/rat                      (N,3) SpatialSeries      <- primary analysis signal
  Orientation/rat_quaternion        (N,4) TimeSeries, scalar-last (x,y,z,w), world frame
  PoseEstimation/rat_1..rat_5       (N,3) markers (ndx-pose)
  PoseEstimation/BOF_1..BOF_11      arena markers
/processing/behavior/               our interpolation choices
  Position/rat                      cubic-filled
  Orientation/rat_quaternion        SLERP-filled
  BehavioralTimeSeries/
    rat_roll, rat_pitch, rat_yaw    (N,) degrees, 'zxy' intrinsic
  CompassDirection/head_direction   HDF5 link -> rat_yaw (one dataset, two paths)
/intervals/epochs                   subsessions, with task/block/qc/exclude columns
/general/                           subject, surgery, camera config
/general/source_script              converter version + git sha + config
```

---

## Decisions and their reasons

**Raw vs processed.** `/acquisition` is read-only after the experiment and explicitly covers
tracking. `/processing` is "intermediate analysis necessary before scientific analysis".
Interpolation is *our choice*, not measurement — so it goes in `/processing`, and another user can
ignore it and re-interpolate from `/acquisition`. This is NWB's own rationale, not ours.

**Motive's quaternion is primary data.** Its rigid-body solver uses a stored asset rest-pose that
is not in the CSV, so running Kabsch on the markers yields *an* orientation, not *Motive's*. It
cannot be regenerated and must be stored.

**Euler angles live in `/processing`; speed does not.** The line is *zero free parameters* vs
*parameters still moving*. roll/pitch/yaw are a pure function of the stored quaternion under one
fixed convention, so they can never disagree with it. Speed, heading and wall/centre distance all
carry a smoothing window still being tuned → `derivatives/`.
`evabox.motive.quat_to_euler` is the single owner of the `'zxy'` convention.

**Per-axis datasets, not (N,3) — for the legacy h5.** Measured on the real file: one dataset is
2.15 MB (not "tiny"), opening the file takes 0.31 ms (metadata lookup does not dominate), reading
all three axes from an `(N,3)` is ~5× faster, but reading a *single* column out of a chunked
`(N,3)` is **190× slower**. Since we select single columns constantly, per-axis wins. NWB's own
`SpatialSeries` uses `(N,3)`, which is fine there because we read position as a unit.

**Compression: no.** gzip-4 gives 44% smaller at **21× slower reads**. NWB Inspector only flags
uncompressed datasets above 20 GB; ours is 1.4 GB.

### Timestamps — target is explicit TTL times

Motive's `time_s` is *nominal* — literally `frame_index / 120`. The camera actually runs at
119.9995 Hz.

| | how | error | storage | needs ephys? |
|---|---|---|---|---|
| **A. nominal** (interim) | nominal frame times | 4–13 ms | 17 MB/day | no |
| **B. full timestamps** (target) | every TTL rising edge in seconds | ~0 | 17 MB/day | yes |
| ~~C. measured rate~~ | rejected | 0.085–0.627 ms | 2 scalars | 2 numbers |

13 ms is invisible for place fields (× 0.3 m/s = 4 mm) but is **37° of theta phase** at 8 Hz.

**Why B over C.** Storage was C's only advantage and it is negligible. The decisive argument is
**dropped frames**: a rate model assumes frame *k* is at `start + k/rate`, so one dropped frame
silently shifts everything after it by 8.3 ms, with nothing in the file revealing it. Explicit
timestamps cannot fail that way — and the CSVs already carry `Total Frames in Take` vs
`Total Exported Frames` as separate fields precisely because they can disagree.

Convention: the **rising** edge is the frame timestamp. Pulse width is a constant 3.0000 ms
(std 0.0019 ms = pure 30 kHz quantisation) and is worth keeping as a QC signal.

### How interpolation choices are documented

No custom attributes needed — four schema-legal slots:

| what | where |
|---|---|
| converter version, git sha, config | `/general/source_script` |
| the policy, one sentence | `ProcessingModule.description` (required field) |
| method + `max_gap_frames` per object | `TimeSeries.comments` |
| **which samples** were interpolated | `control` (uint8) + `control_description` |

`control_description = ["measured", "interpolated", "unfilled"]` is a per-sample upgrade on the
legacy `LostFramesPct` / `RemainingNaNPct` attrs — both become derivable (`(control == 2).mean()`)
rather than stored, and it replaces the NaN mask `plot_rat_xz` recomputes from `raw/`.

---

## Measurements behind these decisions

All on `eb08_20260425`, measured 2026-07-31.

```
TTL onsets (whole day)      : 2,147,079
Motive frames (all 7 subs)  : 2,147,079      exact, +0 per subsession
pulse width                 : 3.0000 ms median, std 0.0019 ms

nominal-clock drift         : +7 to +13 ms per subsession
true camera rate            : 119.9994 – 119.9998 Hz

read all 3 axes, 3 separate dsets    10.31 ms
read all 3 axes, one (N,3)            2.03 ms
read ONE axis, separate dset          0.87 ms
read ONE axis from (N,3) chunked    166.78 ms
(N,3) gzip-4                          4.02 MB vs 7.20 MB, but 43.55 ms vs 2.03 ms

compute speed (np.gradient)           5.36 ms   <- cheaper than reading it
read stored speed_m_s                 8.42 ms
compute roll/pitch/yaw              107.79 ms   <- 20x more expensive than reading
read stored roll/pitch/yaw            5.48 ms   (recompute is exact, max diff 0.0)
```

Disk: `/storage3` 89% full, 18 TB free of 146 TB. One session is 3.6 TB, of which
`continuous.dat` is 415 GB. Behavior is 2.7 GB — 0.07% of a session.

---

## Phases

- **Phase 0** — tracking doc + a `nwb` conda env (pynwb, ndx-pose, pynapple, nwbinspector, dandi).
- **Phase 1** — snapshot the sheets to a local cache; write `nwb/metadata/eb08.yaml`.
- **Phase 2** — `evabox/nwb/motive.py` + `convert_behavior.py`. Input is **raw CSV + sheets**; the
  motive h5 is not in this path at all. The converter *replaces* `preprocess_motive.py`.
  `parsing.py` is reused unchanged (it is `# good` and CSV-level), as is the interpolation maths in
  `motive/preprocessing.py`. Only the sink changes.
- **Phase 3** — verify against the existing motive h5.

## Verification plan

- `nwbinspector <file> --config dandi` clean
- `/acquisition` byte-identical to current `raw/`; `/processing` byte-identical to `processed/`
- Euler matches the h5 exactly
- `CompassDirection/head_direction` and `BehavioralTimeSeries/rat_yaw` are the same dataset
- `(control == 2).mean()` reproduces `RemainingNaNPct`
- `nap.load_file()` returns `TsdFrame`/`Tsd`/`IntervalSet`
- the converter runs with the motive h5 absent
- `pytest tests/` green

---

## Cancelled from the previous evabox plan

`A4` (mode=/write_dataset), `A5` (`get_rat`), the notebook reader rewrite — pynapple replaces that
API surface.

**Kept:** `A0/A0b` (`h5.py`, `SessionBase` — still reads legacy files), `A1–A3`
(`get_attr` / `dsets=` / `show_tree`), `B1` (`quat_to_euler` dedup, now the single owner of the
`'zxy'` convention), all of `C` (plots, format-independent).

evabox becomes a **converter + analysis** library rather than a format library.

---

## Deferred — in order

**1. Ephys conversion.** Needs its own design pass: LFP storage (nothing exists yet;
`preprocessed.dat` is deliberately broadband and LFP-preserving), spike/units mapping, Bombcell +
Phy labels as `/units` columns, and the µV conflict (`.h5` uses `BitVoltsUv=0.7629`, Bombcell was
given `gain_to_uV=0.195` — amplitudes differ ~3.9×). Use the **archived June sort**, the only
curated one (32-column `cluster_info.tsv`); the current 2026-07-30 sort has no `cluster_info.tsv`,
so a rebuild would silently write `depth_um`/`shank_id` as zeros.

**2. Re-sorting an existing session.** NWB is write-once — removal in place is not supported.
Because the NWB is a *derived* artifact reproducible from raw + config, the answer is to re-run the
converter and emit a new file (e.g. `_desc-sort2_ecephys.nwb`) rather than edit. This is why the
converter must stay scripted and config-driven. Needs a naming convention before the first re-sort.

**3. Drift → the clock model.** A script that per session (a) asserts TTL count == frame count and
fails loudly on mismatch, (b) records QC metrics (pulse width, nominal-vs-measured drift, implied
true rate), (c) exposes per-subsession rising-edge times so the converter can write explicit
`timestamps`. Then regenerate the behavior NWB with option B.
Caveats: `ttl_fix.ipynb` can inject synthetic pulses, detectable only via a `*_raw.npy` sibling;
TTL lives in the ephys tree, so this runs after ephys preprocessing.

**4. Derivatives ecosystem.** Run an analysis from a `config.yaml`; write `sub-XX/ses-YY.npz` +
`summary.parquet`; stamp git sha + input hash so staleness is detectable. Then migrate the three
current violations out of the motive h5 (`speed_m_s`, `IF_Hz`, `analysis/pitch_sniffing`),
preserving `pitch_sniffing`'s hand-picked rank cuts — irreproducible human input.

**5. Analysis on pynapple.** Port `rate_maps.py` to `nap.compute_tuning_curves`; confirm against
the existing PNGs for the 25 known unit ids. Not a one-day job.

**6. DREDge provenance — a record bug, not a data bug.** The motion applied is the good hand-tuned
one. `deploy_motion.py` writes `motion_info.json` with `"source": "fast_motion_tune ..."`, then
`run_preprocessing.py` cache-hits and rewrites that file from its own config, deleting `source`.
It now claims `preset='dredge'`, `is_rigid=False` for all four shanks — but shanks 1 and 2 ran
rigid. *Fix:* stop `run_preprocessing.py` clobbering `motion_info.json` on a cache hit.

**7. Whether `nwb/` becomes primary**, replacing `raw/` + `processed/`. Also: embedding raw ephys
for publication (415 GB × 41 sessions = 17 TB, so the realistic shared artifact is spikes + LFP +
behavior, raw on request); and a possible `ndx-orientation` extension — the one genuinely missing
piece in the ecosystem, since NWB has no quaternion type anywhere in core or its 30 extensions.

**8. Disk.** 89% full, 18 TB free. ~8 TB sits in redundant `archive/` dirs (20 files >100 GB).
Flagged only — deletion is a manual call.

---

## Known hazards carried over

- ~~**Google Sheets are a live network dependency** with no cache.~~ Fixed 2026-07-31 (Phase 1).
- **`eb08_20260425_spikes.h5` does not exist** at the live path — only under
  `ephys/archive/eb08_20260425_merged_20260630/`.
- **v1.21 CSVs (eb01–eb06) never declare units, rotation type or coordinate space.** Only eb08
  (v1.25 + `_config.json` sidecar) is self-describing.
- **The deployed Motive export config ≠ the repo copy** (`csv_write_rigid_body_markers`,
  `csv_write_quality_stats`). Trust the sidecars.
- ~~**`max_gap_frames` is not stored anywhere**~~ — now a converter parameter recorded in the NWB.
  Still disagrees between v4 (10) and v5 (12) in the legacy path.
- **Motive numeric attrs are strings** (`'120.000000'`, `'295423'`).
- **Arena rigid bodies get meaningless roll/pitch/yaw** and are structurally identical to the
  animal — only the name (`"rat"` substring, hardcoded in three places) tells them apart.
- **`Marker Quality` CSV columns are dropped** by `parse_motive` and reach no output.

---

## Completion report — 2026-07-31

Behavior pilot, Phases 0–3. *(Written retrospectively on 2026-08-10 from the session record, when
the working agreement in `~/.claude/CLAUDE.md` was first applied to this work.)*

### Done

| file | what |
|---|---|
| `evabox/src/evabox/nwb/{__init__,motive}.py` | **new.** The converter. pynwb/ndx-pose are imported *inside* functions, so `evabox` stays usable without the NWB stack. |
| `evabox/src/evabox/utils.py` | `cache_tab`, `tab_cache_path`; `load_tab(refresh=…)` snapshots to `data/meta/cache/` and falls back offline |
| `remapping_v5/nwb/convert_behavior.py` | **new.** Driver: `conda run -n nwb python convert_behavior.py eb08 20260425` |
| `remapping_v5/nwb/metadata/eb08.yaml` | **new.** Per-animal static facts |
| `evabox/tests/test_utils.py` | **new**, 9 tests for the sheet cache |
| `evabox/tests/nwb/test_motive_nwb.py` | **new**, 11 tests |
| conda env `nwb` | pynwb 4.1.0, ndx-pose 0.3.0, pynapple 0.11.3, nwbinspector 0.7.2, dandi 0.76.8, evabox `-e` |

Built `data/nwb/sub-eb08/sub-eb08_ses-20260425_behavior.nwb` (1.27 GB) from raw CSV only.

Verification, run against `eb08_20260425` — matched the plan's predictions:

| check | result |
|---|---|
| `/acquisition` vs `raw/` — position + quaternion, all 3 bodies | **byte-identical** |
| `/processing` vs `processed/` — cubic + SLERP filled | **byte-identical** |
| Euler roll/pitch/yaw, markers | **byte-identical** |
| `CompassDirection/rat_yaw` | on-disk `SoftLink` → `BehavioralTimeSeries/rat_yaw` |
| `(control == 2).mean()` vs `RemainingNaNPct` | both 0.0000% (session is clean) |
| timestamps | 2,147,079, strictly monotonic |
| `nap.load_file()` | 49 objects; `pos.restrict(epochs[1])` → **268,684** frames = h5 subsession 2 |
| converter reads the motive h5 | never — raw CSV only |
| `pytest tests/` | **77 passed** |

`nwbinspector --config dandi`: 33 findings, **1 CRITICAL** (`check_subject_age` — no DOB anywhere
in `data/meta`; left null rather than guessed), plus `check_institution` and
`check_experimenter_exists` from null placeholders. The other 30 were expected:
21 × `check_regular_timestamps` and 9 × `check_small_dataset_compression` (deliberate).

### Deviations

**1. Explicit timestamps instead of `starting_time` + `rate`.** The plan said A meant two scalars.
It cannot: `starting_time`+`rate` cannot express the 152–521 s gaps between takes, so it would have
forced 7 series per body now and a structural migration when TTL landed. Wrote explicit
nominal-derived timestamps instead — one continuous series per body plus `/intervals/epochs`, which
is the shape pynapple wants and makes the later TTL switch a pure array swap. **The plan's option-A
row is corrected above.** Cost: 17 MB, already established as negligible.

**2. `confidence` written as all-NaN on every PoseEstimationSeries.** Not cosmetic — forced by a
trap: omitting it produces only a `MissingRequiredBuildWarning` at write time and the file writes
successfully, but reading it back fails hard with
`ConstructError: __init__: missing argument 'confidence'`. Motive's export carries no per-marker
quality column here (verified: 22 data columns = 7 rigid-body + 15 marker, all Position/Rotation,
despite `csv_write_quality_stats: true` in the sidecar). **Always read a freshly written NWB back
before trusting it.**

### What should be done next

1. Fill subject DOB, lab, institution, experimenter — **blocks 2**, and blocks any DANDI upload.
2. Re-run `nwbinspector` to confirm CRITICAL clears — blocked by 1.
3. Human review of the converter and `eb08.yaml` arena notes (written from measured marker
   geometry, not from Eva's records).
4. The drift/TTL script (deferred item 3) — self-contained, no new design decisions.

---

## Completion report — 2026-08-03

Spreadsheet reorganisation, session-level exclusion, and the TTL sync module.
*(Also written retrospectively on 2026-08-10.)*

### Done

**Spreadsheet consolidated** from one per animal into one spreadsheet, six tabs (`TableRules`,
`Animals`, `Surgeries`, `Sessions`, `SubSessions`, `Stimulation`), `Animal` as the join key. Six
animals migrated. `meta.yaml` now has a top-level `url` + `tabs`; the old per-animal shape raises a
clear error rather than a `KeyError`.

A prediction the work disproved: I had claimed the live sheets were drifting. **They were not** —
eb02 and eb08 were column-identical across all three tabs. The drift was in the pre-Sheets `.xlsx`
era (eb01 had 25 different columns, eb03 nine extra MFB ones). Consolidating removes the
*possibility* rather than repairing damage, and was cheapest while only two animals were on the
system. The argument stands; the premise I gave for it did not.

| file | what |
|---|---|
| `evabox/src/evabox/utils.py` | `load_tab` keeps its signature, slices on `Animal`; one cache file per tab; `task_label()` rejoins `Task`+`Block` |
| `evabox/src/evabox/motive/parsing.py` | `SESSION_COLS`/`SUBSESSION_COLS` updated; `Task` written as the composite label |
| `evabox/src/evabox/ephys/periods.py` | period names from `Task`+`Block` |
| `evabox/src/evabox/ephys/preprocessing.py` | subsession attrs gain `Block`, `QC`, `Exclude` |
| `evabox/src/evabox/nwb/motive.py` | `metadata_from_sheet` reads the `Animals` tab; `check_sheet_coverage`; `_session_flags`; epochs gain `task`/`block`/`qc`/`exclude`/`session_qc`/`session_exclude` |
| `evabox/src/evabox/ephys/sync.py` | **new.** TTL validation + true frame times |
| `evabox/tests/ephys/test_sync.py` | **new**, 12 tests |
| `remapping_v5/notebooks/preprocess_ephys.py`, `playground/ttl_fix.ipynb` | tab rename `Surgery` → `Surgeries` |

Backward compatibility verified: `task_label()` reconstructs
`['sleep_1','BOF_1','sleep_2','COF_2','sleep_3','BOF_3','sleep_4']`, **exactly** matching the
`@Task` attrs in the pre-existing `eb08_20260425_spikes.h5`.

Metadata blockers resolved by the new `Animals` tab — `nwbinspector` now reports **no CRITICAL
findings**, down to 30 (21 `check_regular_timestamps`, 9 compression), both expected.

Second session converted: `sub-eb08_ses-20260427_behavior.nwb` (0.93 GB), the `noise`-flagged one.
28 interpolated frames out of 1.54 M, so `control == interpolated` is now exercised on real data.

TTL sync module output on `eb08_20260425`:

```
onsets 2,147,079 in 7 bursts   pulse width 3.0000 ms (std 0.0019)
 sub     n_ttl  n_frames  diff      dur_s     true_Hz  drift_ms
   1   295,423   295,423    +0   2461.857   119.99965      7.10
   7   336,712   336,712    +0   2805.938   119.99943     13.30
OK — TTL count matches frame count in every subsession
```

`frame_times()` refuses to return timestamps if any count disagrees, and flags hand-repaired trains
via the `*_raw.npy` sibling.

### Deviations

**A bug the pilot session hid.** `eb08_20260425` has zero dropped frames, so its interpolator never
ran. `eb08_20260427` crashed on the first try: the interpolation axis restarted at 0 for each take,
so on the concatenated session it was not strictly increasing and `CubicSpline` rejected it. Fixed
by filling **per take, then concatenating** (`_collect_filled`) — also the more correct behaviour,
since `_fillable` counts gaps in samples and would otherwise bridge the minutes of untracked setup
between takes, inventing a trajectory for a rat being carried between arenas.
**Lesson: one clean session is not a test.**

**Session-level exclusion added mid-flight.** `qc`/`exclude` alone could not distinguish "this block
was bad" from "this block was fine, the session was dropped". Added `session_qc`/`session_exclude`
as epoch columns. On `eb08_20260427`: 3 blocks good on their own, 0 usable once the session flag is
honoured.

**An open question the TTL work surfaced, not yet decided.** `session_info.csv` shows
`start_sample[i+1] == end_sample[i]` exactly — the merged `.dat` is a pure concatenation with setup
time removed. So the wall-clock and TTL timelines differ substantially:

| | wall clock (currently written) | TTL merged (what spikes use) |
|---|---|---|
| within-block durations | identical | identical |
| gaps between blocks | 2 046 s total (152–521 s each) | 78 s total (9–25 s each) |
| BOF_1 starts at | 2 983 s | 2 480 s |

Neither is wrong; they answer different questions. The merged timeline is required for
spike-behaviour alignment, but on it "time between blocks" is meaningless. **This blocks the option
A → B switch and needs a decision.**

### What should be done next

1. **Decide the timeline question above.** Recommendation: switch to TTL merged (alignment is the
   point) and add a `wall_start_s` epoch column so real elapsed time stays recoverable.
   **Blocks 2.**
2. Wire `frame_times()` into `build_behavior_nwb` and regenerate both sessions with option B.
   Blocked by 1. After this, `check_regular_timestamps` should stop firing.
3. Ephys conversion (deferred item 1) — its own design pass.
4. Derivatives scaffolding (deferred item 4) — independent of 1–3.

---

## Completion report — 2026-08-10

Applying the working agreement (`~/.claude/CLAUDE.md`) retroactively to the above.

### Done

- **Deployed the agreement.** `/storage3/eva/code/claude/CLAUDE.md` → `~/.claude/CLAUDE.md`; it
  had never been copied to this machine, which is why the conventions were not being followed.
- **Relocated this plan** from `docs/nwb_migration.md` to `docs/plans/20260731_nwb_migration.md`,
  and restructured it into plan + dated completion reports.
- **Made the untrusted test trustworthy.** `test_gaps_are_never_filled_across_a_take_boundary`
  guards the 2026-08-03 interpolation bug but had never been shown to fail against it. Reverted
  `_collect_filled` to the buggy concatenate-then-fill in two variants and confirmed both failures:

  | reverted variant | failure |
  |---|---|
  | original (per-take axis, concatenated) | `ValueError: x must be strictly increasing sequence` |
  | monotonic axis, still concatenated | `assert np.isnan(data[97:103]).all()` — the boundary was bridged |

  Restored and verified byte-identical to the backup. This matters because the crash masks the
  subtler bug: with a monotonic axis it would have silently invented a trajectory across the
  take boundary.
- Test suite: **106 passed, 16 skipped**. The skips are `tests/ephys/test_structure.py`, added
  during the week and skipping because `spikesorting/structure.py` is absent from this checkout —
  not a regression from this work.

### Deviations

None — this was bookkeeping, no behaviour changed.

### What should be done next

1. The timeline decision from the 2026-08-03 report — still the blocker.
2. `evabox` has uncommitted work; see *Record*.

---

## Record

**Outputs**

| what | where |
|---|---|
| converted files | `/storage3/eva/data/nwb/sub-eb08/sub-eb08_ses-{20260425,20260427}_behavior.nwb` |
| sheet snapshots | `/storage3/eva/data/meta/cache/{Animals,Surgeries,Sessions,SubSessions,Stimulation}.csv` |
| converter | `evabox/src/evabox/nwb/motive.py`; driver `remapping_v5/nwb/convert_behavior.py` |
| TTL sync | `evabox/src/evabox/ephys/sync.py` |
| per-animal config | `remapping_v5/nwb/metadata/eb08.yaml` |
| the spreadsheet | one published sheet, gids in `/storage3/eva/data/meta/meta.yaml`; `TableRules` tab holds the column contract |

**How to re-run**

```bash
conda run -n nwb python remapping_v5/nwb/convert_behavior.py eb08 20260425 --overwrite
cd evabox && python -m pytest tests/ -q          # base env; no pynwb needed
```

**Uncommitted as of 2026-08-10.** Two separate git repos are involved:
`/storage3/eva/code/evabox` and `/storage3/eva/code/remapping/remapping_v5` (branch `main`).
`/storage3/eva/code/remapping` itself is not a repo — the versioned unit is `remapping_v5`.

`evabox`:

```
 M pyproject.toml
 M src/evabox/ephys/{__init__,periods,preprocessing,tools}.py
 M src/evabox/motive/{__init__,parsing,preprocessing}.py
 M src/evabox/sorting/{checkpoints,ks4_runner}.py
 M src/evabox/utils.py
 D src/evabox/io.py                    (dissolved into h5.py + utils.py)
 M tests/ephys/{test_bit_volts,test_build_session_file,test_session_reader,test_tools_waveforms}.py
 M tests/motive/{test_parsing,test_preprocessing}.py
?? src/evabox/h5.py                      new
?? src/evabox/nwb/                       new
?? src/evabox/ephys/sync.py              new
?? tests/{test_h5,test_utils}.py         new
?? tests/nwb/, tests/ephys/test_sync.py  new
```

`remapping_v5`:

```
 M notebooks/preprocess_ephys.py        Surgery -> Surgeries tab rename
 M playground/ttl_fix.ipynb             same rename
 M playground/{hdf5,read_motive_h5}.ipynb
?? docs/                                incl. this plan and motive_h5_layout.md
?? nwb/                                 converter driver + metadata/eb08.yaml
?? notebooks/Interactive-1.ipynb
```

Note `docs/` is untracked wholesale, so `motive_h5_layout.md` — written 2026-07-30 and still the
reference for the legacy format — has never been committed either.

Nothing committed; per the agreement, that waits to be asked for.
