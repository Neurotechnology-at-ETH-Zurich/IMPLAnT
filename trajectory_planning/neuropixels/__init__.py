# This Python file uses the following encoding: utf-8
"""Neuropixels probe geometry, from the official Neuropixels feature table.

probe_features.json is ProbeTable's table of every Neuropixels part number
(github.com/billkarsh/ProbeTable, maintained by Bill Karsh and Jennifer
Colonell for SpikeGLX; Janelia Research Campus Software Copyright, see
LICENSE_ProbeTable.txt). IMEC does not publish mask (DXF/GDS) files; the
table gives what the planner needs: electrode pitch, stagger and size,
shank count/pitch/width/length and tip length.

Coordinates follow the planner's shank geometry convention (the same as a
DXF bending run's Bent_Stop, see electrode_mri.create_channel_list): µm,
y = distance up from the shank's deepest point -- here the tip, so the
lowest electrode sits `tip_length_um` above it -- and x across the probe,
0 at the middle of shank 0. The electrode layout matches probeinterface's
(build_neuropixels_probe): row r, column c of a shank is at
x = left offset of the row (even/odd) + c * horizontal pitch from the
shank's left edge, y = r * vertical pitch from the lowest row.
"""
import json
import os
from functools import lru_cache

import numpy as np

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_features.json")
MAX_CHANNELS = 384      # recorded at once, unless the table says otherwise


@lru_cache(maxsize=1)
def _table():
    with open(TABLE, encoding="utf-8") as f:
        return json.load(f)["neuropixels_probes"]


def spec(part_number):
    """The table row for `part_number` (strings, as in the table)."""
    try:
        return _table()[part_number]
    except KeyError:
        raise ValueError(f"Unknown Neuropixels part number '{part_number}'.") from None


def _f(s, key):
    return float(s[key])


def probes(commercial_only=True):
    """[(part_number, description, n_shanks)], sorted by part number.
    Duplicate entries ("duplicate of ...") are left out."""
    out = []
    for pn, s in sorted(_table().items()):
        if commercial_only and s.get("is_commercial") != "Y":
            continue
        if s.get("description", "").lower().startswith("duplicate of"):
            continue
        out.append((pn, s.get("description", pn), int(_f(s, "num_shanks"))))
    return out


def readout_channels(part_number):
    """How many channels the probe records at once (384; 1536 on quad-base)."""
    return int(float(spec(part_number).get("num_readout_channels", MAX_CHANNELS)))


def default_sites_per_shank(part_number):
    """The bottom-most sites that fill the recorded channels, split evenly
    over the shanks (384 on one shank, 96 on each of four; 384 on each
    shank of a quad-base probe)."""
    s = spec(part_number)
    n_shanks = int(_f(s, "num_shanks"))
    return int(min(_f(s, "electrodes_per_shank"), readout_channels(part_number) // n_shanks))


def max_sites_per_shank(part_number):
    return int(_f(spec(part_number), "electrodes_per_shank"))


def shank_geometries(part_number, sites_per_shank=None, first_site=0):
    """One entry per shank: {"geometry": (n, 2) µm (see module docstring),
    "electrodes": the electrode indices on the shank (0 = lowest left),
    "outline": (5, 2) µm shank outline, tip to base}.

    `sites_per_shank` electrodes starting at electrode `first_site` (counted
    from the lowest row, left to right) are used on every shank."""
    s = spec(part_number)
    n_shanks = int(_f(s, "num_shanks"))
    per_shank = int(_f(s, "electrodes_per_shank"))
    cols = int(_f(s, "cols_per_shank"))
    pitch_x, pitch_y = _f(s, "electrode_pitch_horz_um"), _f(s, "electrode_pitch_vert_um")
    even = _f(s, "even_row_horz_offset_left_edge_to_leftmost_electrode_center_um")
    odd = _f(s, "odd_row_horz_offset_left_edge_to_leftmost_electrode_center_um")
    width = _f(s, "shank_width_um")
    tip = _f(s, "tip_length_um")
    length = _f(s, "shank_tip_to_base_um")
    shank_pitch = _f(s, "shank_pitch_um")
    n = default_sites_per_shank(part_number) if sites_per_shank is None else int(sites_per_shank)
    first_site = int(first_site)
    if n < 1 or first_site < 0 or first_site + n > per_shank:
        raise ValueError(f"{part_number} has {per_shank} electrodes per shank: sites "
                         f"{first_site}..{first_site + n - 1} don't fit.")
    if n * n_shanks > readout_channels(part_number):
        raise ValueError(f"{n} sites on each of {n_shanks} shanks is more than the "
                         f"{readout_channels(part_number)} channels a {part_number} "
                         "records at once.")

    elec = np.arange(first_site, first_site + n)
    row, col = np.divmod(elec, cols)
    x = np.where(row % 2 == 0, even, odd) + col * pitch_x - width / 2
    y = tip + row * pitch_y
    outline = np.array([[-width / 2, length], [-width / 2, tip], [0.0, 0.0],
                        [width / 2, tip], [width / 2, length]])
    out = []
    for k in range(n_shanks):
        shift = np.array([k * shank_pitch, 0.0])
        out.append({"geometry": np.column_stack([x, y]) + shift,
                    "electrodes": elec.copy(),
                    "outline": outline + shift})
    return out


def describe(part_number):
    """One line about the probe, for tooltips and reports."""
    s = spec(part_number)
    n_shanks = int(_f(s, "num_shanks"))
    shanks = (f"{n_shanks} shanks {s['shank_pitch_um']} µm apart" if n_shanks > 1
              else "1 shank")
    return (f"{s.get('description', part_number)}: {shanks}, {s['shank_width_um']} µm wide, "
            f"{_f(s, 'shank_tip_to_base_um') / 1000:g} mm long; {s['electrodes_per_shank']} "
            f"sites per shank, {s['electrode_pitch_vert_um']} µm row pitch "
            f"({s['electrode_layout_type']}).")
