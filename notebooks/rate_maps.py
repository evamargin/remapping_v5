# %%
%load_ext autoreload
%autoreload 2

# %% imports
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from matplotlib import cm
from scipy.ndimage import gaussian_filter
from sklearn.neighbors import KernelDensity

from evabox import utils, ephys, motive

# %% defaults
FPS = 120
CUTOFF_SPEED = 0.02   # m/s; resting frames dropped from occupancy
BIN_XZ = 0.05         # m; XZ bin size for binned method
MIN_OCC = 0.2         # s; minimum dwell per bin to be "reliable"
SIGMA_MAPS = 1        # bins; Gaussian sigma for smoothing occ/spike maps
GRID_STEP = 0.01      # m; KDE display grid resolution
KDE_STRIDE = 5        # subsample factor for KDE occupancy samples (120Hz->24Hz)


# %% helpers ------------------------------------------------------------------
def speed_xz(rb_df):
    """Horizontal speed (m/s) from a rigid-body DataFrame."""
    t = rb_df["time_s"].values
    x = rb_df["pos_x"].values
    z = rb_df["pos_z"].values
    dt = np.diff(t, prepend=t[0])
    dx = np.diff(x, prepend=x[0])
    dz = np.diff(z, prepend=z[0])
    return np.sqrt(dx ** 2 + dz ** 2) / np.where(dt > 0, dt, np.nan)


def find_rat_body(rb_list):
    return next(i for i, x in enumerate(rb_list) if "rat" in x.lower())


def is_behavioral(task_attr):
    """Behavioral = anything that isn't a sleep block. Task attr looks like
    'BOF_1', 'COF_2', 'sleep_1', etc. Missing/empty -> treated as non-behavioral."""
    if not task_attr:
        return False
    return not str(task_attr).lower().startswith("sleep")


def short_task_name(task_attr):
    """'BOF_1' -> 'BOF1', for filenames."""
    return str(task_attr).replace("_", "")


# %% binned method ------------------------------------------------------------
def compute_binned(rat_df, spike_times_s,
                   bin_xz=BIN_XZ, cutoff_speed=CUTOFF_SPEED,
                   min_occ=MIN_OCC, sigma_maps=SIGMA_MAPS, fps=FPS):
    """Smoothed-binned occupancy / spike / rate maps for one unit, one session.

    Returns dict with occ_plot, spk_plot, rate_map (all NaN-masked to the
    `reliable` set) and x_edges, z_edges for plotting.
    """
    t = rat_df["time_s"].values
    x = rat_df["pos_x"].values
    z = rat_df["pos_z"].values
    speed = speed_xz(rat_df)

    nan_pos = np.isnan(x) | np.isnan(z)
    moving = speed >= cutoff_speed
    frame_ok = (~nan_pos) & moving

    frame_of_spike = np.searchsorted(t, spike_times_s, side="right") - 1
    in_range = (frame_of_spike >= 0) & (frame_of_spike < len(t))
    spk_ok = np.zeros(len(spike_times_s), bool)
    spk_ok[in_range] = frame_ok[frame_of_spike[in_range]]

    sx = np.interp(spike_times_s[spk_ok], t[frame_ok], x[frame_ok])
    sz = np.interp(spike_times_s[spk_ok], t[frame_ok], z[frame_ok])

    dt = 1.0 / fps
    x_edges = np.arange(np.nanmin(x), np.nanmax(x) + bin_xz, bin_xz)
    z_edges = np.arange(np.nanmin(z), np.nanmax(z) + bin_xz, bin_xz)

    occ_map, _, _ = np.histogram2d(x[frame_ok], z[frame_ok], bins=[x_edges, z_edges])
    occ_map *= dt
    spk_map, _, _ = np.histogram2d(sx, sz, bins=[x_edges, z_edges])

    spk_s = gaussian_filter(spk_map, sigma_maps)
    occ_s = gaussian_filter(occ_map, sigma_maps)

    reliable = occ_map >= min_occ
    rate_map = np.full_like(spk_s, np.nan)
    rate_map[reliable] = spk_s[reliable] / occ_s[reliable]

    return {
        "occ_plot": np.where(reliable, occ_map, np.nan),
        "spk_plot": np.where(reliable, spk_map, np.nan),
        "rate_map": rate_map,
        "x_edges": x_edges,
        "z_edges": z_edges,
        "frame_ok": frame_ok,
        "sx": sx, "sz": sz,
    }


# %% KDE method ---------------------------------------------------------------
def _kde_density(sample_x, sample_z, grid_pts, bandwidth):
    kde = KernelDensity(bandwidth=bandwidth, kernel="gaussian",
                        atol=1e-5, rtol=1e-3)
    kde.fit(np.column_stack([sample_x, sample_z]))
    prob = np.exp(kde.score_samples(grid_pts))
    return prob * len(sample_x)


