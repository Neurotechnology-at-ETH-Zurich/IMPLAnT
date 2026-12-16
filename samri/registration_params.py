# This Python file uses the following encoding: utf-8
"""
User-editable ANTs registration stages for Atlas Registration (SAMRI).

Without a saved config, nothing changes: SAMRI picks its stages exactly as it
always has (Translation -> Rigid -> Affine, plus SyN when "Elastic" is
ticked; Presurgery drops SyN), with the per-stage values from
samri/samri/pipelines/parameters_reg.json.

"Registration Parameters..." on the Atlas Registration tab opens
RegistrationParamsDialog, where each stage type can be enabled, ordered and
given its own antsRegistration parameters. Saving writes
<exe_dir>/registration_params.json; from then on those stages are sent with
the registration request (samri_input['registration_stages'/
'registration_globals']) and override the Elastic/Presurgery stage choice.
"Reset to Defaults" deletes the file and restores the original behaviour.

The model half (defaults, load/save, conversion to SAMRI's phase-dict
format) has no Qt dependency, so samri_worker.py's subprocess can use it.
"""
import copy
import json
import os

from paths_config import _data_dir

CONFIG_PATH = os.path.join(_data_dir, 'registration_params.json')
CONFIG_VERSION = 1

_PHASES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'samri', 'pipelines', 'parameters_reg.json')

# key, label, ANTs transform, GENERIC_PHASES entry its defaults come from,
# and the meaning of each value inside --transform <Name>[ ... ].
_LINEAR_PARAMS = ("Gradient step",)
STAGE_TYPES = (
    ('translation', "Translation", "Translation", 's_translation', _LINEAR_PARAMS),
    ('rigid', "Rigid", "Rigid", 'rigid', _LINEAR_PARAMS),
    ('similarity', "Similarity", "Similarity", 'similarity', _LINEAR_PARAMS),
    ('affine', "Affine", "Affine", 'affine', _LINEAR_PARAMS),
    ('syn', "Elastic (SyN)", "SyN", 'syn',
     ("Gradient step", "Update field variance (vox)", "Total field variance (vox)")),
    ('bsplinesyn', "Elastic (B-spline SyN)", "BSplineSyN", 'syn',
     ("Gradient step", "Update field mesh size", "Total field mesh size", "Spline order")),
)
STAGE_KEYS = tuple(s[0] for s in STAGE_TYPES)
_BY_KEY = {s[0]: s for s in STAGE_TYPES}

METRICS = ("MI", "Mattes", "CC", "MeanSquares", "Demons", "GC")
SAMPLING_STRATEGIES = ("None", "Regular", "Random")
SIGMA_UNITS = ("vox", "mm")
# --initial-moving-transform [fixed,moving,<n>]
INITIAL_TRANSFORMS = (
    (0, "Match geometric centres"),
    (1, "Match centres of mass"),
    (2, "Match image origins"),
)

# Only these keys of a stage reach the ANTs command; the "_comment_*"
# entries in parameters_reg.json are notes, not parameters.
PHASE_KEYS = (
    'transforms', 'transform_parameters', 'number_of_iterations', 'metric',
    'metric_weight', 'radius_or_number_of_bins', 'sampling_strategy',
    'sampling_percentage', 'convergence_threshold', 'convergence_window_size',
    'smoothing_sigmas', 'sigma_units', 'shrink_factors',
    'use_estimate_learning_rate_once', 'use_histogram_matching',
)

DEFAULT_GLOBALS = {
    'winsorize_lower_quantile': 0.005,
    'winsorize_upper_quantile': 0.995,
    'use_float': True,
    'initial_moving_transform_com': 0,
}

_BSPLINE_SYN_TRANSFORM_PARAMS = [0.1, 26, 0, 3]

# Value types inside --transform <Name>[ ... ] (nipype checks them): only
# B-spline SyN mixes in whole numbers (mesh sizes, spline order).
_TRANSFORM_PARAM_TYPES = {'bsplinesyn': (float, int, int, int)}


def transform_param_types(key):
    return _TRANSFORM_PARAM_TYPES.get(key, (float,) * len(transform_param_names(key)))


def _generic_phases():
    with open(_PHASES_JSON) as f:
        return json.load(f)['GENERIC_PHASES']


def default_stage_params(key):
    """One stage's antsRegistration values, as SAMRI uses them today."""
    _key, _label, transform, source, _tp_names = _BY_KEY[key]
    phase = _generic_phases()[source]
    params = {k: copy.deepcopy(phase[k]) for k in PHASE_KEYS if k in phase}
    params['transforms'] = transform
    if key == 'bsplinesyn':
        params['transform_parameters'] = list(_BSPLINE_SYN_TRANSFORM_PARAMS)
    if params.get('sampling_strategy') is None:
        params['sampling_strategy'] = "None"
    return params


def default_stage_order(elastic=True, presurgery=False):
    """The stages SAMRI's structural_registration() picks on its own."""
    if presurgery or not elastic:
        return ['translation', 'rigid', 'affine']
    return ['translation', 'rigid', 'affine', 'syn']


def default_config(elastic=True, presurgery=False):
    order = default_stage_order(elastic, presurgery)
    return {
        'version': CONFIG_VERSION,
        'stages': [
            {'key': key,
             'enabled': key in order,
             'order': order.index(key) + 1 if key in order else 0,
             'params': default_stage_params(key)}
            for key in STAGE_KEYS
        ],
        'globals': dict(DEFAULT_GLOBALS),
    }


