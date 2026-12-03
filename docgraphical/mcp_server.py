"""DocGraphical Native Model Context Protocol (MCP) Server.

Workspace-scoped tool surface over the SQLite graph
(``.docgraphical/docgraphical.db``), TOC slicing, and AST indexing.

Physical isolation
------------------
Every content tool takes a ``workspace`` + ``repo`` target and validates it
server-side (see ``docgraphical/access.py``):

  * ``docgraphical_workspaces`` — the ONLY tool that crosses workspaces.
    Lists workspaces and their repos (coordinates and counts, no content).
    Agents start here.
  * ``docgraphical_repo_info`` — TOC/file listing of one repo.
  * ``docgraphical_toc`` / ``_section`` / ``_search`` / ``_graph`` / ``_index``
    — operate strictly inside one repo; a path outside that repo is refused.

Agent onboarding
----------------
* Lock a single workspace per server with env
  ``DOCGRAPHICAL_ACTIVE_WORKSPACE``; then callers may omit ``workspace``.
  Two workspaces = two ``mcpServers`` entries, so an agent only ever sees
  the scope it is allowed to touch.
* Errors list the valid candidates ("Repository 'X' is not in workspace
  'Y'. Repositories: [...]. Call docgraphical_workspaces()."), which lets an
  agent self-correct in one round-trip without human help.
"""

from __future__ import annotations

import json
import sys

from docgraphical.parser import extract_toc, extract_section, search_doc, parse_headings
from docgraphical.db import index_repository, fetch_graph_data, get_db_path
from docgraphical.access import (
    AccessError, build_catalog, ensure_within_repo, list_workspace_repos,
    locked_workspace_id, norm_args, resolve_repo, resolve_workspace_id,
)


# ─── helpers ───────────────────────────────────────────────────────────────

def _dump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


def _target(kwargs):
    """Resolve (workspace_id, repo_realpath) from tool kwargs."""
    ws_id = resolve_workspace_id(kwargs.get("workspace"))
    repo = resolve_repo(kwargs.get("repo"), ws_id)
    return ws_id, repo


# ─── discovery tools ───────────────────────────────────────────────────────

def tool_workspaces() -> str:
    """List all workspaces and their repositories (coordinates only, no content).

    Call this FIRST: it tells you which `workspace` and `repo` values the
    other tools accept. Output: {locked_workspace, workspaces:[{id, repos:
    [{name, path, indexed, nodes, links}]}]}.
    """
    try:
        return _dump(build_catalog())
    except Exception as e:
        return f"Error listing workspaces: {e}"


def tool_repo_info(repo: str = "", workspace: str = "") -> str:
    """Inspect one repository: its markdown files and heading outlines (TOC).

    Use before `docgraphical_section` to learn valid `filePath` + `heading`
    values. `repo` accepts the path or name shown by docgraphical_workspaces().
    """
    try:
        ws_id, repo_path = _target({"workspace": workspace, "repo": repo})
        files = []
        for root, dirnames, filenames in __import__("os").walk(repo_path):
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d not in
                           ("node_modules", "dist", "build", "__pycache__")]
            for fn in filenames:
                if fn.lower().endswith((".md", ".markdown", ".mdown")):
                    fp = __import__("os").path.join(root, fn)
                    heads = []
                    try:
                        for h in parse_headings(fp):
                            heads.append({"line": h.line_number,
                                          "level": h.level, "title": h.title})
                    except Exception:
                        pass
                    files.append({"path": fp, "headings": heads[:80]})
        return _dump({"workspace": ws_id, "repo": repo_path,
                      "files": files[:400]})
    except AccessError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error in repo_info: {type(e).__name__}: {e}"


# ─── scoped content tools ──────────────────────────────────────────────────

def tool_toc(filePath: str = "", repo: str = "", workspace: str = "",
             format: str = "text") -> str:
    """Extract a Markdown file's Table of Contents with line anchors.

    Requires `repo` (see docgraphical_workspaces) and a `filePath` inside it.
    """
    try:
        _, repo_path = _target({"workspace": workspace, "repo": repo})
        real = ensure_within_repo(filePath, repo_path)
        return extract_toc(real, format_type=format)
    except AccessError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error in toc: {type(e).__name__}: {e}"


