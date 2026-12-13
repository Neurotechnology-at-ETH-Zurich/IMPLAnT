# Controlling IMPLAnT from Claude

Claude Desktop or Claude Code can see and drive a running IMPLAnT window. You ask in plain words, for example "start trajectory planning on the marmoset atlas and put the cursor 5 mm anterior of EBZ", and Claude calls IMPLAnT's tools while you watch the window update. Claude runs in its own app on your own Claude plan; IMPLAnT needs no account or API key.

## How it fits together

```
Claude Desktop / Claude Code
        │  MCP over stdio
        ▼
claude_link/mcp_stdio.py      (started by Claude's app; standard library only)
        │  JSON over 127.0.0.1, random token
        ▼
IMPLAnT  ─ claude_link/server.py → claude_link/tools.py   (Qt main thread)
```

- `claude_link/server.py` runs inside IMPLAnT, only while **Allow Claude to control IMPLAnT** is ticked (on the Home page or in the File menu). It listens on 127.0.0.1 only. A request is accepted only with the random token in `~/.implant/claude_link.json`, which is owner-only and rewritten each time the link is turned on. Your choice is remembered between starts.
- `claude_link/mcp_stdio.py` is what Claude's app starts. It lists the tools even while IMPLAnT is closed, and tells Claude to ask you to start IMPLAnT if it isn't reachable.
- Every tool runs on IMPLAnT's main thread. Loading a session or starting planning only *starts* the work, so the reply never waits on a dialog. Claude follows progress with `get_state`, which also lists any dialog that is waiting for you, such as Shank Setup. Answering dialogs stays with you.

## Tools

| Tool | What it does |
|---|---|
| `get_state` | Current page, whether IMPLAnT is busy, open dialogs, loaded image (file, size, voxel size), atlas, trajectory step, reference points (Bregma/Lambda or EBZ), cursor and the atlas region under it, and the cursor's offset from the reference point in mm. |
| `list_recent_sessions` | The *Open Recent Session* list, by kind. |
| `open_recent_session` | Reopen one of those sessions. |
| `list_atlases` | Atlases, species, whether downloaded, reference point names. |
| `plan_on_atlas` | Start trajectory planning on an atlas template (downloads the atlas first if needed). |
| `go_to` | Show Home, Atlas Registration, Trajectory Planning, Post-op Electrode Localization or Electrophysiology, without opening or closing anything. |
| `set_cursor` | Move the cursor to a voxel (x, y, z, 1-based, as in IMPLAnT's cursor boxes). |
| `screenshot` | The window or one slice view as a PNG. This sends an image of your data to Claude. |

The cursor's mm offset is measured along the image axes (+right, +anterior, +up). For atlas-space planning these are stereotaxic axes. For a subject MRI they are not corrected for head tilt; IMPLAnT's own planning readouts do that correction.

## Setup

1. In IMPLAnT, tick **Allow Claude to control IMPLAnT** in the Home page's *Control IMPLAnT from Claude* box, or **File › Allow Claude to Control IMPLAnT** (the same setting). The box's **Setup Instructions…** button shows steps 2 and 3 with this computer's paths filled in, and has buttons to copy the command and the config.
2. Register the MCP server with your Claude app. The bridge needs only Python 3.8+ and the standard library, so any `python3` works. The examples use IMPLAnT's conda environment.

**Claude Code** (from any folder; `--scope user` makes it available in all your projects):

```bash
claude mcp add --scope user implant -- /path/to/envs/implant/bin/python /path/to/IMPLAnT/claude_link/mcp_stdio.py
```

**Claude Desktop**: add this to `claude_desktop_config.json`, then restart Claude Desktop. The file is at `~/Library/Application Support/Claude/` on macOS and `%APPDATA%\Claude\` on Windows; *Settings › Developer › Edit Config* opens it.

```json
{
  "mcpServers": {
    "implant": {
      "command": "/path/to/envs/implant/bin/python",
      "args": ["/path/to/IMPLAnT/claude_link/mcp_stdio.py"]
    }
  }
}
```

3. Ask Claude something like "What is IMPLAnT showing?" It should call `get_state`.

Claude's app asks you before each tool call unless you allow a tool permanently. Leave `screenshot` on ask if your data shouldn't leave the machine.

## Adding a tool

1. Describe it in `claude_link/tool_specs.py`: name, description and JSON schema. The description is what Claude reads to decide when to call the tool.
2. Implement it in `claude_link/tools.py` as `handler(mw, args) -> [content items]`, and add it to `TOOL_HANDLERS`. Raise `ToolError` for a message Claude should see. If it can open a modal dialog, queue it with `QTimer.singleShot(0, ...)` and return straight away.
3. `tests/test_claude_link.py` checks that the specs and handlers match.

## Troubleshooting

- **"IMPLAnT isn't reachable"**: IMPLAnT isn't running, or the menu item is off. Tick it and ask again; there's no need to restart Claude.
- **Claude doesn't show the tools**: check the path in the config, then look at the MCP log. In Claude Code, run `claude mcp list`. In Claude Desktop, open *Settings › Developer*; the bridge logs to stderr, prefixed `[implant-mcp]`.
