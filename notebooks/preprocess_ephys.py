# %%
%load_ext autoreload
%autoreload 2

# %% imports
from pathlib import Path
from evabox import utils, ephys, meta

# %% input
animal, date = "eb08", "20260425"
session = f"{animal}_{date}"

fs = 30_000
fps=120

# %% params
paths = utils.build_paths(animal, date)
paths

# %% ---------------load the metadata tables, from data/meta (same columns as the sheet tabs)---------------
sessions_df    = meta.table(animal, "Sessions")
subsessions_df = meta.table(animal, "SubSessions")
surgery_df     = meta.table(animal, "Surgeries")

# %% ---------------(optional) inspect what would be discovered---------------
# Sanity-check the raw subsession tree + per-subsession settings.xml/.dat.
subs = ephys.discover_subsession_paths(paths["data_raw_ephys"], session, stream="ProbeA")
for sid, info in subs.items():
    print(sid, "→", info["dat_path"])

# %%
ttl_type = sessions_df.loc[sessions_df["Session"] == session, "TTL"].iloc[0]

# %% ---------------(optional) inspect TTL-derived periods---------------
# Same call build_session_file makes internally; useful to confirm the period
# count matches the SubSessions sheet before running the full build.
periods_df = ephys.get_periods_df(
    animal, date, paths["data_processed_ttl"],
    ttl_type=ttl_type, fs=fs, fps=fps, verbose=True,
)
periods_df

# %% ---------------(optional) inspect bit_volts resolution---------------
# Confirm we get 0.195 from the .oebin (what Open Ephys wrote the .dat with), NOT 0.7629.
first_sub = next(iter(subs.values()))
bv, bv_source = ephys.resolve_bit_volts(
    settings_xml  = first_sub["settings_xml"],
    oebin_rec_dir = first_sub["rec_dir"],
    verbose       = True,
)
print(f"bit_volts = {bv} ({bv_source})")

# %% ---------------build the HDF5 spike-file for this session---------------
# Where the test Kilosort output lives — switch to "kilosort4" once the
# production sort is done.
ks_dir = paths["data_processed_ephys"] / "kilosort4" / "sorter_output"

out_path = paths["data_processed_ephys"] / f"{session}_spikes.h5"
out_path.parent.mkdir(parents=True, exist_ok=True)

out_path = ephys.build_session_file(
    out_path       = out_path,
    session        = session,
    ks_dir         = ks_dir,
    raw_ephys_dir  = paths["data_raw_ephys"],
    ttl_path       = paths["data_processed_ttl"],
    sessions_df    = sessions_df,
    subsessions_df = subsessions_df,
    surgery_df     = surgery_df,
    bombcell_dir   = None,         # not run yet — pass paths["data_processed_ephys"]/"bombcell" once it lands
    # bit_volts is auto-resolved from the .oebin → 0.195 (correct for Open Ephys).
    # Pass `bit_volts=...` only to override (e.g. a raw SpikeGLX .ap.bin with no .oebin).
    unit_types                = ("good", "mua"),
    waveform_target_n_spikes  = 200,
    waveform_window           = (30, 60),
    waveform_min_spikes       = 50,
    acg_bin_ms = 1.0, acg_max_lag_ms = 200.0,
    isi_bin_ms = 1.0, isi_max_ms     = 200.0,
    mode = "w",
)

# %% ---------------open + inspect the produced file---------------
with ephys.Session(out_path) as s:
    print(s.attrs)
    print("subsessions:", s.subsessions)
    print(s.units.head())
    sp = s.get_spikes(s.subsessions[0])
    print("spikes in sub[0]:", sp["times_samples"].shape)
    raw_wf, mean_wf = s.get_waveforms(int(s.units["unit_id"].iloc[0]))
    print("waveforms:", raw_wf.shape, mean_wf.shape)

# %% ---------------(on demand) write binned firing-rate matrices---------------
# One named subgroup per (bin_size_ms, smoothing_sigma_ms). Re-runnable —
# overwrites the same subgroup if you change parameters.
for sub in subs:
    ephys.write_binned(out_path, sub, bin_size_ms=10,  smoothing_sigma_ms=0)
    ephys.write_binned(out_path, sub, bin_size_ms=50,  smoothing_sigma_ms=20)
    ephys.write_binned(out_path, sub, bin_size_ms=100, smoothing_sigma_ms=50)

# %% ---------------reading back binned matrices---------------
with ephys.Session(out_path) as s:
    m, t, ids = s.get_binned(s.subsessions[0], bin_size_ms=50, smoothing_sigma_ms=20)
    print("matrix:", m.shape, "bin_centers_s:", t.shape, "unit_ids:", ids.shape)

# %% ---------------(later) re-run after bombcell lands---------------
# Once `bombcell/` exists, re-run with `bombcell_dir=...` to refresh labels.
# The build is destructive (mode="w"); rebuilding is usually cheap enough.
# %%
