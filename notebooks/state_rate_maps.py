# %%
%load_ext autoreload
%autoreload 2

# %% imports
from pathlib import Path

import h5py
import numpy as np
import matplotlib.pyplot as plt
from matplotlib import cm
from scipy.ndimage import gaussian_filter
from sklearn.neighbors import KernelDensity

from evabox import utils, ephys, motive

# %% defaults
FPS          = 120
CUTOFF_SPEED = 0.02   # m/s   — drop resting frames
CUTOFF_Y     = 0.15   # m     — drop rearing
BIN_XZ       = 0.05   # m     — XZ bin size
MIN_OCC      = 0.2    # s     — bin-reliability floor
SIGMA_MAPS   = 1      # bins  — Gaussian smoothing
GRID_STEP    = 0.01   # m     — KDE display grid resolution
KDE_STRIDE   = 5      # subsample factor for KDE occupancy (120Hz -> 24Hz)


# %% helpers ------------------------------------------------------------------
def speed_xz(rb_df):
    t = rb_df["time_s"].values
    x = rb_df["pos_x"].values
    z = rb_df["pos_z"].values
    dt = np.diff(t, prepend=t[0])
    dx = np.diff(x, prepend=x[0])
    dz = np.diff(z, prepend=z[0])
    return np.sqrt(dx ** 2 + dz ** 2) / np.where(dt > 0, dt, np.nan)


def find_rat(rb_list):
    return next(name for name in rb_list if "rat" in name.lower())


def short_task_name(task_attr):
    return str(task_attr).replace("_", "")


def load_pitch_sniffing_cuts(motive_h5, group_name="pitch_sniffing"):
    """Read every subsession's pitch/IF cut from the motive .h5 (written by
    playground/pitch_states.ipynb).

    Returns {task_label: {sub_id, rat_name, pitch_deg_cut, IF_Hz_cut}}.
    Sleep subs (no cuts saved) are silently absent.
    """
    out = {}
    with h5py.File(motive_h5, "r") as f:
        for sub in f.keys():
            path = f"{sub}/analysis/{group_name}"
            if path not in f:
                continue
            g = f[path]
            task = f[sub].attrs.get("Task", "")
            if isinstance(task, bytes):
                task = task.decode()
            rat = g.attrs.get("rat_rigid_body", "")
            if isinstance(rat, bytes):
                rat = rat.decode()
            out[task] = {
                "sub_id":        sub,
                "rat_name":      rat,
                "pitch_deg_cut": float(g.attrs["pitch_value_cut_deg"]),
                "IF_Hz_cut":     float(g.attrs["IF_value_cut_Hz"]),
            }
    return out


# %% state masks --------------------------------------------------------------
def state_masks(pitch, IF, pitch_cut, IF_cut, base_valid):
    """Two-quadrant labelling on the saved cuts.

    exploration  : base AND (IF >  IF_cut) AND (pitch >  pitch_cut)
    exploitation : base AND (IF <  IF_cut) AND (pitch <  pitch_cut)

    Frames falling in the other two copula quadrants belong to neither state
    and are dropped from both rate maps (by design — user's definition).
    """
    expl = base_valid & (IF > IF_cut) & (pitch > pitch_cut)
    expt = base_valid & (IF < IF_cut) & (pitch < pitch_cut)
    return expl, expt


# %% binned rate map on an arbitrary frame mask -------------------------------
def compute_rate_map(rat_df, spike_times_s, frame_ok, x_edges, z_edges,
                     min_occ=MIN_OCC, sigma_maps=SIGMA_MAPS, fps=FPS):
    """Smoothed-binned rate map limited to frames where `frame_ok` is True.

    Same numerical recipe as rate_maps.compute_binned, but the XZ grid is
    supplied externally so both state maps in a subsession share it. Bins with
    occupancy below `min_occ` seconds become NaN.
    """
    t = rat_df["time_s"].values
    x = rat_df["pos_x"].values
    z = rat_df["pos_z"].values

    frame_of_spike = np.searchsorted(t, spike_times_s, side="right") - 1
    in_range = (frame_of_spike >= 0) & (frame_of_spike < len(t))
    spk_ok = np.zeros(len(spike_times_s), bool)
    spk_ok[in_range] = frame_ok[frame_of_spike[in_range]]

    if frame_ok.sum() == 0 or spk_ok.sum() == 0:
        # one of the maps is empty — return NaN map so the panel still draws
        return np.full((len(x_edges) - 1, len(z_edges) - 1), np.nan)

    sx = np.interp(spike_times_s[spk_ok], t[frame_ok], x[frame_ok])
    sz = np.interp(spike_times_s[spk_ok], t[frame_ok], z[frame_ok])

    dt = 1.0 / fps
    occ_map, _, _ = np.histogram2d(x[frame_ok], z[frame_ok], bins=[x_edges, z_edges])
    occ_map *= dt
    spk_map, _, _ = np.histogram2d(sx, sz, bins=[x_edges, z_edges])

    spk_s = gaussian_filter(spk_map, sigma_maps)
    occ_s = gaussian_filter(occ_map, sigma_maps)

    reliable = occ_map >= min_occ
    rate_map = np.full_like(spk_s, np.nan)
    rate_map[reliable] = spk_s[reliable] / occ_s[reliable]
    return rate_map