def load_config(path=CONFIG_PATH):
    """The saved custom config, or None (use SAMRI's own defaults)."""
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            config = json.load(f)
    except (OSError, ValueError):
        return None
    if config.get('version') != CONFIG_VERSION:
        return None
    # Fill in anything an older/hand-edited file lacks.
    stages = {s.get('key'): s for s in config.get('stages', [])}
    filled = default_config()
    for stage in filled['stages']:
        saved = stages.get(stage['key'])
        if saved:
            stage['enabled'] = bool(saved.get('enabled'))
            stage['order'] = int(saved.get('order') or 0)
            stage['params'].update({k: v for k, v in saved.get('params', {}).items()
                                    if k in PHASE_KEYS})
            stage['params']['transforms'] = _BY_KEY[stage['key']][2]
    filled['globals'].update({k: v for k, v in config.get('globals', {}).items()
                              if k in DEFAULT_GLOBALS})
    return filled


def save_config(config, path=CONFIG_PATH):
    errors = validate_config(config)
    if errors:
        raise ValueError("\n".join(errors))
    with open(path, 'w') as f:
        json.dump(config, f, indent=2)


def reset_config(path=CONFIG_PATH):
    if os.path.exists(path):
        os.remove(path)


def enabled_stages(config):
    return sorted((s for s in config['stages'] if s['enabled']), key=lambda s: s['order'])


def stage_label(key):
    return _BY_KEY[key][1]


def transform_param_names(key):
    return _BY_KEY[key][4]


def summary(config):
    """e.g. 'Translation → Rigid → Affine → Elastic (SyN)'."""
    return " → ".join(stage_label(s['key']) for s in enabled_stages(config))


def validate_config(config):
    """Human-readable problems that would make antsRegistration fail."""
    errors = []
    stages = enabled_stages(config)
    if not stages:
        errors.append("Enable at least one registration stage.")
    orders = [s['order'] for s in stages]
    if len(set(orders)) != len(orders):
        errors.append("Each enabled stage needs its own order number.")
    for s in stages:
        p, name = s['params'], stage_label(s['key'])
        levels = {len(p['number_of_iterations']), len(p['shrink_factors']),
                  len(p['smoothing_sigmas'])}
        if len(levels) != 1:
            errors.append(
                f"{name}: iterations, shrink factors and smoothing sigmas need the "
                f"same number of levels (got {len(p['number_of_iterations'])}, "
                f"{len(p['shrink_factors'])} and {len(p['smoothing_sigmas'])}).")
        if any(v < 1 for v in p['shrink_factors']):
            errors.append(f"{name}: shrink factors must be 1 or more.")
        if len(p['transform_parameters']) != len(transform_param_names(s['key'])):
            errors.append(f"{name}: wrong number of transform parameters.")
        if not 0 < p['sampling_percentage'] <= 1:
            errors.append(f"{name}: sampling percentage must be between 0 and 1.")
    g = config['globals']
    if not 0 <= g['winsorize_lower_quantile'] < g['winsorize_upper_quantile'] <= 1:
        errors.append("Winsorize quantiles must satisfy 0 ≤ lower < upper ≤ 1.")
    return errors


def to_phases(config):
    """Enabled stages, in order, as SAMRI's GENERIC_PHASES-style dicts
    (what samri/samri/pipelines/nodes.py's structural_registration reads)."""
    phases = []
    for s in enabled_stages(config):
        p = copy.deepcopy(s['params'])
        p['transform_parameters'] = tuple(
            cast(v) for cast, v in zip(transform_param_types(s['key']), p['transform_parameters']))
        if p['sampling_strategy'] == "None":
            p['sampling_strategy'] = None
        phases.append(p)
    return phases


def request_fields(config):
    """What get_values() adds to samri_input (JSON-safe), or {} for defaults."""
    if config is None:
        return {}
    phases = to_phases(config)
    for p in phases:  # tuples -> lists for the JSON payload; nodes.py re-tuples
        p['transform_parameters'] = list(p['transform_parameters'])
    return {'registration_stages': phases,
            'registration_globals': dict(config['globals'])}


def preview_command(config, num_threads=4):
    """The antsRegistration command line these settings produce, built by
    the same structural_registration() SAMRI runs (with placeholder image
    paths), so it shows exactly what will be executed."""
    import tempfile
    import samri.samri_main  # noqa: F401 -- applies its antsRegistration cmdline patch
    from samri.samri.pipelines.nodes import structural_registration

    fields = request_fields(config)
    with tempfile.TemporaryDirectory() as tmp:
        fixed = os.path.join(tmp, 'atlas_template.nii.gz')
        moving = os.path.join(tmp, 'subject_scan.nii.gz')
        for p in (fixed, moving):
            open(p, 'w').close()
        node, _warp = structural_registration(
            template=fixed, name='preview', reference_template=fixed,
            num_threads=num_threads,
            custom_phases=fields['registration_stages'],
            ants_globals=fields['registration_globals'])
        node.inputs.moving_image = moving
        cmd = node.interface.cmdline
    return cmd.replace(tmp + os.sep, '')


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------

def _fmt_levels(values):
    return "x".join(f"{v:g}" for v in values)


def _parse_levels(text, cast):
    parts = [p.strip() for p in text.replace(',', 'x').split('x') if p.strip()]
    return [cast(p) for p in parts]


def RegistrationParamsDialog(parent, elastic=True, presurgery=False):
    """Built lazily so importing this module never needs Qt (the worker
    subprocess only uses the model functions above)."""
    from samri._registration_params_dialog import _Dialog
    return _Dialog(parent, elastic=elastic, presurgery=presurgery)
