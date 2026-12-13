# This Python file uses the following encoding: utf-8
"""Per-atlas constants and fetch metadata for every atlas IMPLAnT can use as
the active reference atlas (see mrid_utils/atlas_switch.py). Adding a new
atlas means adding one entry here -- everything else (coord_transform.py's
bregma/lambda lookups, ephys/visualisation3D.py's CA1 region lookups,
atlas_fetch.py/atlas_fetch_brainglobe.py's file presence checks) reads its
constants from whichever entry is active via paths_config._paths, rather
than from hardcoded literals.
"""
import os

ATLASES = {
    "whs_sd_rat": {
        "display_name": "WHS SD rat (MRI/DTI)",
        "source": "bundle",  # mrid_utils/atlas_fetch.py's existing GitHub-release bundle
        "subfolder": None,   # files sit directly in atlas_folder (back-compat with existing installs)
        "files": {
            "atlas_volume": "WHS_SD_rat_atlas_v4.nii.gz",
            "atlas_labels": "WHS_SD_rat_atlas_v4.label",
            "atlas_dwi": "WHS_SD_rat_DWI_v1.01.nii.gz",
            "atlas_template": "WHS_SD_rat_T2star_v1.01.nii.gz",
            "atlas_mask": "WHS_SD_v2_brainmask_bin.nii.gz",
        },
        "has_dwi": True,
        "label_format": "whs_legacy",
        "bregma_coords": [245, 652, 439],
        "lambda_coords": [243, 441, 463],
        "ca1_region_name": "Cornu ammonis 1",
    },
    "whs_sd_swc_female_rat": {
        "display_name": "WHS-aligned SWC female rat (microscopy)",
        "source": "brainglobe",
        "brainglobe_name": "whs_sd_swc_female_rat_39um",
        "subfolder": "whs_sd_swc_female_rat",  # converted files land in atlas_folder/<subfolder>/
        "files": {
            "atlas_volume": "annotation.nii.gz",
            "atlas_labels": "structures.label",
            "atlas_template": "reference.nii.gz",
            "atlas_mask": "mask.nii.gz",
        },
        "has_dwi": False,
        "label_format": "itk_snap",
        # BrainGlobeAtlas('whs_sd_swc_female_rat_39um').orientation reports
        # "asr", same as BrainGlobeAtlas('whs_sd_rat_39um') -- but its
        # annotation array is left-right MIRRORED relative to that plain WHS
        # atlas despite the identical reported orientation (confirmed by
        # comparing both atlases' native foreground masks directly: IoU is
        # 0.706 unflipped vs 0.880 flipped along the native "r" axis, and by
        # an exact voxel-for-voxel corpus-callosum-centroid match, to 8
        # significant figures, between IMPLAnT's existing raw
        # WHS_SD_rat_atlas_v4.nii.gz and this atlas once so flipped -- vs.
        # only a coarse/approximate match without it). This looks like a
        # packaging inconsistency specific to this one BrainGlobe atlas
        # (whs_sd_rat_39um needs no such extra flip to match the same raw
        # file exactly). atlas_fetch_brainglobe.py must map this atlas's
        # annotation/reference to orientation "rpi" (not "lpi", which is
        # what its own stated "asr" would naively imply) via
        # brainglobe_space.AnatomicalSpace to land in IMPLAnT's existing
        # voxel-index convention. Re-verify this if BrainGlobe ever
        # re-publishes a corrected version of this atlas.
        "brainglobe_target_orientation": "rpi",
        # Resampled into WHS's own coordinate grid at matching 39um
        # resolution (once correctly un-mirrored, see above), so bregma/
        # lambda land on the same voxel indices as WHS.
        "bregma_coords": [245, 652, 439],
        "lambda_coords": [243, 441, 463],
        # Verified directly against this atlas's own structures list: its
        # terminology reuses WHS's own id for this region (id 98 = "Cornu
        # ammonis 1") -- identical to the plain WHS atlas already used, so
        # no atlas-specific override was actually needed here.
        "ca1_region_name": "Cornu ammonis 1",
    },
    "mouse_dsurqe": {
        "display_name": "DSURQE mouse",
        "source": "dsurqe",  # mrid_utils/atlas_fetch_dsurqe.py
        "subfolder": "mouse_dsurqe",
        "files": {
            # 40um -- used for visualization, channel-to-region mapping, and
            # the trajectory-planning label overlay (same role WHS's own
            # ~39um files play). Converted from the plain, uncompressed
            # dsurqec_40micron*.nii files inside the mouse-brain-templates
            # package (see atlas_fetch_dsurqe.py).
            "atlas_volume": "DSURQE_40micron_labels.nii.gz",
            "atlas_labels": "DSURQE_40micron_labels.label",
            "atlas_template": "DSURQE_40micron_average.nii.gz",
            "atlas_mask": "DSURQE_40micron_mask.nii.gz",
            # 200um -- the exact dsurqec_200micron.nii/_mask.nii pair
            # vendored SAMRI's own pipeline already recognizes natively for
            # template="mouse" (samri/samri/pipelines/utils.py::select_
            # template). Comes from the SAME mouse-brain-templates tarball
            # as the 40um files above (not a separate source) -- confirmed
            # by direct affine comparison that both resolutions share an
            # identical physical origin/orientation (RAS, origin (-6.27,
            # -10.60, -7.88) mm, just 0.04mm vs 0.2mm spacing), i.e. they're
            # on the same physical grid. That's exactly what samri_main.py's
            # _do_registration/_build_fixed_moving_correspondence needs to
            # produce geometrically correct channel-to-region mapping when
            # registering at 200um but mapping onto the finer 40um grid.
            # Consumed only by the SAMRI-registration pin sites (samri_main.
            # py, trajectory_planning/registration_mri.py, core/electrode_
            # localization.py) via entry['files'].get('registration_
            # template'/'registration_mask', ...) -- every other atlas
            # (which has no such split) falls back to atlas_template/
            # atlas_mask there.
            "registration_template": "dsurqec_200micron.nii.gz",
            "registration_mask": "dsurqec_200micron_mask.nii.gz",
        },
        "has_dwi": False,
        "label_format": "itk_snap",
        # BREGMA: verified directly from the mouse-brain-templates_generator
        # pipeline's own source (code/dsurqec.sh) that produced these exact
        # files -- it contains, verbatim:
        #   # Set origin to Paxinos Bregma
        #   fslorient -setsform 0.04 0 0 -6.27  0 0.04 0 -10.6  0 0 0.04 -7.88  0 0 0 1 dsurqec_40micron.nii
        # https://github.com/IBT-FMI/mouse-brain-templates_generator/blob/master/code/dsurqec.sh
        # i.e. the maintainers deliberately set this file's NIfTI physical-
        # space origin (0,0,0) to bregma -- matches this file's own affine
        # exactly (confirmed by direct inspection when this atlas was added).
        # Bregma's voxel index is therefore wherever that affine maps
        # physical (0,0,0) to: solving phys = 0.04*voxel + translation for
        # voxel gives (6.27/0.04, 10.6/0.04, 7.88/0.04) = (156.75, 265, 197)
        # in RAS voxel-index order, rounded to (157, 265, 197). Axis-order
        # convention cross-checked against WHS's own bregma_coords/
        # lambda_coords below: both land within 1 voxel of physical R=0 (the
        # midline, as anatomically expected for both landmarks) under this
        # same (i,j,k)->(R,A,S) convention, and the resulting WHS bregma-
        # lambda distance (~8.3mm) matches published adult-rat values.
        "bregma_coords": [157, 265, 197],
        # LAMBDA: ESTIMATED, not atlas-measured -- no DSURQE-native lambda
        # landmark was found anywhere (atlas generation pipeline, DSURQE's
        # own docs, IBL's DSURQE<->Allen-CCF work, or IBT-FMI's own
        # StereotaXYZ implant-planning toolkit, which explicitly expects the
        # user to supply lambda empirically rather than shipping one).
        # Derived instead from a directly-measured, strain- and age-matched
        # literature value: Knight & Jang, "Age-related morphological
        # changes in the C57BL/6J mouse calvaria" (bioRxiv, posted
        # 2026-04-28, NOT YET PEER-REVIEWED), doi:10.64898/2026.04.24.720718
        # -- young-adult (2-3mo, matching DSURQE's own 12-week source mice)
        # C57BL/6J bregma-lambda distance: males 4.803+-0.155mm (n=89),
        # females 4.805+-0.121mm (n=80), i.e. ~4.80mm regardless of sex.
        # At this atlas's 0.04mm/voxel: 4.80/0.04 = 120 voxels, posterior
        # (i.e. subtracted from bregma's AP/j index) along the AP axis:
        #   R (mediolateral): same as bregma (157) -- solid, not just
        #     copied for convenience: lambda sits on the midline by
        #     definition, same as bregma.
        #   A (anteroposterior): 265 - 120 = 145 -- solid, backed by the
        #     measured distance above.
        #   S (dorsoventral): same as bregma (197) -- ASSUMED, not
        #     measured, and NOT well-justified: cross-checking against
        #     WHS's own bregma_coords/lambda_coords below (both atlas-
        #     measured, not estimated) shows its bregma and lambda are
        #     NOT at the same S index (they differ by ~0.94mm) -- "same
        #     DV height" is a real stereotaxic LEVELING convention (tilt
        #     a live animal's head until bregma/lambda both read the same
        #     manipulator Z), not a claim that they sit at the same height
        #     in a fixed atlas/average-skull coordinate frame. Revisit if
        #     a real DSURQE-specific lambda DV measurement ever turns up.
        "lambda_coords": [157, 145, 197],
        # Confirmed directly against dsurqe_labels.csv (inside the mouse-
        # brain-templates package): DSURQE splits CA1 into three sub-layers
        # (CA1Py = pyramidal, CA1Rad = radiatum, CA10r = oriens) rather than
        # one umbrella "CA1" region like WHS's "Cornu ammonis 1" -- CA1Py
        # (the pyramidal cell layer) is the correct analogue for this app's
        # existing CA1 lookups (ephys/visualisation3D.py's get_last_ca1_
        # channels etc. are specifically about pyramidal-layer channels; see
        # e.g. _compute_pyl_from_lfp). atlas_fetch_dsurqe.py's label
        # converter deliberately gives both hemisphere ids of CA1Py the
        # SAME name "CA1Py" (no left/right suffix), matching WHS's own
        # single-name-per-region convention, so this exact-match string
        # still works regardless of which hemisphere a channel falls in.
        "ca1_region_name": "CA1Py",
    },
    "macaque_nmt": {
        "display_name": "NMT v2.1 rhesus macaque (CHARM + SARM)",
        "species": "macaque",
        "source": "nmt",  # mrid_utils/atlas_fetch_nmt.py
        "subfolder": "macaque_nmt",
        # NIMH Macaque Template v2.1, symmetric, 0.25 mm; labels = level 6
        # (finest) of ARM, i.e. CHARM cortex + SARM subcortex. Cite:
        #   Jung B. et al. (2021) A comprehensive macaque fMRI pipeline and
        #     hierarchical atlas. NeuroImage 235:117997 (NMT v2, CHARM)
        #   Hartig R. et al. (2021) The Subcortical Atlas of the Rhesus
        #     Macaque (SARM) for neuroimaging. NeuroImage 235:117996
        "files": {
            "atlas_volume": "NMT_v2.1_sym_ARM6.nii.gz",
            "atlas_labels": "NMT_v2.1_sym_ARM6.label",
            "atlas_template": "NMT_v2.1_sym_SS.nii.gz",
            "atlas_mask": "NMT_v2.1_sym_brainmask.nii.gz",
            # the 0.5 mm version on the same physical grid, for SAMRI
            # registration (same role as DSURQE's 200 um pair)
            "registration_template": "NMT_v2.1_sym_05mm_SS.nii.gz",
            "registration_mask": "NMT_v2.1_sym_05mm_brainmask.nii.gz",
        },
        "has_dwi": False,
        "label_format": "itk_snap",
        # Primate stereotaxy measures from EAR-BAR ZERO (EBZ: the midline
        # point on the interaural line), in the Horsley-Clarke plane -- not
        # from bregma. NMT v2 is built in exactly that frame: its NIfTI
        # origin IS EBZ (README), with the volume already level in the
        # Horsley-Clarke plane. The two reference points every planning
        # step uses (stored under the bregma/lambda keys the code reads)
        # are therefore:
        #   origin ("bregma_coords"): EBZ. The affine maps physical (0,0,0)
        #     to voxel (127.5, 111, 32); the midline falls between voxels
        #     127 and 128, so 128 (x = +0.125 mm).
        #   second point ("lambda_coords"): 10 mm (40 voxels) straight
        #     POSTERIOR of EBZ, same height -- not an anatomical landmark,
        #     just what makes "origin -> second point" the true posterior
        #     axis of the Horsley-Clarke frame (the code takes the AP axis
        #     as bregma->lambda, i.e. pointing posterior).
        # So reported coordinates are standard EBZ coordinates.
        "bregma_coords": [128, 111, 32],
        "lambda_coords": [128, 71, 32],
        "reference_names": ("EBZ", "AP ref"),
        # ARM has no CA1 on its own: atlas_fetch_nmt.py names all of its
        # CA1-3 ids (anterior + posterior, both sides) this one name.
        "ca1_region_name": "CA1-3 (hippocampus)",
    },
    "marmoset_mbm": {
        "display_name": "MBM v3 common marmoset (Paxinos cortex + SAM subcortex)",
        "species": "marmoset",
        "source": "mbm",  # mrid_utils/atlas_fetch_mbm.py
        "subfolder": "marmoset_mbm",
        # Marmoset Brain Mapping v3 population template, 0.2 mm. Labels:
        # the 116 Paxinos cortical areas + the 249 SAM subcortical regions
        # (registered onto MBM by atlas_fetch_mbm.py); the rest of the
        # brain by tissue class. Cite:
        #   Liu C. et al. (2021) Marmoset Brain Mapping V3: Population
        #     multi-modal standard volumetric and surface-based templates.
        #     NeuroImage 226:117620 (CC BY-NC-ND 4.0)
        #   Liu C. et al. (2018) A digital 3D atlas of the marmoset brain
        #     based on multi-modal MRI. NeuroImage 169:106-116
        #   Paxinos labels: Marmoset Brain Architecture Project, CC BY-SA 4.0
        #   Saleem K.S. et al. (2024) The Subcortical Atlas of the Marmoset
        #     ("SAM") monkey based on high-resolution MRI and histology.
        #     Cerebral Cortex
        "files": {
            "atlas_volume": "MBMv3_paxinos_SAM_tissue.nii.gz",
            "atlas_labels": "MBMv3_paxinos_SAM_tissue.label",
            "atlas_template": "MBMv3_T2w_brain.nii.gz",
            "atlas_mask": "MBMv3_mask_brain.nii.gz",
            # 0.2 mm is already small (147 x 200 x 135): the same template
            # and mask serve for SAMRI registration
            "registration_template": "MBMv3_T2w_brain_reg.nii.gz",
            "registration_mask": "MBMv3_mask_brain_reg.nii.gz",
        },
        "has_dwi": False,
        "label_format": "itk_snap",
        # Same frame as macaque_nmt: ear-bar zero. Liu et al. 2021 put the
        # template origin at the midline, at the centre of the ear bars, in
        # the plane through the ear bars and eye bars (z = 0) -- the NIfTI
        # origin, voxel (73, 72, 18). Second point: 10 mm (50 voxels)
        # straight posterior at the same height.
        "bregma_coords": [73, 72, 18],
        "lambda_coords": [73, 22, 18],
        "reference_names": ("EBZ", "AP ref"),
        # SAM's CA1 (id 71), as atlas_fetch_mbm.sam_names names it
        "ca1_region_name": "CA1 subfield of hippocampus (CA1)",
    },
}