def tool_section(filePath: str = "", heading: str = "", repo: str = "",
                 workspace: str = "", includeSubsections: bool = True) -> str:
    """Extract the verbatim content of one heading section of a Markdown file.

    `filePath` must be inside `repo`; `heading` must match a heading from
    docgraphical_toc / docgraphical_repo_info.
    """
    try:
        _, repo_path = _target({"workspace": workspace, "repo": repo})
        real = ensure_within_repo(filePath, repo_path)
        return extract_section(real, heading, include_subsections=includeSubsections)
    except AccessError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error in section: {type(e).__name__}: {e}"


def tool_search(query: str = "", repo: str = "", workspace: str = "",
                filePath: str = "", limit: int = 30) -> str:
    """Search a repository's Markdown documents for a query (heading + line numbers).

    Searches the whole `repo` unless `filePath` (inside that repo) narrows it.
    Global cross-workspace search is intentionally unavailable: pick a repo
    from docgraphical_workspaces first.
    """
    try:
        _, repo_path = _target({"workspace": workspace, "repo": repo})
        scope = repo_path
        if (filePath or "").strip():
            scope = ensure_within_repo(filePath, repo_path)
        return search_doc(scope, query, max_results=limit)
    except AccessError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error in search: {type(e).__name__}: {e}"


def tool_graph(repo: str = "", workspace: str = "") -> str:
    """Retrieve a repository's knowledge graph (nodes/edges) from its SQLite DB."""
    try:
        _, repo_path = _target({"workspace": workspace, "repo": repo})
        try:
            data = fetch_graph_data(repo_path)
        except FileNotFoundError:
            return (f"Error: repository '{repo_path}' has no index yet. "
                    f"Call docgraphical_index with the same repo.")
        return _dump({
            "workspace": resolve_workspace_id(workspace),
            "repo": repo_path,
            "nodes_count": len(data["nodes"]),
            "links_count": len(data["links"]),
            "nodes": data["nodes"][:50],
            "sample_links": data["links"][:50],
        })
    except AccessError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error fetching graph: {e}"


def tool_index(repo: str = "", workspace: str = "") -> str:
    """Build/refresh a repository's SQLite AST index (.docgraphical/docgraphical.db).

    Only indexes the selected repo — never other workspaces' repositories.
    """
    try:
        _, repo_path = _target({"workspace": workspace, "repo": repo})
        res = index_repository(repo_path, incremental=True)
        return (f"Indexed {repo_path}: {res['files']} files "
                f"({res['parsed']} parsed, {res['skipped']} unchanged, "
                f"{res['removed']} removed), {res['nodes']} nodes, "
                f"{res['edges']} edges")
    except AccessError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error indexing repository: {e}"


# ─── tool specs ────────────────────────────────────────────────────────────
# Every content tool declares `workspace` + `repo`: agents discover targets
# via docgraphical_workspaces instead of guessing paths.

