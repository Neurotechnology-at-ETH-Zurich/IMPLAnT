# This Python file uses the following encoding: utf-8
"""Let Claude (Claude Desktop / Claude Code) drive a running IMPLAnT.

Two halves, talking over a local socket:

- server.py (inside IMPLAnT, Qt): a QTcpServer on 127.0.0.1 that runs tool
  calls (tools.py) on the Qt main thread. Off until the user turns on
  File > Allow Claude to Control IMPLAnT.
- mcp_stdio.py (started by Claude's app): a Model Context Protocol server
  over stdio that lists the tools (tool_specs.py) and forwards each call
  to the running app.

protocol.py holds what both share: where the connection file lives and
how a request/response looks. tool_specs.py and protocol.py use only the
standard library, so mcp_stdio.py runs without Qt or VTK.
"""
