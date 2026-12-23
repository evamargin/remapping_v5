# Inbox: remapping

Old useful code, whole files, unchanged. Nothing imports from here.

- **Where:** paths are relative to this inbox: `old_versions/` holds the whole old versions v1 to v4 (not in git); `../` is this repo (v5). The 12-21 copies of the named files were identical to these and were removed 12-23.
- **In or out:** a file is in when it holds a calculation or a figure that no other file here has. Of near copies, the newest.
- **Runs today:** tried on 12-21 on this machine (gpu), in a separate copy, without writing to any data folder. "Loads" = imports work, nothing more.
- `R1` to `R3` = rows of `claude/docs/plans/20261221_module_list.md`.

**On gpu, no session script runs as it is:** the paths start with `/storage3`, which exists only on gamma.

## Named files

| file | useful in it | runs today | similar to |
|---|---|---|---|
| `../notebooks/rate_maps.py` | R1: `compute_binned`, `compute_kde`. R3: `save_binned_plots`, `save_kde_plots`. B5: `speed_xz` | `compute_binned` yes: finds a made-up place cell. Whole session: needs the spike file, which I found only for eb02 07-17 | v5 `playground/rate_maps.ipynb`, its first version |
| `../notebooks/state_rate_maps.py` | R1: `compute_rate_map`, `compute_kde_rate_map`. R2: `state_masks`, `load_pitch_sniffing_cuts`. R3: `save_state_pair`, `save_state_pair_kde` | `compute_rate_map` yes: same place and rate as `compute_binned`. Whole session: also needs the cuts, saved only for eb08 04-25 (of the three HDF5 files present) | v5 `notebooks/Interactive-1.ipynb`, same functions |
| `../playground/pitch_states.ipynb` | R2: how the pitch and sniffing cuts are found and saved | functions load. **Do not run whole:** it writes the cuts into the HDF5 file | v4 `exploration.ipynb` and `behavioral_states.py` in the behavior inbox |

## Found in addition

| file | useful in it | runs today | similar to |
|---|---|---|---|
| `old_versions/remapping_v3/src/processing/pitch.py` | firing rate against pitch; four states from pitch, speed and height | rate yes, on made-up data: 9.8 Hz found, 10 true; states not tried | `8_pitch_fields.ipynb`, an earlier version |
| `old_versions/remapping_v3/src/processing/dimensionality.py` | PCA and UMAP, cells split into pyramidal and interneurons | loads (env `remapping`) | v2 `umap_tools.py`, older |
| `old_versions/remapping_v3/src/processing/spike_tools.py` | spikes in sliding bins, spikes per period, behaviour at those bins | loads | `accumarray` is also in evabox `ephys/tools.py` |
| `old_versions/remapping_v3/src/plotting/embedding_plots.py` | all UMAP and PCA figures | loads | v2 `umap_tools.py`, older |
| `old_versions/remapping_v3/src/plotting/style.py` | colours, needed by the two figure files | loads | - |
| `old_versions/remapping_v3/pipeline/steps/population_analysis.py` | order of the steps from spikes to UMAP | loads, not run | v2 `umap_workflow.ipynb` |
| `old_versions/remapping_v3/pipeline/steps/summary_plots.py` | one page per unit: waveform, ACG, place field, pitch | loads, not run | v2 `10_summary_plots.ipynb`, 18 MB |
| `old_versions/remapping_v2/scripts/8_pitch_fields.ipynb` (0.8 MB) | rate in pitch and distance, and in 3D: pitch, x, z | no: old folder is gone | `archive/behavioral_tuning.ipynb`, same functions |
| `old_versions/remapping_v2/scripts/pitch_kde.ipynb` (0.9 MB) | smooth pitch curves (KDE), all cells sorted, side by side for the arenas | no: old folder is gone | KDE part of `8_pitch_fields.ipynb` |
| `old_versions/remapping_v2/scripts/ccg_of.ipynb` (2.5 MB) | Skaggs sparsity (assumes equal time in every bin); pairs with overlapping fields and their CCG | no: old folder is gone | - |
| `old_versions/remapping_v2/scripts/stats.ipynb` | shuffle test for the correlation of two tuning curves | no: old folder is gone | - |
| `old_versions/remapping_v2/scripts/inter_pg_inv.ipynb` (0.9 MB) | maps where interneurons are silent | no: old folder is gone | - |
| `old_versions/remapping_v2/scripts/LDA.ipynb` (8.8 MB) | LDA on behaviour, time and arena; angles between the directions | no: old folder is gone | - |
| `old_versions/remapping_v2/scripts/NMF.ipynb` (10.5 MB) | shared patterns over pitch and place (NMF, FA), arena in 3 x 3 parts | no: old folder is gone | - |
| `old_versions/remapping_v2/scripts/criticality.ipynb` | neuronal avalanches | no: old folder is gone | - |

"Old folder is gone": the notebook imports from `code/neuropixels/src` or `code/remapping/src`. Neither exists any more.

## Wrong, so not copied

- `old_versions/remapping_v3/src/processing/spatial.py`: **its place maps are wrong.** `compute_spike_map` (line 75) takes about 1 frame per second instead of 120, so spikes land in wrong places.
- Test: made-up cell at x 0.70, z 0.30. This file puts the peak at x 0.63, z 0.68; `rate_maps.py` at x 0.68, z 0.33.
- It feeds `place_fields.py` and `place_fields_by_pitch.py` of v3, and through them the unit pages. Results made with v3 need a look.

## For Eva: not sure where it belongs

Not copied:
- `../playground/unit_classification.ipynb`, `unit_qc.ipynb`, `unit_waveforms.ipynb`, and v2 `7_unit_class.ipynb`: cell types and unit quality, so rather spikesort.
- `old_versions/remapping_v2/scripts/umap_of.ipynb` (27 MB): most is in the v3 files. Only here: UMAP in 3D, UMAP of one corner of the arena (`chopchop`). Keep it?
- `old_versions/remapping_v2/scripts/6_pf_low_high.ipynb` (0.6 MB): maps for low and high pitch. `state_rate_maps.py` does this with sniffing added. Keep the older split?