MCP_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "docgraphical_workspaces",
            "description": "List all workspaces and their repositories (coordinates only). Call FIRST to learn valid `workspace` and `repo` argument values for every other tool.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "docgraphical_repo_info",
            "description": "List a repository's Markdown files and heading outlines, so you can pick a valid filePath + heading for docgraphical_section.",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo": {"type": "string", "description": "Repository path or name from docgraphical_workspaces."},
                    "workspace": {"type": "string", "description": "Workspace id from docgraphical_workspaces. Optional when the server is locked to one workspace."}
                },
                "required": ["repo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "docgraphical_toc",
            "description": "Extract a Markdown file's Table of Contents with line anchors (saves context tokens). Requires a repo scope.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filePath": {"type": "string", "description": "Markdown file inside `repo`."},
                    "repo": {"type": "string", "description": "Repository path or name (see docgraphical_workspaces)."},
                    "workspace": {"type": "string", "description": "Workspace id. Optional when the server is locked to one workspace."},
                    "format": {"type": "string", "enum": ["text", "json"], "description": "'text' or 'json' (default text)."}
                },
                "required": ["filePath", "repo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "docgraphical_section",
            "description": "Extract the verbatim content of one heading section of a Markdown file, without reading the whole file. Requires a repo scope.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filePath": {"type": "string", "description": "Markdown file inside `repo`."},
                    "heading": {"type": "string", "description": "Exact heading title (H1-H6), as listed by docgraphical_toc."},
                    "repo": {"type": "string", "description": "Repository path or name (see docgraphical_workspaces)."},
                    "workspace": {"type": "string", "description": "Workspace id. Optional when locked."},
                    "includeSubsections": {"type": "boolean", "description": "Include subheadings under the section (default true)."}
                },
                "required": ["filePath", "heading", "repo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "docgraphical_search",
            "description": "Search a repository's Markdown documents for keywords, returning heading paths and line numbers. Scope is one repo; there is no global search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keywords, concepts, or terms (e.g. 'CVX 產線')."},
                    "repo": {"type": "string", "description": "Repository path or name (see docgraphical_workspaces)."},
                    "workspace": {"type": "string", "description": "Workspace id. Optional when locked."},
                    "filePath": {"type": "string", "description": "Optional: restrict to one file or subfolder inside `repo`."},
                    "limit": {"type": "integer", "description": "Maximum matches (default 30)."}
                },
                "required": ["query", "repo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "docgraphical_graph",
            "description": "Retrieve one repository's 3D knowledge graph (nodes, edges, cross-document links) from its SQLite index.",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo": {"type": "string", "description": "Repository path or name (see docgraphical_workspaces)."},
                    "workspace": {"type": "string", "description": "Workspace id. Optional when locked."}
                },
                "required": ["repo"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "docgraphical_index",
            "description": "Build/refresh one repository's SQLite AST index. Only touches the selected repo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo": {"type": "string", "description": "Repository path or name (see docgraphical_workspaces)."},
                    "workspace": {"type": "string", "description": "Workspace id. Optional when locked."}
                },
                "required": ["repo"]
            }
        }
    }
]

MCP_TOOL_HANDLERS = {
    "docgraphical_workspaces": tool_workspaces,
    "docgraphical_repo_info": tool_repo_info,
    "docgraphical_toc": tool_toc,
    "docgraphical_section": tool_section,
    "docgraphical_search": tool_search,
    "docgraphical_graph": tool_graph,
    "docgraphical_index": tool_index,
}


def execute_mcp_tool(tool_name: str, arguments: dict) -> str:
    """MCP dispatcher: normalizes argument aliases and enforces workspace scope."""
    handler = MCP_TOOL_HANDLERS.get(tool_name)
    if not handler:
        return (f"Error: Unknown MCP tool '{tool_name}'. Available: "
                f"{', '.join(sorted(MCP_TOOL_HANDLERS))}. "
                f"Start with docgraphical_workspaces().")
    try:
        return handler(**norm_args(arguments))
    except AccessError as e:
        return f"Error: {e}"
    except TypeError as e:
        return f"Error executing '{tool_name}' with arguments {arguments}: {e}"
    except Exception as e:
        return f"Execution error in '{tool_name}': {type(e).__name__}: {e}"


def run_mcp():
    """Start MCP Server using official MCP SDK (stdio transport)."""
    try:
        from mcp.server import MCPServer
    except ImportError:
        print(
            "Error: 'mcp' SDK is required to run the MCP server.\n"
            "Install it via: pip install mcp",
            file=sys.stderr
        )
        sys.exit(1)

    locked = locked_workspace_id()
    app = MCPServer("docgraph" + (f"-{locked}" if locked else ""))

    app.tool()(tool_workspaces)
    app.tool()(tool_repo_info)
    app.tool()(tool_toc)
    app.tool()(tool_section)
    app.tool()(tool_search)
    app.tool()(tool_graph)
    app.tool()(tool_index)

    app.run(transport="stdio")


if __name__ == "__main__":
    run_mcp()