def compute_kde(rat_df, spike_times_s, binned_out,
                bin_xz=BIN_XZ, sigma_maps=SIGMA_MAPS,
                grid_step=GRID_STEP, kde_stride=KDE_STRIDE,
                min_occ=MIN_OCC, fps=FPS):
    """KDE rate map for one unit, one session. Reuses frame_ok + spike
    positions already computed in `binned_out` to keep both methods consistent.
    """
    x = rat_df["pos_x"].values
    z = rat_df["pos_z"].values
    frame_ok = binned_out["frame_ok"]
    sx = binned_out["sx"]
    sz = binned_out["sz"]

    bw_kde = sigma_maps * bin_xz

    grid_x = np.arange(np.nanmin(x), np.nanmax(x) + grid_step, grid_step)
    grid_z = np.arange(np.nanmin(z), np.nanmax(z) + grid_step, grid_step)
    GX, GZ = np.meshgrid(grid_x, grid_z)
    grid_pts = np.column_stack([GX.ravel(), GZ.ravel()])

    x_kde = x[frame_ok][::kde_stride]
    z_kde = z[frame_ok][::kde_stride]
    dt_kde = (1.0 / fps) * kde_stride

    if len(sx) == 0 or len(x_kde) == 0:
        return None

    occ_density = _kde_density(x_kde, z_kde, grid_pts, bw_kde).reshape(GX.shape)
    spk_density = _kde_density(sx, sz, grid_pts, bw_kde).reshape(GX.shape)

    rate_kde = spk_density / (occ_density * dt_kde)
    effective_dwell_s = occ_density * dt_kde * (2 * np.pi * bw_kde ** 2)
    reliable_kde = effective_dwell_s >= min_occ

    return {
        "occ_plot": np.where(reliable_kde, effective_dwell_s, np.nan),
        "spk_plot": np.where(reliable_kde, spk_density, np.nan),
        "rate_map": np.where(reliable_kde, rate_kde, np.nan),
        "grid_x": grid_x,
        "grid_z": grid_z,
        "bw": bw_kde,
    }


