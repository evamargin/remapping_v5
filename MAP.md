---
name: remapping
role: the remapping project - behaviour to NWB, rate maps and states of place cells
in: [data/raw/<animal> (Motive), data/meta, sorts of spikesort]
out: [NWB files (place decided with results/, subtask 8)]
uses: [evabox]
after: [spikesort, behavior]
start: [nwb/convert_behavior.py, docs, inbox/README.md]
state: in use (NWB); analysis waits; old versions v1-v4 in inbox/old_versions
---