DEFAULT_ATLAS = "whs_sd_rat"


def reference_names(entry):
    """Display names of an atlas's two reference points (stored under the
    bregma_coords/lambda_coords keys): ('Bregma', 'Lambda') for rodents,
    e.g. ('EBZ', 'AP ref') for the macaque atlas."""
    return tuple(entry.get('reference_names', ("Bregma", "Lambda")))


def is_primate(entry):
    return entry.get('species') in ('macaque', 'marmoset')


def get_active_atlas_id(paths):
    return paths.get("active_atlas", DEFAULT_ATLAS)


def get_atlas_file_path(atlas_folder, entry, key):
    """Full path to entry['files'][key] (e.g. 'atlas_volume', 'atlas_labels',
    'registration_template', ...) under atlas_folder -- the ONE place this
    join happens, correctly accounting for entry['subfolder'] when the atlas
    keeps its converted files in a subdirectory rather than directly in
    atlas_folder (e.g. mouse_dsurqe, whs_sd_swc_female_rat). Every explicit-
    atlas call site (SAMRI registration, trajectory-planning label overlay,
    electrode-localization channel mapping) must use this instead of
    re-deriving the join inline -- os.path.join(atlas_folder, filename)
    alone silently 404s for any atlas with a subfolder while happening to
    work for WHS's own subfolder-less entry, which is exactly how that bug
    first shipped (each call site re-implemented the join and forgot the
    subfolder). mrid_utils/atlas_switch.py's own _file_path serves a
    different purpose (a subfolder-relative path stored into _paths, joined
    with atlas_folder later by its own readers) and is intentionally
    separate."""
    filename = entry['files'][key]
    return os.path.join(atlas_folder, entry['subfolder'], filename) if entry['subfolder'] \
        else os.path.join(atlas_folder, filename)