# %% plotting -----------------------------------------------------------------
def _save_panel(data, extent, title, cmap, save_path, transpose=False, label=None):
    """Single-panel imshow + colorbar -> PNG. Masked bins shown in light grey."""
    cmap = cmap.copy()
    cmap.set_bad("lightgrey")
    fig, ax = plt.subplots(figsize=(5, 4.5), constrained_layout=True)
    im = ax.imshow(data.T if transpose else data, origin="lower", extent=extent,
                   cmap=cmap, aspect="equal", interpolation="nearest")
    ax.set_title(title)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("z (m)")
    fig.colorbar(im, ax=ax, shrink=0.85, label=label)
    save_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(save_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def save_binned_plots(binned, unit_id, sub_label, session, save_dir,
                      save_occupancy=True):
    """Save occupancy (once per sub), spike_map, rate_map for binned method.
    `save_occupancy=False` skips the occupancy panel (same across units in a sub)."""
    extent = [binned["x_edges"][0], binned["x_edges"][-1],
              binned["z_edges"][0], binned["z_edges"][-1]]
    save_dir = Path(save_dir)

    if save_occupancy:
        _save_panel(
            binned["occ_plot"], extent,
            f"Occupancy (s) — {sub_label}, {session}",
            cm.viridis,
            save_dir / f"occupancy_{sub_label}_{session}.png",
            transpose=True, label="s",
        )
    _save_panel(
        binned["spk_plot"], extent,
        f"Spikes — unit {unit_id}, {sub_label}",
        cm.inferno,
        save_dir / f"spike_map_{unit_id}_{sub_label}_{session}.png",
        transpose=True, label="count",
    )
    _save_panel(
        binned["rate_map"], extent,
        f"Rate (Hz) — unit {unit_id}, {sub_label}",
        cm.Spectral_r,
        save_dir / f"rate_map_{unit_id}_{sub_label}_{session}.png",
        transpose=True, label="Hz",
    )


def save_kde_plots(kde, unit_id, sub_label, session, save_dir,
                   save_occupancy=True):
    """Save effective-dwell occupancy (once per sub), spike density, rate (KDE).
    Note: KDE outputs are already (rows=z, cols=x), so no transpose."""
    extent = [kde["grid_x"][0], kde["grid_x"][-1],
              kde["grid_z"][0], kde["grid_z"][-1]]
    save_dir = Path(save_dir)
    bw_cm = kde["bw"] * 100

    if save_occupancy:
        _save_panel(
            kde["occ_plot"], extent,
            f"KDE effective dwell (s) — {sub_label}, bw={bw_cm:.0f}cm",
            cm.viridis,
            save_dir / f"kde_occupancy_{sub_label}_{session}.png",
            label="s",
        )
    _save_panel(
        kde["spk_plot"], extent,
        f"KDE spike density (1/m²) — unit {unit_id}, {sub_label}",
        cm.inferno,
        save_dir / f"kde_spike_map_{unit_id}_{sub_label}_{session}.png",
        label="1/m²",
    )
    _save_panel(
        kde["rate_map"], extent,
        f"KDE rate (Hz) — unit {unit_id}, {sub_label}, bw={bw_cm:.0f}cm",
        cm.Spectral_r,
        save_dir / f"kde_rate_map_{unit_id}_{sub_label}_{session}.png",
        label="Hz",
    )


# %% main entry point ---------------------------------------------------------
def save_rate_maps(animal, date, unit_ids, save_dir,
                   bin_xz=BIN_XZ, cutoff_speed=CUTOFF_SPEED,
                   min_occ=MIN_OCC, sigma_maps=SIGMA_MAPS,
                   grid_step=GRID_STEP, kde_stride=KDE_STRIDE, fps=FPS,
                   do_binned=True, do_kde=True):
    """Save occupancy / spike / rate / KDE plots for each unit in `unit_ids`
    across all behavioral subsessions of one session. Sleep subsessions are
    skipped.

    Filenames:
        occupancy_{BOF1}_{session}.png                       (per subsession)
        spike_map_{uid}_{BOF1}_{session}.png                 (per unit + sub)
        rate_map_{uid}_{BOF1}_{session}.png
        kde_occupancy_{BOF1}_{session}.png                   (per subsession)
        kde_spike_map_{uid}_{BOF1}_{session}.png
        kde_rate_map_{uid}_{BOF1}_{session}.png
    """
    session = f"{animal}_{date}"
    paths = utils.build_paths(animal, date)
    spikes_h5 = paths["data_processed_ephys"] / f"{session}_spikes.h5"
    motive_h5 = paths["data_processed_motive"] / f"{session}_motive.h5"
    save_dir = Path(save_dir)

    with ephys.Session(spikes_h5) as eph, motive.Session(motive_h5) as mot:
        for sub in eph.subsessions:
            task = eph._f[f"subsessions/{sub}"].attrs.get("Task", "")
            if not is_behavioral(task):
                print(f"[skip sleep]  {sub}  Task={task!r}")
                continue
            sub_label = short_task_name(task)
            print(f"[run]         {sub}  -> {sub_label}")

            rb_list = mot.rigid_bodies(sub)
            i_rat = find_rat_body(rb_list)
            rat_df = mot.get_rigid_body(sub, rb_list[i_rat])

            # spikes for every requested unit, in one read
            all_sp = eph.get_spikes(sub)
            t_all = all_sp["times_seconds"]
            clusters = all_sp["clusters"]

            for k, uid in enumerate(unit_ids):
                uid = int(uid)
                spk_t = t_all[clusters == uid]
                if spk_t.size == 0:
                    print(f"  unit {uid}: no spikes in {sub_label} — skipped")
                    continue

                # Occupancy is unit-independent → save it only on the first unit.
                save_occ = (k == 0)

                if do_binned:
                    binned = compute_binned(
                        rat_df, spk_t,
                        bin_xz=bin_xz, cutoff_speed=cutoff_speed,
                        min_occ=min_occ, sigma_maps=sigma_maps, fps=fps,
                    )
                    save_binned_plots(binned, uid, sub_label, session, save_dir,
                                      save_occupancy=save_occ)

                if do_kde:
                    # KDE reuses frame_ok/spike positions from `binned` if we
                    # ran it; otherwise compute the minimal binned shell first.
                    binned_for_kde = binned if do_binned else compute_binned(
                        rat_df, spk_t,
                        bin_xz=bin_xz, cutoff_speed=cutoff_speed,
                        min_occ=min_occ, sigma_maps=sigma_maps, fps=fps,
                    )
                    kde = compute_kde(
                        rat_df, spk_t, binned_for_kde,
                        bin_xz=bin_xz, sigma_maps=sigma_maps,
                        grid_step=grid_step, kde_stride=kde_stride,
                        min_occ=min_occ, fps=fps,
                    )
                    if kde is None:
                        print(f"  unit {uid}: no in-range spikes for KDE in {sub_label} — skipped")
                        continue
                    save_kde_plots(kde, uid, sub_label, session, save_dir,
                                   save_occupancy=save_occ)


# %% example usage ------------------------------------------------------------
animal, date = "eb08", "20260425"
session = f"{animal}_{date}"
paths = utils.build_paths(animal, date)

# pick whichever units you want plotted
with ephys.Session(paths["data_processed_ephys"] / f"{session}_spikes.h5") as s:
    units_id_good = s.units.loc[s.units["phy_label"] == "good", "unit_id"].to_numpy()

# unit_ids = units_id_good[:5]
unit_ids = np.array([3, 40, 79, 86, 140, 151, 177, 231, 247, 248, 253, 264, 270, 271, 319, 326, 336, 337, 355, 438, 439, 441, 454, 504, 609])
save_dir = paths["results_session"] / "rate_maps"

save_rate_maps(animal, date, unit_ids, save_dir)

# %%