# %% KDE rate map on an arbitrary frame mask ----------------------------------
def _kde_density(sample_x, sample_z, grid_pts, bandwidth):
    kde = KernelDensity(bandwidth=bandwidth, kernel="gaussian",
                        atol=1e-5, rtol=1e-3)
    kde.fit(np.column_stack([sample_x, sample_z]))
    prob = np.exp(kde.score_samples(grid_pts))
    return prob * len(sample_x)


def compute_kde_rate_map(rat_df, spike_times_s, frame_ok, grid_x, grid_z,
                         bw=None, bin_xz=BIN_XZ, sigma_maps=SIGMA_MAPS,
                         kde_stride=KDE_STRIDE, min_occ=MIN_OCC, fps=FPS):
    """KDE rate map limited to frames where `frame_ok` is True.

    Same recipe as rate_maps.compute_kde, but the evaluation grid is supplied
    externally so both state panels in a subsession share one. Bandwidth defaults
    to `sigma_maps * bin_xz` (5 cm) so KDE smoothing matches the binned version.
    """
    if bw is None:
        bw = sigma_maps * bin_xz

    t = rat_df["time_s"].values
    x = rat_df["pos_x"].values
    z = rat_df["pos_z"].values

    GX, GZ = np.meshgrid(grid_x, grid_z)
    grid_pts = np.column_stack([GX.ravel(), GZ.ravel()])

    x_kde = x[frame_ok][::kde_stride]
    z_kde = z[frame_ok][::kde_stride]
    dt_kde = (1.0 / fps) * kde_stride

    # spike positions inside the state's frames
    frame_of_spike = np.searchsorted(t, spike_times_s, side="right") - 1
    in_range = (frame_of_spike >= 0) & (frame_of_spike < len(t))
    spk_ok = np.zeros(len(spike_times_s), bool)
    spk_ok[in_range] = frame_ok[frame_of_spike[in_range]]

    if len(x_kde) == 0 or spk_ok.sum() == 0:
        return np.full(GX.shape, np.nan)

    sx = np.interp(spike_times_s[spk_ok], t[frame_ok], x[frame_ok])
    sz = np.interp(spike_times_s[spk_ok], t[frame_ok], z[frame_ok])

    occ_density = _kde_density(x_kde, z_kde, grid_pts, bw).reshape(GX.shape)
    spk_density = _kde_density(sx,    sz,    grid_pts, bw).reshape(GX.shape)

    rate_kde = spk_density / (occ_density * dt_kde)
    effective_dwell_s = occ_density * dt_kde * (2 * np.pi * bw ** 2)
    reliable_kde = effective_dwell_s >= min_occ
    return np.where(reliable_kde, rate_kde, np.nan)


# %% plotting -----------------------------------------------------------------
def _safe_nanmax(arr):
    if arr.size == 0 or not np.any(np.isfinite(arr)):
        return 0.0
    return float(np.nanmax(arr))


