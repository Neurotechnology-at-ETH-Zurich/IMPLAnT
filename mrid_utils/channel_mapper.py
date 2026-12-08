import numpy as np
from mrid_utils import com
import os
import matplotlib.pyplot as plt
from mplwidget import MplWidget
from scipy.spatial import cKDTree
import pandas as pd


def map_electrodes_main(fitted_points, mrid_dict, px_size = 25, channel_separation = 50, total_ch = 64):
    """
    Map electrode channels along the best-fit trajectory in MRI space given the mrid_dict
    """
    ## GET: channel_separation and total_ch and ask for ATLAS directory?
    last_ch_dist = com.get_dist_to_deepest_ch(mrid_dict)

    chs_mapped = 0
    ch_coords = []

    for i in range(len(fitted_points) - 1):
        bottom = fitted_points[-1 * i - 1, :]
        top = fitted_points[-1 * i - 2, :]

        dist = np.linalg.norm(top - bottom) * px_size
        if i == 0 and i != len(fitted_points) - 2:
            print("First (deepest) segment mapping")
            dist = dist + last_ch_dist
            nchannels = np.floor(dist / channel_separation).astype(int)
            if nchannels + chs_mapped < total_ch:
                nchannels = nchannels
            else:
                nchannels = total_ch - chs_mapped

            ch_coords_segment, _ = interpolate_channels(bottom, top, nchannels, offset=last_ch_dist, channel_separation=channel_separation)

        elif i == 0 and i == len(fitted_points) - 2:
            print("Only 2 patterns available, simply linear mapping")
            dist = dist + last_ch_dist
            nchannels = np.floor(dist / channel_separation).astype(int)
            print("Number channels between patterns: ")
            print(nchannels)
            nchannels = total_ch

            ch_coords_segment, _ = interpolate_channels(bottom, top, nchannels, offset=last_ch_dist, channel_separation=channel_separation)

        elif i == len(fitted_points) - 2 and i != 0:
            print("Last segment mapping")
            nchannels = total_ch - chs_mapped
            print("Remaining channels to be mapped: ")
            print(nchannels)
            ch_coords_segment, _ = interpolate_channels(bottom, top, nchannels, offset=0, channel_separation=channel_separation)

        else:
            nchannels = np.floor(dist / channel_separation).astype(int)
            if nchannels + chs_mapped < total_ch:
                nchannels = nchannels
            else:
                nchannels = total_ch - chs_mapped

            ch_coords_segment, _ = interpolate_channels(bottom, top, nchannels, offset=0, channel_separation=channel_separation)

        ch_coords.append(ch_coords_segment)
        print("Number of channels mapped in this segment: ")
        print(nchannels)
        chs_mapped = chs_mapped + nchannels
        print("Total channels mapped: ")
        print(chs_mapped)

    ch_coords = np.vstack(ch_coords)
    #print("Mapped channel coordinates: ")
    #print(ch_coords)
    return ch_coords


def map_electrodes_from_depths(fitted_points, mrid_dict, depth_um, px_size=25):
    """
    Places channels at absolute depths-from-tip (depth_um, micrometres,
    0 = deepest contact) along the FULL multi-segment fitted path, e.g.
    from a DXF-bent bundle's Bent_Stop[:, 1] column (electrode2geometry.
    python.geometry_core.bend_dxf_probe_geometry). Unlike
    map_electrodes_main (whose offset/remainder handling only carries
    across the first segment boundary), this walks one continuous
    cumulative arc length across every segment, so depth-from-tip stays
    correct everywhere.
    """
    last_ch_dist = com.get_dist_to_deepest_ch(mrid_dict)

    deepest, second_deepest = fitted_points[-1], fitted_points[-2]
    tip_unitvec = deepest - second_deepest
    tip_unitvec = tip_unitvec / np.linalg.norm(tip_unitvec)
    tip_point = deepest + (last_ch_dist / px_size) * tip_unitvec

    walk_points = np.vstack([tip_point[None, :], fitted_points[::-1]])
    seg_lengths_um = np.linalg.norm(np.diff(walk_points, axis=0), axis=1) * px_size
    cum_um = np.concatenate([[0.0], np.cumsum(seg_lengths_um)])

    depth_um = np.sort(np.asarray(depth_um, dtype=float))
    ch_coords = np.zeros((depth_um.shape[0], 3))
    for i, d in enumerate(depth_um):
        seg_idx = int(np.clip(np.searchsorted(cum_um, d, side='right') - 1, 0, len(walk_points) - 2))
        seg_len_um = seg_lengths_um[seg_idx]
        frac = 0.0 if seg_len_um == 0 else (d - cum_um[seg_idx]) / seg_len_um
        ch_coords[i, :] = walk_points[seg_idx] + frac * (walk_points[seg_idx + 1] - walk_points[seg_idx])

    return np.round(ch_coords).astype(int)


