# This Python file uses the following encoding: utf-8
"""The tools Claude sees (MCP tools/list). Standard library only, so the
MCP bridge can list them even while IMPLAnT is closed. Each name has a
handler in tools.py (TOOL_HANDLERS); test_claude_link.py checks the two
stay in step.
"""

SERVER_INSTRUCTIONS = """\
IMPLAnT is a desktop app for planning and checking electrode implants in
rodent and primate brains from MRI: atlas registration (SAMRI), trajectory
planning, post-op electrode localization and electrophysiology. These tools
drive the IMPLAnT window the user has open, live.

- Start with get_state. Actions that load data (open_recent_session,
  plan_on_atlas) only start the work and return at once; call get_state
  again to follow it. Loading can take from seconds to a minute.
- get_state lists any dialog open in IMPLAnT (e.g. 'Shank Setup', a
  'Replace current session?' question). Those are for the user: tell them
  what it asks and wait; don't try to work around it.
- Cursor coordinates are voxel indices, 1-based, as in IMPLAnT's own
  cursor boxes (x, y, z).
- screenshot sends an image of the user's data to Claude; use it when it
  helps the user, e.g. to check a registration or a region.
"""

_PAGES = ['home', 'samri', 'trajectory', 'localization', 'ephys']
_KINDS = ['trajectory', 'mri', 'manual_localization', 'samri', 'ephys', 'surgery', 'overlay']

TOOLS = [
    {
        'name': 'get_state',
        'title': 'Get IMPLAnT state',
        'description': (
            "What IMPLAnT shows right now: the page (home / samri = Atlas "
            "Registration / trajectory = Trajectory Planning / localization "
            "= Post-op Electrode Localization / ephys), whether it is busy "
            "loading, open dialogs waiting for the user, the loaded image "
            "(file, size in voxels, voxel size), the atlas, the trajectory "
            "planning step and reference points, and the cursor position "
            "with the atlas region under it."),
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'list_recent_sessions',
        'title': 'List recent sessions',
        'description': (
            "Sessions IMPLAnT opened recently, newest first, as in its "
            "'Open Recent Session' list. kind: trajectory (trajectory "
            "planning), mri (post-op localization image), samri (atlas "
            "registration, by animal ID), ephys, surgery (intraoperative "
            "plan), overlay. Omit kind for all. Each entry has the kind and "
            "index to pass to open_recent_session."),
        'inputSchema': {
            'type': 'object',
            'properties': {'kind': {'type': 'string', 'enum': _KINDS}},
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'open_recent_session',
        'title': 'Open a recent session',
        'description': (
            "Reopen a session from list_recent_sessions (kind + index). "
            "This replaces what is loaded for that process. It starts the "
            "load and returns; follow it with get_state. IMPLAnT may ask the "
            "user something on the way (e.g. Shank Setup for trajectory "
            "planning)."),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'kind': {'type': 'string', 'enum': _KINDS},
                'index': {'type': 'integer', 'minimum': 0},
            },
            'required': ['kind', 'index'],
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': False, 'destructiveHint': False},
    },
    {
        'name': 'list_atlases',
        'title': 'List atlases',
        'description': (
            "Atlases IMPLAnT knows (rat, mouse, macaque, marmoset): id, "
            "name, species, whether its files are already downloaded, and "
            "its reference point names (Bregma/Lambda for rodents, EBZ for "
            "primates)."),
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'plan_on_atlas',
        'title': 'Start trajectory planning on an atlas',
        'description': (
            "Start a trajectory planning session on an atlas template itself "
            "(no subject MRI), as File > Trajectory Planning > atlas space "
            "does. Reference points are set automatically. If the atlas "
            "isn't downloaded yet, IMPLAnT downloads it first (up to a few "
            "hundred MB) with a progress dialog. Starts and returns; follow "
            "with get_state."),
        'inputSchema': {
            'type': 'object',
            'properties': {'atlas_id': {'type': 'string', 'description': "an id from list_atlases"}},
            'required': ['atlas_id'],
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': True},
    },
    {
        'name': 'go_to',
        'title': 'Go to a page',
        'description': (
            "Show a page, like clicking the top bar, without starting or "
            "closing anything: home, samri (Atlas Registration), trajectory "
            "(Trajectory Planning), localization (Post-op Electrode "
            "Localization), ephys (Electrophysiology)."),
        'inputSchema': {
            'type': 'object',
            'properties': {'page': {'type': 'string', 'enum': _PAGES}},
            'required': ['page'],
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True},
    },
    {
        'name': 'set_cursor',
        'title': 'Move the cursor',
        'description': (
            "Move IMPLAnT's cursor (crosshair) to a voxel: x, y, z, 1-based, "
            "as in its cursor boxes; every view follows. Returns the new "
            "position and the atlas region there (trajectory planning)."),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'x': {'type': 'integer', 'minimum': 1},
                'y': {'type': 'integer', 'minimum': 1},
                'z': {'type': 'integer', 'minimum': 1},
            },
            'required': ['x', 'y', 'z'],
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True},
    },
    {
        'name': 'screenshot',
        'title': 'Screenshot',
        'description': (
            "A PNG of IMPLAnT as the user sees it: the whole window, or one "
            "view (axial, sagittal, coronal). Sends an image of the user's "
            "data to Claude."),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'target': {'type': 'string', 'enum': ['window', 'axial', 'sagittal', 'coronal'],
                           'default': 'window'},
            },
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': True},
    },
]

TOOL_NAMES = [t['name'] for t in TOOLS]
