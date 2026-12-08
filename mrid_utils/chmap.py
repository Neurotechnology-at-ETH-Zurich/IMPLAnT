from mrid_utils import handlers
import numpy as np
import math
from scipy.optimize import minimize
from mrid_utils import channel_mapper, gauss_aux, barcode, com
import os
import pandas as pd

# TODO: Henriette, you can incorporate this main function into your pipeline as you wish. I am only putting it here to show you the flow
#def main(mrid, savepath, sessionpath, root, weighted_loss_f="density", bundle_start=0, map_channels_boolean=True, px_size=25):


def main(mrid_dict,mrid, savepath, sessionpath,atlas,atlaslabelsdf,dwi,t2s,mask,fixed_coordinates,moving_coordinates,channel_separation, total_ch, chMap_file,weighted_loss_f="density", bundle_start=0, map_channels_boolean=True, px_size=25, channel_depths_um=None, ca1_region_name="Cornu ammonis 1"):
    """
    Localizes the electrode channels. Takes input;
    mrid_dict: from pkl file
    filename:
    mrid:
    savepath:
    sessionpath:
    transformation:
    """ 
    gaussian_centers_coronal, contrast_intensities_coronal, \
    gaussian_centers_sagittal, contrast_intensities_sagittal, \
    gaussian_centers_axial, contrast_intensities_axial, \
    gaussian_sigmas_coronal, gaussian_sigmas_sagittal = handlers.get_gaussian_centers(sessionpath, mrid)

    gaussian_centers_3d = gauss_aux.combine_gauss_centers_3D(gaussian_centers_coronal,
                                                    contrast_intensities_coronal,
                                                    gaussian_centers_sagittal,
                                                    contrast_intensities_sagittal,
                                                    gaussian_centers_axial,
                                                    contrast_intensities_axial,
                                                    savepath)

    fitted_points,fit_res = register_bundle(gaussian_centers_3d, mrid_dict[mrid], bundle_start, weighted_loss_f=weighted_loss_f,
                                           visualization=True, px_size=px_size)

    np.save(os.path.join(savepath, "fitted_mrid_points.npy"), fitted_points)
    np.save(os.path.join(savepath, "bundle_fit_diagnostics.npy"),
    np.array([fit_res.fun, float(fit_res.success), fit_res.nit]))

    if map_channels_boolean:
        # Mapping the channels to physical coordinate indeces (integers) in MRI space
        if channel_depths_um is not None:
            # User-defined (DXF-bent) per-channel absolute depths from the
            # probe tip, instead of channel_separation/total_ch's uniform
            # spacing -- see channel_mapper.map_electrodes_from_depths.
            ch_coords = channel_mapper.map_electrodes_from_depths(fitted_points, mrid_dict[mrid], channel_depths_um, px_size)
        else:
            ch_coords = channel_mapper.map_electrodes_main(fitted_points, mrid_dict[mrid],px_size,channel_separation,total_ch)
        np.save(os.path.join(savepath, "channel_mri_coordinates.npy"), ch_coords)

        #moving_coordinates = np.load(moving_idx_path)
        #fixed_coordinates = np.load(fixed_idx_path)

        # Mapping the channel coordinates to the Atlas space
        if chMap_file is None:
            #extract chMap from file
            chMap = np.arange(len(ch_coords))
        else:
            #extract chMap from file
            chMap = []

        dwi1Dsignal,regionNames,regionNumbers,CA1,pyrChIdx,atlasCoordinates_pkl = channel_mapper.map_channels_to_atlas(ch_coords, fitted_points, moving_coordinates, fixed_coordinates, savepath,atlas,atlaslabelsdf,dwi,ca1_region_name=ca1_region_name) #,chMap)
        np.save(os.path.join(savepath, "dwi_1D_cross_section_pixel_values.npy"), dwi1Dsignal)

    if gaussian_sigmas_sagittal.any():
        max_sigmas = np.maximum(gaussian_sigmas_coronal, gaussian_sigmas_sagittal)
    else:
        max_sigmas = gaussian_sigmas_coronal

    ref_barcodes = ["duo", "trio", "quad", "penta"]
    barcode_reconstructed, ticks, tickLabels = barcode.gen_barcode_mrid(max_sigmas * 2 * px_size, com.get_dist(gaussian_centers_3d, px_size))
    probs, similarities, sigma = barcode.barcode_probability(ref_barcodes, test_array=barcode_reconstructed[0, :], mrid_dict=mrid_dict)

    np.save(os.path.join(savepath, "ref_barcodes.npy"), np.asarray(ref_barcodes))
    np.save(os.path.join(savepath, "barcode_reconstructed.npy"),np.asarray(barcode_reconstructed))

    # --- SAVING BARCODE MATCHING RESULTS
    df = pd.DataFrame({
        "mrid": ref_barcodes,
        "probabilities": probs,
        "similarities": similarities
    })
    # Save to Excel
    df.to_excel(os.path.join(savepath, "barcode-results.xlsx"), index=False)

    # Detecting the type of MRID
    mrid_detected = ref_barcodes[np.argmax(probs)]

    barcode_r = [barcode_reconstructed, ticks, tickLabels]

    c2c = gauss_aux.get_centomass(mrid_dict[mrid_detected]["dimensions"], mrid_dict[mrid_detected]["intersegment_distances"])[0]
    barcode_design, ticks2, tickLabels2 = barcode.gen_barcode_mrid(mrid_dict[mrid_detected]["dimensions"][:,-1], c2c)
    barcode_d = [barcode_design, ticks2, tickLabels2]

    return fitted_points,regionNames,regionNumbers,df,barcode_r,barcode_d,CA1,dwi1Dsignal,pyrChIdx,chMap,atlasCoordinates_pkl,bool(fit_res.success)