def interpolate_channels(bottom_coord, top_coord, nchannels, offset, channel_separation, px_size=25):
    """
    Interpolate channels with a fixed channel_separation between a bottom_coord (ventral) and a top_coord (dorsal)
    Returns the channel coordinates array
    """
    unitvec = top_coord - bottom_coord
    unitvec = unitvec / np.linalg.norm(unitvec)

    ch_coords = np.zeros((nchannels, 3))

    if offset > 0: #changed from bottom =
        bottom_coord = bottom_coord - (offset / px_size) * unitvec
    for i in range(nchannels):
        ch_coords[i, :] = np.round(bottom_coord + (i * unitvec * (channel_separation / px_size)))

    return (ch_coords).astype('int'), unitvec


def map_channels_to_atlas(ch_coord, fitted_mrid_points,moving_coordinates, fixed_coordinates, savepath,atlas,atlaslabelsdf,dwi,chMap=[],ca1_region_name="Cornu ammonis 1"):
    # Coronal slice to be plotted selector
    # temp_y = 0
    # To find the minima, 16bit gray-scale pixels
    minPixVal = 2e16

    num_channels = len(ch_coord)
    dwi1Dsignal = np.zeros((num_channels,))
    pyrCh = 9999
    regionNames = []
    regionNumbers = []
    pyrChIdx = 0
    pyr_coord = None
    pyrLyExists = False
    label_to_region = dict(zip(atlaslabelsdf["Labels"],atlaslabelsdf["Anatomical Regions"]))

    # fixed_coordinates (loaded from SAMRI's own fixed_img-indeces.npy) is
    # only ever produced by SAMRI's registration step, against whichever
    # atlas was selected AT THAT TIME -- every value in it is simply an
    # array position into that atlas' own grid. If the atlas passed in here
    # (atlas/atlaslabelsdf, chosen fresh in this dialog -- see core/
    # electrode_localization.py's get_atlas_points) is a different one --
    # e.g. this session was actually registered against a different atlas/
    # species -- those positions are meaningless for THIS atlas array:
    # either a raw IndexError (if atlas happens to be smaller along some
    # axis) or, worse, silently WRONG channel-to-region assignments with no
    # error at all (if atlas happens to be at least as large in every
    # dimension). Check explicitly and fail loudly with an actionable
    # message either way, rather than risking either of those.
    fixed_max_xyz = np.asarray(fixed_coordinates).max(axis=0).astype(int)
    if np.any(fixed_max_xyz >= np.array(atlas.shape)):
        raise ValueError(
            "This session's atlas<->MRI correspondence was built against a "
            f"different atlas grid ({tuple((fixed_max_xyz + 1).tolist())} voxels "
            f"or larger) than the one currently selected ({tuple(atlas.shape)} "
            "voxels). The atlas/species picked here must match whichever one "
            "this subject was actually SAMRI-registered against -- re-run SAMRI "
            "registration with the matching atlas selected to rebuild the "
            "correspondence.")

    tree = cKDTree(moving_coordinates)
    rows = []

    #with open(os.path.join(savepath, "channel_atlas_coordinates.txt"), 'w') as f:
#
    #    for idx, coord in enumerate(ch_coord):
    #        print(idx)
    #        atlasIdx=((moving_coordinates[:,0] == coord[0]) & (moving_coordinates[:,1] == coord[1]) & (moving_coordinates[:,2] == coord[2]))
    #        if fixed_coordinates[atlasIdx].any():
    #            print("Exact coordinate exists")
    #        else:
    #            print("no exact atlas coord")
    #            atlasIdx=((moving_coordinates[:,0]>=coord[0]-1) & (moving_coordinates[:,0]<=coord[0]+1) &
    #              (moving_coordinates[:,1] >=coord[1]-1) & (moving_coordinates[:,1] <=coord[1]+1) &
    #              (moving_coordinates[:,2]>= coord[2]-1) & (moving_coordinates[:,2] <= coord[2]+1)
    #                 )
#
    #        atlasCoord=fixed_coordinates[atlasIdx][0]
    #        print('Matched Coord at idx, coord',idx, coord,fixed_coordinates[atlasIdx],flush=True)

    #        x,y,z =atlasCoord.astype(int)
    #        label=atlas[x,y,z]
    #        anat_region=atlaslabelsdf["Anatomical Regions"][atlaslabelsdf["Labels"]==label].values[0]
    #        regionNames.append(anat_region)
##
    #        currPixVal = dwi[x,y,z]
    #        dwi1Dsignal[idx] = currPixVal
    #        if anat_region == "Cornu ammonis 1":
    #            pyrLyExists = True
    #            if currPixVal < minPixVal:
    #                minPixVal = currPixVal
    #                pyrCh = idx
    #                pyrChIdx = idx
##
    #        line="CH:"+str(idx)+" in "+anat_region+' Segment: '+str(label) + " atlas coord: " + str(atlasCoord)
    #        print('line for loop',line,flush=True)
    #        f.write(line)
    #        f.write('\n')
##
    #    # Writing the pyramidal channel
    #    line="CH:"+str(pyrCh)+" in pyramidal layer CA1"
    #    print(line,flush=True)
    #    f.write(line)
    #    f.write('\n')
