# %%
%load_ext autoreload
%autoreload 2

# %%
import numpy as np
import pandas as pd
import yaml
import glob, os
from pathlib import Path
from evabox import utils, ephys, motive
# %%
animal = "eb02"
date = "20250717"

fs = 30_000
fps = 120

speed_cutoff = 0.02 # 2cm/s
xz_bin = 0.05 # 5cm
y_bin = 0.01 # 1cm
pitch_bin
# %% paths
paths = utils.build_paths(animal, date)
paths
# %%
class SpaceTuning:
    def __init__(self,
                 date: str,
                 animal: str,
                 fs: int,
                 fps: int,
                 speed_cutoff: float,
                 xz_bin: float,
                 ):
        pass