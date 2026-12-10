"""MCP server for qrag.

Implements the Model Context Protocol over JSON-RPC / stdio.
"""

import datetime
import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import api as _api
from .config import load_global, CACHE_DIR

_LOG_DIR = Path.home() / ".qrag" / "logs"

# Session-scoped database selection (AD-17). Lives only in this process's
# memory: stdio MCP transport spawns one server process per agent session,
# so the process boundary already is the session boundary — no session-ID
# scheme is needed. `_session_dbs=None` means "use the full global active
# set"; a non-None value is a user-narrowed subset of it.
_session_dbs: list[str] | None = None
_session_scoped: bool = False


def _log_error(message: str) -> None:
    """Append an error entry to ~/.qrag/logs/mcp_errors.log (never raises)."""
    try:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        with open(_LOG_DIR / "mcp_errors.log", "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {message}\n")
    except Exception:
        pass


def _error_response(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _global_active_versions() -> list[str]:
    """The durable, CLI-managed candidate pool (`qrag ai active ...`)."""
    cfg = load_global()
    return cfg.get("active_versions", [])


def _effective_versions() -> list[str]:
    """Session-narrowed subset if set, else the full global active set."""
    global_versions = _global_active_versions()
    if _session_dbs is None:
        return global_versions
    return [v for v in _session_dbs if v in global_versions]


def _excluded_active_dbs() -> list[str]:
    """Globally active versions currently excluded by session narrowing."""
    if _session_dbs is None:
        return []
    global_versions = _global_active_versions()
    return [v for v in global_versions if v not in _session_dbs]


def _scope_meta() -> dict:
    """Fields appended to search results: fallback-suggestion + first-use nudge.

    The server does no relevance matching of its own (AD-17) — it only
    surfaces which globally active DBs are excluded from the current
    session; the skill instructs the LLM to judge relevance itself.
    """
    meta: dict = {}
    excluded = _excluded_active_dbs()
    if excluded:
        meta["excluded_active_dbs"] = excluded
    if not _session_scoped:
        global_versions = _global_active_versions()
        if len(global_versions) > 1:
            meta["scope_hint"] = (
                f"Session not yet scoped — {len(global_versions)} databases "
                "available via list_databases()"
            )
    return meta


def _get_active_dbs() -> tuple[list[Path], list[Path]]:
    """Return (code_dbs, docs_dbs) for all effective versions that exist on disk."""
    versions = _effective_versions()
    if not versions:
        raise RuntimeError(
            "No active versions set. Run `qrag ai active <version>` first."
        )

    code_dbs = [p for v in versions if (p := CACHE_DIR / v / "code.db").exists()]
    docs_dbs = [p for v in versions if (p := CACHE_DIR / v / "docs.db").exists()]

    if not code_dbs and not docs_dbs:
        raise RuntimeError(
            f"No databases found for active versions: {versions}. "
            "Download them first with `qrag hub download <version>`."
        )

    return code_dbs, docs_dbs


def list_databases_impl() -> dict:
    """List the globally active databases, for checklist rendering by the LLM."""
    return {"databases": _api.list_databases(cache_dir=CACHE_DIR)}


def set_active_databases_impl(versions: list[str]) -> dict:
    """Narrow the current session to a subset of the globally active DBs."""
    global _session_dbs, _session_scoped

    if not versions:
        raise ValueError("versions must be a non-empty list")

    global_versions = _global_active_versions()
    unknown = [v for v in versions if v not in global_versions]
    if unknown:
        raise ValueError(
            f"Unknown version(s) not in the globally active set: {unknown}. "
            f"Globally active versions: {global_versions}"
        )

    _session_dbs = list(dict.fromkeys(versions))  # dedupe, preserve order
    _session_scoped = True
    return {"active_databases": _session_dbs}


def reset_active_databases_impl() -> dict:
    """Clear the session narrowing, reverting to the full global active set."""
    global _session_dbs, _session_scoped
    _session_dbs = None
    _session_scoped = True
    return {"active_databases": _global_active_versions()}


def search_code_impl(query: str) -> dict:
    """Hybrid BM25 + semantic search across all session-scoped active code databases."""
    code_dbs, _ = _get_active_dbs()
    results = _api.fanout_search_code(
        code_dbs,
        query,
        top_k=10,
        on_error=lambda db, e: _log_error(f"search_code fan-out error ({db}): {e}"),
    )
    return {"results": results, **_scope_meta()}


def search_docs_impl(query: str) -> dict:
    """Hybrid BM25 + semantic search across all session-scoped active docs databases."""
    _, docs_dbs = _get_active_dbs()
    results = _api.fanout_search_docs(
        docs_dbs,
        query,
        top_k=10,
        on_error=lambda db, e: _log_error(f"search_docs fan-out error ({db}): {e}"),
    )
    return {"results": results, **_scope_meta()}


def get_page_context_impl(
    doc_name: str,
    page_number: int,
    padding_pages: int = 0,
) -> dict:
    """Retrieve contiguous PDF pages (or doc_sections fallback) around `page_number`."""
    if not doc_name or not str(doc_name).strip():
        raise ValueError("doc_name must be a non-empty string")
    if int(page_number) < 1:
        raise ValueError("page_number must be >= 1")

    _, docs_dbs = _get_active_dbs()
    if not docs_dbs:
        return {"error": "No active docs databases found", **_scope_meta()}

    res = _api.fanout_get_page_context(
        docs_dbs,
        doc_name=doc_name,
        page_number=int(page_number),
        padding_pages=int(padding_pages),
    )
    if res is not None:
        return {**res, **_scope_meta()}

    return {
        "error": f"No pages found for '{doc_name}' around page {page_number}",
        **_scope_meta(),
    }


def lookup_register_impl(
    address: str | None = None,
    soc: str | None = None,
    register_name: str | None = None,
    base_address: str | None = None,
    offset: str | None = None,
    value: str | None = None,
) -> dict:
    """Look up hardware register definitions by physical address, base+offset, or name."""
    code_dbs, docs_dbs = _get_active_dbs()
    payload = _api.fanout_lookup_register(
        code_dbs,
        docs_dbs,
        address=address,
        soc=soc,
        register_name=register_name,
        base_address=base_address,
        offset=offset,
        value=value,
        on_error=lambda db, e: _log_error(f"lookup_register error ({db}): {e}"),
    )
    return {**payload, **_scope_meta()}


_BATCH_ALLOWED_TOOLS = {
    "search_code",
    "search_docs",
    "get_symbol_definition",
    "list_symbols",
    "lookup_register",
    "get_page_context",
}
_BATCH_MAX_QUERIES = 20


def batch_query_impl(queries: list[dict]) -> dict:
    """Execute multiple read-only qrag queries in one MCP round-trip."""
    if not isinstance(queries, list) or not queries:
        raise ValueError("queries must be a non-empty list of {tool, args} objects")
    if len(queries) > _BATCH_MAX_QUERIES:
        raise ValueError(f"batch_query supports at most {_BATCH_MAX_QUERIES} queries per call")

    results: list[dict | None] = [None] * len(queries)

    def _run_one(idx: int, item: dict) -> tuple[int, dict]:
        if not isinstance(item, dict):
            return idx, {"index": idx, "error": "Each query item must be an object"}
        tool_name = item.get("tool")
        args = item.get("args") or {}
        if tool_name not in _BATCH_ALLOWED_TOOLS:
            return idx, {
                "index": idx,
                "tool": tool_name,
                "error": f"Unsupported batch tool '{tool_name}'. Allowed: {sorted(_BATCH_ALLOWED_TOOLS)}",
            }
        if not isinstance(args, dict):
            return idx, {"index": idx, "tool": tool_name, "error": "args must be an object"}
        try:
            out = TOOLS[tool_name]["impl"](**args)
            return idx, {"index": idx, "tool": tool_name, "result": out}
        except Exception as e:
            return idx, {"index": idx, "tool": tool_name, "error": str(e)}

    with ThreadPoolExecutor(max_workers=min(len(queries), 8)) as pool:
        futs = [pool.submit(_run_one, idx, q) for idx, q in enumerate(queries)]
        for fut in as_completed(futs):
            idx, res = fut.result()
            results[idx] = res

    return {"results": results, **_scope_meta()}


def get_symbol_definition_impl(symbol: str) -> dict:
    """Get the exact definition of a symbol, searching session-scoped active code databases."""
    code_dbs, _ = _get_active_dbs()
    if not code_dbs:
        return {"error": "No active code databases found", **_scope_meta()}

    result = _api.fanout_get_symbol(code_dbs, symbol)
    if result is not None:
        return {**result, **_scope_meta()}

    return {"error": f"Symbol '{symbol}' not found", **_scope_meta()}


def list_symbols_impl(pattern: str = "", limit: int = 200) -> dict:
    """List symbols across session-scoped active code databases, deduplicated by name."""
    code_dbs, _ = _get_active_dbs()
    if not code_dbs:
        return {"symbols": [], **_scope_meta()}

    return {"symbols": _api.fanout_list_symbols(code_dbs, pattern, limit), **_scope_meta()}


# Tool definitions for MCP
TOOLS = {
    "search_code": {
        "description": "Search indexed source code (C/C++ files) by meaning. Use when asked about implementations, API usage, how something works in code, or any question about functions and structures.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query text"}
            },
            "required": ["query"],
        },
        "impl": search_code_impl,
    },
    "search_docs": {
        "description": "Search indexed documentation sections (PDF/HTML). Use when asked about hardware specs, configuration guides, architecture details, registers, memory maps, or any question answerable from docs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query text"}
            },
            "required": ["query"],
        },
        "impl": search_docs_impl,
    },
    "get_symbol_definition": {
        "description": "Look up the exact source definition of a symbol (function, struct, typedef, or macro) by its precise name. Use when you know the symbol name and need its signature, fields, or implementation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Exact symbol name"}
            },
            "required": ["symbol"],
        },
        "impl": get_symbol_definition_impl,
    },
    "list_symbols": {
        "description": "List symbols (functions, structs, macros) indexed from source code, optionally filtered by a name pattern. Use to discover what is available before searching.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Optional substring to filter symbol names",
                    "default": "",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of symbols to return (default: 200)",
                    "default": 200,
                },
            },
        },
        "impl": list_symbols_impl,
    },
    "list_databases": {
        "description": "List the globally active databases (set via `qrag ai active`) available to select from for this session. Call this before rendering a database-selection checklist to the user, at the start of a conversation or when the user asks to change search scope.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "impl": list_databases_impl,
    },
    "set_active_databases": {
        "description": "Narrow search to a subset of the globally active databases for the rest of this session only (does not change the user's global `qrag ai active` configuration). Must be a non-empty list of versions returned by list_databases; unknown versions are rejected.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "versions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Versions to activate for this session, chosen from list_databases output",
                }
            },
            "required": ["versions"],
        },
        "impl": set_active_databases_impl,
    },
    "reset_active_databases": {
        "description": "Clear any session-level database narrowing and revert to searching the full globally active set. Use when the user asks to search everything again.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "impl": reset_active_databases_impl,
    },
    "lookup_register": {
        "description": "Look up a hardware register or memory-mapped address across indexed C/C++ headers and TRM docs. Automatically decomposes 32-bit physical addresses into Base + Offset candidates, returns matching register definitions, bitfield masks/shifts, and doc sections, and optionally decodes a raw register value.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "address": {"type": "string", "description": "Physical register address (e.g. '0x43000030')"},
                "soc": {"type": "string", "description": "Optional SoC or module filter (e.g. 'j721s2')"},
                "register_name": {"type": "string", "description": "Register acronym or symbol substring (e.g. 'DEVSTAT')"},
                "base_address": {"type": "string", "description": "Explicit base address (e.g. '0x43000000')"},
                "offset": {"type": "string", "description": "Explicit register offset (e.g. '0x30')"},
                "value": {"type": "string", "description": "Optional register value to decode against matched bitfield masks (e.g. '0x0086013B')"},
            },
        },
        "impl": lookup_register_impl,
    },
    "get_page_context": {
        "description": "Retrieve full, unbroken PDF page text (and Markdown tables) for a cited document and page number, with optional surrounding padding pages. Use when search_docs returns a truncated table or section.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_name": {"type": "string", "description": "Document filename or substring (from search_docs doc_name)"},
                "page_number": {"type": "integer", "description": "1-based page number to retrieve"},
                "padding_pages": {
                    "type": "integer",
                    "description": "Number of pages before and after page_number to include (0-5, default 0)",
                    "default": 0,
                },
            },
            "required": ["doc_name", "page_number"],
        },
        "impl": get_page_context_impl,
    },
    "batch_query": {
        "description": "Execute multiple read-only qrag tool calls concurrently in a single MCP round-trip (Code Mode batching). Allowed tools: search_code, search_docs, get_symbol_definition, list_symbols, lookup_register, get_page_context.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "queries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "tool": {"type": "string", "description": "Tool name to invoke"},
                            "args": {"type": "object", "description": "Arguments dict for the tool"},
                        },
                        "required": ["tool"],
                    },
                    "description": "List of {tool, args} operations (max 20)",
                }
            },
            "required": ["queries"],
        },
        "impl": batch_query_impl,
    },
}