#
    for idx, coord in enumerate(ch_coord):
        # Query several nearest neighbours; skip any that map to a clear label
        k = min(20, len(moving_coordinates))
        _, idx_nearest_list = tree.query(coord, k=k)
        idx_nearest_list = np.atleast_1d(idx_nearest_list)
        chosen = idx_nearest_list[0]
        for idx_nn in idx_nearest_list:
            cand_coord = fixed_coordinates[idx_nn]
            cx, cy, cz = cand_coord.astype(int)
            cand_label = atlas[cx, cy, cz]
            cand_region = label_to_region[cand_label]
            if 'clear' not in cand_region.lower():
                chosen = idx_nn
                break
        atlasCoord = fixed_coordinates[chosen]

        x, y, z = atlasCoord.astype(int)
        label = atlas[x, y, z]
        anat_region = label_to_region[label]
        regionNames.append(anat_region)
        regionNumbers.append(label)
        rows.insert(0, { #.append({
            "Channel ID": idx,
            "Channel": label,
            "Channel Label": anat_region,
            "Atlas x": atlasCoord[0],
            "Atlas y": atlasCoord[1],
            "Atlas z": atlasCoord[2],
        })
        df = pd.DataFrame(rows)
        excel_path = os.path.join(savepath, "channel_atlas_coordinates.xlsx")
        df.to_excel(excel_path, index=False)


        if dwi is not None:
            currPixVal = dwi[x, y, z]
            dwi1Dsignal[idx] = currPixVal
            if anat_region == ca1_region_name:
                pyrLyExists = True
                if currPixVal < minPixVal:
                    minPixVal = currPixVal
                    pyrChIdx = idx
                    pyr_coord = atlasCoord
                    #chMap.append(idx)


    atlasCoordinates_pkl = []
    for idx, coord in enumerate(fitted_mrid_points):
        dist, idx_nearest = tree.query(coord)
        atlasCoord = fixed_coordinates[idx_nearest]
        atlasCoordinates_pkl.append(atlasCoord)

    if pyrLyExists:
        plot_dwi_1D_cross_section(dwi1Dsignal,regionNames,pyrChIdx,num_channels,chMap=chMap,savepath=savepath)
        # record the pyramidal-layer channel as a final marker row in the Excel so
        # ephys can centre ripple detection on it (identified by Channel ID == -1)
        pyr_channel = chMap[pyrChIdx] if len(chMap) > pyrChIdx else pyrChIdx
        marker = {
            "Channel ID": -1,
            "Channel": pyr_channel,
            "Channel Label": "pyramidal layer CA1",
            "Atlas x": pyr_coord[0],
            "Atlas y": pyr_coord[1],
            "Atlas z": pyr_coord[2],
        }
        df = pd.concat([df, pd.DataFrame([marker])], ignore_index=True)
        df.to_excel(os.path.join(savepath, "channel_atlas_coordinates.xlsx"), index=False)


    return dwi1Dsignal,regionNames,regionNumbers,pyrLyExists,pyrChIdx,atlasCoordinates_pkl


def plot_dwi_1D_cross_section(dwi1Dsignal,regionNames,pyrChIdx,num_channels,chMap=None,savepath=None,mplwidget=None):
    pixelValues = dwi1Dsignal
    pixelValues = (pixelValues - np.min(pixelValues)) / (np.max(pixelValues) - np.min(pixelValues))
    if mplwidget is None:
        plot = MplWidget(dwi=True)
    else:
        plot = mplwidget
        plot.canvas.figure.clear()
    ax1 = plot.canvas.figure.add_subplot(111)
    #plt.figure(figsize=(25, 10))
    # Get unique categories and assign each a color
    unique_regions = list(set(regionNames))
    colors = plt.cm.get_cmap("tab10", len(unique_regions))  # Color map

    region_to_color = {region: colors(i) for i, region in enumerate(unique_regions)}
    # Plot line segments with color depending on region
    for i in range(len(pixelValues) - 1):
        region = regionNames[i]
        ax1.plot([i, i + 1], [pixelValues[i], pixelValues[i + 1]],
                 color=region_to_color[region], linewidth=2)

    # Optional: Add legend
    for region in unique_regions:
        ax1.plot([], [], color=region_to_color[region], label=region)

    ax1.axvline(x=pyrChIdx, color='red', linestyle='--', linewidth=2, label='Pyramidal Layer')
    ax1.set_xticks(np.linspace(0, num_channels - 1, num_channels))
    ax1.tick_params(axis="x", labelrotation=45)
    if chMap is None:
        chMap = range(num_channels)
    ax1.set_xticklabels(chMap)
    ax1.legend(title="Anatomical Region",fontsize=16,title_fontsize=16) #7
    ax1.set_xlabel("Channel Index")
    ax1.set_ylabel("Pixel Value")
    ax1.set_title("Pixel Values by Region")
    ax1.tick_params(axis='both', labelsize=16) #6
    ax1.grid(True)
    plot.canvas.draw()
    if savepath:
        plot.canvas.figure.savefig(os.path.join(savepath, "dwi_1D_cross_section.pdf"), dpi=2000)
