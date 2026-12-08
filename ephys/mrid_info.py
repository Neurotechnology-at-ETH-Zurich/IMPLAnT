# This Python file uses the following encoding: utf-8
from dataclasses import dataclass
import os
import numpy as np
import pandas as pd

@dataclass
class MRIDInfo:
    mrid_tags: list[str]
    totalatlasCoordinates_pkl: list[int]
    xml_group_idx: int
    mrid: str
    mrid_coordinates: list[int]


    @classmethod
    def from_file(cls, file_path: str,session_path:str,group_idx=0) -> "MRIDInfo":
        xml_group_idx=group_idx
        #session_path = os.path.dirname(os.path.dirname(file_path))

        mrid_tags,totalatlasCoordinates_pkl,mrid,mrid_coordinates = cls.get_mrid_tag(session_path,xml_group_idx)

        return cls(
            mrid_tags=mrid_tags,
            totalatlasCoordinates_pkl=totalatlasCoordinates_pkl,
            xml_group_idx=xml_group_idx,
            mrid=mrid,
            mrid_coordinates=mrid_coordinates,
        )


    @staticmethod
    def get_mrid_tag(session_path,xml_group_idx):
        analysed_dir = os.path.join(session_path,"analysed")
        mrid_tags = [f.name for f in os.scandir(analysed_dir) if f.is_dir()]

        # Manually-tagged shanks (ephys/manual_region_setup.py, used when a
        # session has no MRI-based localization) have no bead markers to have
        # gaussian_centers_3D.npy for, so there's no physical position to sort
        # tags by -- fall back to name order instead (manual entry writes tags
        # zero-padded, e.g. "shank_00", "shank_01", ... so this preserves the
        # intended shank order).
        has_bead_coords = all(
            os.path.exists(os.path.join(analysed_dir,mrid,"gaussian_centers_3D.npy"))
            for mrid in mrid_tags
        )

        mrid_coordinates = {}
        if has_bead_coords:
            for idx, mrid in enumerate(mrid_tags):
                coords = np.load(os.path.join(analysed_dir,mrid,"gaussian_centers_3D.npy"))
                print(mrid,flush=True)
                mrid_coordinates[mrid]=coords[0][0]
            #Atlas Coordinate System: RAS -> higher X = more Right
            mrid_coordinates = dict(sorted(mrid_coordinates.items(), key=lambda item: item[1], reverse=True))
        else:
            mrid_tags = sorted(mrid_tags)
            mrid_coordinates = {mrid: np.float64(len(mrid_tags) - i) for i, mrid in enumerate(mrid_tags)}
        mrid_tags = list(mrid_coordinates.keys())
        # get coordinates, set to 0 by default
        mrid = list(mrid_coordinates.keys())[xml_group_idx]  #'trio' #A->0

        totalatlasCoordinates_pkl =  []

        for mrid_tag in mrid_tags:
            points_electrodes_path = os.path.join(os.path.join(session_path,"analysed"),mrid_tag,'channel_atlas_coordinates.xlsx')
            points_data = pd.read_excel(points_electrodes_path,header=0)[['Atlas x','Atlas y','Atlas z']].values
            totalatlasCoordinates_pkl.append([points_data[0],points_data[-1]])

        return mrid_tags,totalatlasCoordinates_pkl,mrid,mrid_coordinates