#!/usr/bin/env python
"""Convert one session's raw Motive CSVs to a behavior NWB file.

    python convert_behavior.py eb08 20260425 [--overwrite] [--max-gap-frames 12]

Reads raw `*.csv` + the per-animal metadata YAML + the cached sheets.
Does NOT read the *_motive.h5 — this script replaces `preprocess_motive.py`
rather than consuming its output.

Run in the `nwb` conda env:
    conda run -n nwb python convert_behavior.py eb08 20260425
"""

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

from evabox import meta, utils
from evabox.nwb import build_behavior_nwb, metadata_from_sheet

HERE = Path(__file__).resolve().parent
NWB_ROOT = Path("/storage3/eva/data/nwb")


def _git_sha(path):
    """Short sha of the repo containing `path`, or None if it isn't a repo."""
    try:
        out = subprocess.run(
            ["git", "-C", str(Path(path).parent), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("animal")
    ap.add_argument("date")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--max-gap-frames", type=int, default=12,
                    help="interior NaN runs longer than this stay unfilled (default: 12)")
    ap.add_argument("--position-kind", default="cubic", choices=("cubic", "linear"))
    ap.add_argument("--metadata", type=Path, default=None,
                    help="per-animal YAML (default: nwb/metadata/<animal>.yaml)")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    meta_path = args.metadata or HERE / "metadata" / f"{args.animal}.yaml"
    if not meta_path.exists():
        ap.error(f"no metadata YAML at {meta_path}")
    metadata = yaml.safe_load(meta_path.read_text()) or {}

    paths = utils.build_paths(args.animal, args.date)
    motive_dir = paths["data_raw_motive"]
    if not motive_dir.exists():
        ap.error(f"no raw motive dir at {motive_dir}")

    out = args.out or (
        NWB_ROOT / f"sub-{args.animal}"
        / f"sub-{args.animal}_ses-{args.date}_behavior.nwb"
    )

    # the tables of the animal from data/meta (same columns as the sheet tabs; the sheet is not read)
    def _tab(name):
        try:
            return meta.table(args.animal, name)
        except Exception as exc:
            print(f"warning: no {name} sheet ({exc})", file=sys.stderr)
            return None

    subsessions = _tab("SubSessions")
    sessions = _tab("Sessions")

    # The Animals table (data/meta) is the source of truth for who the animal is and where it was
    # recorded; the YAML only supplies what no table knows. The table wins on conflict.
    sheet_meta = metadata_from_sheet(
        _tab("Animals"), args.animal, timezone=metadata.get("timezone", "UTC")
    )
    for section, fields in sheet_meta.items():
        metadata.setdefault(section, {})
        metadata[section].update({k: v for k, v in fields.items() if v is not None})

    sha = _git_sha(__file__)
    metadata["_source_script"] = (
        f"evabox.nwb.build_behavior_nwb via {Path(__file__).name}"
        + (f" @ {sha}" if sha else "")
        + f"; max_gap_frames={args.max_gap_frames}, position_kind={args.position_kind}"
    )
    metadata["_source_script_file_name"] = Path(__file__).name
    meta_commit = subprocess.run(["git", "-C", str(meta.folder()), "describe", "--always", "--dirty"],
                                 capture_output=True, text=True).stdout.strip()
    metadata["_source_script"] += f"; data/meta {meta_commit}"  # which version of the animal facts was read

    print(f"raw    : {motive_dir}")
    print(f"meta   : {meta_path}")
    print(f"data/meta: {meta.folder()} @ {meta_commit}")
    print(f"out    : {out}")

    written = build_behavior_nwb(
        animal=args.animal,
        date=args.date,
        motive_dir=motive_dir,
        metadata=metadata,
        out_path=out,
        subsessions_df=subsessions,
        sessions_df=sessions,
        max_gap_frames=args.max_gap_frames,
        position_kind=args.position_kind,
        overwrite=args.overwrite,
    )
    size_gb = written.stat().st_size / 1e9
    print(f"\nwrote {written}  ({size_gb:.2f} GB)")
    print("NOTE: nominal clock — regenerate with TTL timestamps once the ephys "
          "converter exists.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