_REGISTRATION_ATLAS_MARKER = "atlas_id.txt"


def record_registration_atlas(session_registration_dir, atlas_id):
    """Records which atlas_id a session's registration folder (fixed_img-
    indeces.npy, output_Composite.h5) was actually built against -- written
    once, right after a successful SAMRI registration (samri_main.py's
    _do_registration). Read back by check_registration_atlas so every later
    consumer of that correspondence/transform data (trajectory planning's
    label overlay and bregma/lambda picking, electrode localization's
    channel-to-region mapping) can fail loudly and specifically on a
    mismatch, instead of either an incidental IndexError or -- worse --
    silently misinterpreting foreign correspondence data as if it were
    valid (see check_registration_atlas's own docstring for why an array-
    bounds check alone can't catch every case of this)."""
    with open(os.path.join(session_registration_dir, _REGISTRATION_ATLAS_MARKER), 'w') as f:
        f.write(atlas_id)


def check_registration_atlas(session_registration_dir, chosen_atlas_id):
    """Raises ValueError if this session was actually SAMRI-registered
    against a DIFFERENT atlas than chosen_atlas_id (see
    record_registration_atlas). This is the direct, positive answer to "was
    this session registered against this atlas" -- an array-bounds check on
    the correspondence data alone (mri_label_overlay.py's and channel_
    mapper.py's own guards) cannot always catch a mismatch: if the two
    atlases happen to share the same voxel grid size, indexing "succeeds"
    with silently WRONG data, no error at all. Call this FIRST, before any
    such indexing/transform math runs. No-ops (never raises) if no marker
    file exists at all -- an older session registered before this marker
    existed, back when WHS was the only atlas anyway."""
    marker_path = os.path.join(session_registration_dir, _REGISTRATION_ATLAS_MARKER)
    if not os.path.exists(marker_path):
        return
    with open(marker_path) as f:
        registered_atlas_id = f.read().strip()
    if registered_atlas_id and registered_atlas_id != chosen_atlas_id:
        registered_name = ATLASES.get(registered_atlas_id, {}).get('display_name', registered_atlas_id)
        chosen_name = ATLASES.get(chosen_atlas_id, {}).get('display_name', chosen_atlas_id)
        raise ValueError(
            f"This session was actually SAMRI-registered against "
            f"{registered_name!r}, but {chosen_name!r} is selected here. "
            "The atlas/species picked at each step must match whichever one "
            "this subject was actually registered against -- pick "
            f"{registered_name!r} to match, or re-run SAMRI registration "
            f"with {chosen_name!r} selected if that's what you actually want.")


def get_active_atlas(paths):
    return ATLASES[get_active_atlas_id(paths)]