def _save_pair(rate_expl, rate_expt, extent, transpose, suptitle, filename,
               save_dir, n_expl=None, n_expt=None):
    """Generic side-by-side plotter: shared colorbar, same vmax in both panels.

    `transpose=True` for binned maps (histogram2d -> (nx, nz)); False for KDE
    maps (meshgrid -> (nz, nx)). See note in rate_maps.py for the rationale.
    """
    vmax = max(_safe_nanmax(rate_expl), _safe_nanmax(rate_expt), 1e-6)

    cmap = cm.Spectral_r.copy()
    cmap.set_bad("lightgrey")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), constrained_layout=True)
    im = None
    panels = [
        (rate_expl, "exploration",  n_expl),
        (rate_expt, "exploitation", n_expt),
    ]
    for ax, (data, name, n) in zip(axes, panels):
        im = ax.imshow(data.T if transpose else data, origin="lower", extent=extent,
                       cmap=cmap, aspect="equal", interpolation="nearest",
                       vmin=0, vmax=vmax)
        title = name if n is None else f"{name}  (n={n:,} fr)"
        ax.set_title(title)
        ax.set_xlabel("x (m)")
        ax.set_ylabel("z (m)")
    fig.colorbar(im, ax=axes, shrink=0.85, label="Hz", pad=0.02)
    fig.suptitle(f"{suptitle}  (vmax={vmax:.2f} Hz)")

    save_dir = Path(save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(save_dir / filename, dpi=200, bbox_inches="tight")
    plt.close(fig)


def save_state_pair(rate_expl, rate_expt, x_edges, z_edges,
                    unit_id, sub_label, session, save_dir,
                    n_expl=None, n_expt=None):
    """Binned-rate side-by-side. `data` is (nx, nz), so transpose for imshow."""
    extent = [x_edges[0], x_edges[-1], z_edges[0], z_edges[-1]]
    _save_pair(
        rate_expl, rate_expt, extent, transpose=True,
        suptitle=f"unit {unit_id} — {sub_label}, {session}  [binned]",
        filename=f"state_rate_map_{unit_id}_{sub_label}_{session}.png",
        save_dir=save_dir, n_expl=n_expl, n_expt=n_expt,
    )


def save_state_pair_kde(rate_expl, rate_expt, grid_x, grid_z,
                        unit_id, sub_label, session, save_dir,
                        n_expl=None, n_expt=None):
    """KDE-rate side-by-side. KDE arrays are already (nz, nx), no transpose."""
    extent = [grid_x[0], grid_x[-1], grid_z[0], grid_z[-1]]
    _save_pair(
        rate_expl, rate_expt, extent, transpose=False,
        suptitle=f"unit {unit_id} — {sub_label}, {session}  [KDE]",
        filename=f"kde_state_rate_map_{unit_id}_{sub_label}_{session}.png",
        save_dir=save_dir, n_expl=n_expl, n_expt=n_expt,
    )


# %% main entry point ---------------------------------------------------------
def save_state_rate_maps(animal, date, unit_ids, save_dir,
                         bin_xz=BIN_XZ, cutoff_speed=CUTOFF_SPEED,
                         cutoff_y=CUTOFF_Y, min_occ=MIN_OCC,
                         sigma_maps=SIGMA_MAPS, fps=FPS,
                         grid_step=GRID_STEP, kde_stride=KDE_STRIDE,
                         do_binned=True, do_kde=True):
    """For every behavioral subsession with pitch-sniffing cuts saved in the
    motive .h5, split frames into `exploration` / `exploitation` using those
    cuts and save side-by-side rate-map figures per (unit, subsession).

    Base validity for both states: speed > cutoff_speed AND y < cutoff_y.
    State definitions (see `state_masks`):
        exploration  : IF >  IF_cut & pitch >  pitch_cut
        exploitation : IF <  IF_cut & pitch <  pitch_cut

    Outputs in `save_dir`:
        state_rate_map_{uid}_{sub_label}_{session}.png         (binned)
        kde_state_rate_map_{uid}_{sub_label}_{session}.png     (KDE)
    """
    session   = f"{animal}_{date}"
    paths     = utils.build_paths(animal, date)
    spikes_h5 = paths["data_processed_ephys"] / f"{session}_spikes.h5"
    motive_h5 = paths["data_processed_motive"] / f"{session}_motive.h5"

    cuts = load_pitch_sniffing_cuts(motive_h5)
    if not cuts:
        raise RuntimeError(
            f"No pitch-sniffing cuts found in {motive_h5}. "
            "Run playground/pitch_states.ipynb to compute and save them first."
        )
    unit_ids = [int(u) for u in unit_ids]
    print(f"session:     {session}")
    print(f"subsessions: {list(cuts.keys())}")
    print(f"units ({len(unit_ids)}): {unit_ids}")

    with ephys.Session(spikes_h5) as eph, motive.Session(motive_h5) as mot:
        for task, info in cuts.items():
            sub       = info["sub_id"]
            sub_label = short_task_name(task)
            rat_name  = info["rat_name"] or find_rat(mot.rigid_bodies(sub))

            rat = mot.get_rigid_body(sub, rat_name)
            if "IF_Hz" not in rat.columns:
                print(f"[skip] {sub_label}: IF_Hz missing under {rat_name!r} — "
                      f"rerun pitch_states.ipynb to write it.")
                continue

            pitch = rat["pitch"].values
            y     = rat["pos_y"].values
            speed = rat["speed_m_s"].values if "speed_m_s" in rat.columns else speed_xz(rat)
            IF    = rat["IF_Hz"].values

            base = (
                (speed > cutoff_speed)
                & (y < cutoff_y)
                & np.isfinite(pitch)
                & np.isfinite(IF)
            )
            expl, expt = state_masks(
                pitch, IF,
                pitch_cut=info["pitch_deg_cut"],
                IF_cut=info["IF_Hz_cut"],
                base_valid=base,
            )
            n_base = int(base.sum())
            print(f"[{sub_label}]  base={n_base:>7,}  "
                  f"explore={expl.sum():>7,} ({100*expl.sum()/max(n_base,1):4.1f}%)  "
                  f"exploit={expt.sum():>7,} ({100*expt.sum()/max(n_base,1):4.1f}%)")

            # one XZ grid per subsession, shared by both states (binned + KDE)
            x = rat["pos_x"].values
            z = rat["pos_z"].values
            x_edges = np.arange(np.nanmin(x), np.nanmax(x) + bin_xz, bin_xz)
            z_edges = np.arange(np.nanmin(z), np.nanmax(z) + bin_xz, bin_xz)
            grid_x  = np.arange(np.nanmin(x), np.nanmax(x) + grid_step, grid_step)
            grid_z  = np.arange(np.nanmin(z), np.nanmax(z) + grid_step, grid_step)

            all_sp   = eph.get_spikes(sub)
            t_all    = all_sp["times_seconds"]
            clusters = all_sp["clusters"]

            for uid in unit_ids:
                uid = int(uid)
                spk_t = t_all[clusters == uid]
                if spk_t.size == 0:
                    print(f"  unit {uid}: no spikes in {sub_label}, skipped")
                    continue

                if do_binned:
                    r_expl = compute_rate_map(
                        rat, spk_t, expl, x_edges, z_edges,
                        min_occ=min_occ, sigma_maps=sigma_maps, fps=fps,
                    )
                    r_expt = compute_rate_map(
                        rat, spk_t, expt, x_edges, z_edges,
                        min_occ=min_occ, sigma_maps=sigma_maps, fps=fps,
                    )
                    save_state_pair(
                        r_expl, r_expt, x_edges, z_edges,
                        uid, sub_label, session, save_dir,
                        n_expl=int(expl.sum()), n_expt=int(expt.sum()),
                    )

                if do_kde:
                    k_expl = compute_kde_rate_map(
                        rat, spk_t, expl, grid_x, grid_z,
                        bin_xz=bin_xz, sigma_maps=sigma_maps,
                        kde_stride=kde_stride, min_occ=min_occ, fps=fps,
                    )
                    k_expt = compute_kde_rate_map(
                        rat, spk_t, expt, grid_x, grid_z,
                        bin_xz=bin_xz, sigma_maps=sigma_maps,
                        kde_stride=kde_stride, min_occ=min_occ, fps=fps,
                    )
                    save_state_pair_kde(
                        k_expl, k_expt, grid_x, grid_z,
                        uid, sub_label, session, save_dir,
                        n_expl=int(expl.sum()), n_expt=int(expt.sum()),
                    )


# %% example usage ------------------------------------------------------------
animal, date = "eb08", "20260425"
session = f"{animal}_{date}"
paths = utils.build_paths(animal, date)
save_dir = paths["results_session"] / "state_rate_maps"

# Pass any iterable of unit_ids — hand-pick a few interesting ones, or use
# every good unit, or load a list from a file. Examples:
#
#   unit_ids = [5, 12, 25, 33]                              # hand-picked
#
#   with ephys.Session(paths["data_processed_ephys"] / f"{session}_spikes.h5") as s:
#       unit_ids = s.units.loc[s.units["phy_label"] == "good", "unit_id"].tolist()
#
#   unit_ids = np.loadtxt("place_cell_ids.txt", dtype=int).tolist()

unit_ids = [3,336,439,609]

save_state_rate_maps(animal, date, unit_ids, save_dir)

# %%