def register_bundle(gaussian_centers_3d, mrid_dict, bundle_start, weighted_loss_f, visualization=False, px_size=25):
    # gaussian_centers_3d = np.load(os.path.join(analysedpath, mrid_type, "3D-gaussian-centers-mrid.npy"))
    print('bundlestart ', bundle_start)
    mrid_design_dist, mrid_design_points, pattern_lengths, ionp_amount = handlers.get_mrid_dimensions(mrid_dict, bundle_start)
    loss_f_weights = np.ones_like(pattern_lengths)

    if weighted_loss_f == "density":
        loss_f_weights = ionp_amount / pattern_lengths

    elif weighted_loss_f == "length":
        loss_f_weights = pattern_lengths

    elif weighted_loss_f == "iopn_amount":
        loss_f_weights = ionp_amount

    res = pointsetreg(gaussian_centers_3d, mrid_design_dist, loss_f_weights, px_size)

    #reg_results = res.x
    #print("Registration resulsts: ")
    #print(reg_results)
    fitted_mrid_points = get_fitted_points(res, mrid_design_dist, px_size)

    # filename = "fitted_mrid_points.npy"
    # np.save(os.path.join(analysedpath, mrid_type, filename), fitted_mrid_points)

    return fitted_mrid_points,res


def pointsetreg(gaussian_centers_3d, pattern_dist, pattern_lengths, px_size=25):
    """
    Registers bundle to the measured Gaussian centers in 3D.
    """
    pInit = gaussian_centers_3d[0]
    sph_coord_gaussian_centers = get_spherical_coord(gaussian_centers_3d)
    x_init = np.append(pInit, sph_coord_gaussian_centers[:, 1:].flatten())


    res = minimize(bundle_fit3d_loss, x_init, method='BFGS',
                   args=(gaussian_centers_3d, pattern_dist / px_size, pattern_lengths))

    return res


def get_spherical_coord(cart_coord):
    xyz_list = np.diff(cart_coord, axis=0)
    sph_coord = np.zeros_like(xyz_list)

    for i, xyz in enumerate(xyz_list):
        xy = xyz[0] ** 2 + xyz[1] ** 2
        sph_coord[i, 0] = np.sqrt(xy + xyz[2] ** 2)
        sph_coord[i, 1] = np.arctan2(np.sqrt(xy), xyz[2])  # for elevation angle defined from Z-axis down
        sph_coord[i, 2] = np.arctan2(xyz[1], xyz[0])

    return sph_coord


def bundle_fit3d_loss(x, *args):
    """
    The function to be minimized when registering the point-set
    """

    xfit = x[0]
    yfit = x[1]
    zfit = x[2]

    mriPoints = args[0]
    pattern_dists = args[1]
    pattern_lengths = args[2]
    inverse_lengths = 1 / pattern_lengths
    weights = inverse_lengths / np.sum(inverse_lengths)
    d = []
    for i, mriPoint in enumerate(mriPoints):
        mriX, mriY, mriZ = mriPoint
        if i == 0:
            err_d = np.sqrt((mriX - xfit) ** 2 + (mriY - yfit) ** 2 + (mriZ - zfit) ** 2)
            err_d_weighted = err_d * weights[i]
            d.append(err_d_weighted)
            # d.append(np.sqrt((mriX-xfit)**2 + (mriY-yfit)**2 + (mriZ-zfit)**2))
        else:
            r = pattern_dists[i - 1]
            theta = x[2 * i + 1]
            gamma = x[2 * i + 2]

            xfit = xfit + r * math.sin(theta) * math.cos(gamma)
            yfit = yfit + r * math.sin(theta) * math.sin(gamma)
            zfit = zfit + r * math.cos(theta)

            err_d = np.sqrt((mriX - xfit) ** 2 + (mriY - yfit) ** 2 + (mriZ - zfit) ** 2)
            err_d_weighted = err_d * weights[i]
            d.append(err_d_weighted)
            # d.append(np.sqrt((mriX-xfit)**2 + (mriY-yfit)**2 + (mriZ-zfit)**2))

    d = np.array(d)
    return np.sum(d)

def get_fitted_points(reg_result, pattern_dist, px_size=25):
    """
    Calculates the fitted point coordinates given the registration results and MRID dimensions.
    """
    x = reg_result.x

    p1 = [x[0], x[1], x[2]]
    points = [p1]

    num_points = (len(x) - 3) / 2

    for i in range(int(num_points)):
        theta = x[2 * i + 3]
        gamma = x[2 * i + 4]
        # print(points[i])
        xprev, yprev, zprev = points[i]
        r = pattern_dist[i] / px_size

        newX = xprev + r * math.sin(theta) * math.cos(gamma)
        newY = yprev + r * math.sin(theta) * math.sin(gamma)
        newZ = zprev + r * math.cos(theta)

        newP = [newX, newY, newZ]
        points.append(newP)

    points = np.array(points)

    return points