def handle_request(request: dict) -> dict:
    """Handle a JSON-RPC 2.0 request."""
    method = request.get("method")
    params = request.get("params", {})
    req_id = request.get("id")

    # Handle initialize request (MCP protocol handshake)
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "qrag",
                    "version": "0.1.0",
                },
            },
        }

    # Handle tools/list request
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {
                        "name": name,
                        "description": tool["description"],
                        "inputSchema": tool["inputSchema"],
                    }
                    for name, tool in TOOLS.items()
                ]
            },
        }

    # Handle tool calls
    if method == "tools/call":
        tool_name = params.get("name")
        tool_params = params.get("arguments")
        if tool_params is None or (isinstance(tool_params, list) and len(tool_params) == 0):
            tool_params = {}
        elif not isinstance(tool_params, dict):
            return _error_response(
                req_id, -32602, "Invalid params: 'arguments' must be an object"
            )

        if tool_name not in TOOLS:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
            }

        try:
            impl = TOOLS[tool_name]["impl"]
            result = impl(**tool_params)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(result)}]},
            }
        except Exception as e:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": f"Internal error: {str(e)}"},
            }

    # Unknown method
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unknown method: {method}"},
    }


def run():
    """Entry point for the MCP server - reads JSON-RPC from stdin, writes to stdout."""
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue

            req_id = None
            try:
                request = json.loads(line)
                req_id = request.get("id")
                response = handle_request(request)
                if req_id is not None:
                    print(json.dumps(response))
                    sys.stdout.flush()
            except json.JSONDecodeError as e:
                _log_error(f"Parse error on line: {line!r} — {e}")
                if req_id is not None:
                    print(json.dumps(_error_response(req_id, -32700, "Parse error: invalid JSON")))
                    sys.stdout.flush()
            except Exception as e:
                _log_error(f"Unhandled exception (id={req_id}): {traceback.format_exc()}")
                if req_id is not None:
                    print(json.dumps(_error_response(req_id, -32603, f"Internal error: {e}")))
                    sys.stdout.flush()
    except (KeyboardInterrupt, SystemExit):
        sys.exit(0)
    except Exception:
        _log_error(f"Fatal loop error: {traceback.format_exc()}")
        sys.exit(1)


if __name__ == "__main__":
    run()
