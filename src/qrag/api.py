"""Programmatic Python API for qrag (Code Mode & shared MCP/CLI fan-out)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .config import CACHE_DIR, load_global
from .database import (
    get_page_context as db_get_page_context,
    get_symbol as db_get_symbol,
    list_symbols as db_list_symbols,
    lookup_register_in_code_db as db_lookup_register_code,
    lookup_register_in_docs_db as db_lookup_register_docs,
    search_code as db_search_code,
    search_docs as db_search_docs,
)
from .embedder import embed_one
from .registers import (
    decode_register_value,
    format_hex,
    parse_int_literal,
    split_address_candidates,
)

__all__ = [
    "list_databases",
    "search_code",
    "search_docs",
    "get_symbol",
    "list_symbols",
    "lookup_register",
    "get_page_context",
    "decode_register_value",
    "resolve_dbs",
]


def resolve_dbs(
    versions: list[str] | None = None,
    *,
    cache_dir: Path | None = None,
) -> tuple[list[Path], list[Path]]:
    """Return `(code_dbs, docs_dbs)` for the requested or globally active versions."""
    root = cache_dir if cache_dir is not None else CACHE_DIR
    target_versions = (
        versions if versions is not None else load_global().get("active_versions", [])
    )
    code_dbs = [p for v in target_versions if (p := root / v / "code.db").exists()]
    docs_dbs = [p for v in target_versions if (p := root / v / "docs.db").exists()]
    return code_dbs, docs_dbs


def list_databases(*, cache_dir: Path | None = None) -> list[dict[str, Any]]:
    """Return metadata for globally active databases."""
    root = cache_dir if cache_dir is not None else CACHE_DIR
    result: list[dict[str, Any]] = []
    for v in load_global().get("active_versions", []):
        code_path = root / v / "code.db"
        docs_path = root / v / "docs.db"
        has_code = code_path.exists()
        has_docs = docs_path.exists()
        size_bytes = (code_path.stat().st_size if has_code else 0) + (
            docs_path.stat().st_size if has_docs else 0
        )
        result.append(
            {
                "version": v,
                "has_code": has_code,
                "has_docs": has_docs,
                "size_bytes": size_bytes,
            }
        )
    return result


def merge_code_results(all_results: list[dict], top_k: int) -> list[dict]:
    """Sort by score descending, deduplicate by `(file_path, line_start)`, return top_k."""
    all_results.sort(key=lambda r: r.get("similarity_score", 0), reverse=True)
    seen: set[tuple] = set()
    merged: list[dict] = []
    for r in all_results:
        key = (r.get("file_path"), r.get("line_start"))
        if key not in seen:
            seen.add(key)
            merged.append(r)
        if len(merged) >= top_k:
            break
    return merged


def merge_doc_results(all_results: list[dict], top_k: int) -> list[dict]:
    """Sort by score descending, deduplicate by `(source_path, page_range, title)`, return top_k."""
    all_results.sort(key=lambda r: r.get("similarity_score", 0), reverse=True)
    seen: set[tuple] = set()
    merged: list[dict] = []
    for r in all_results:
        key = (r.get("source_path"), r.get("page_range"), r.get("title"))
        if key not in seen:
            seen.add(key)
            merged.append(r)
        if len(merged) >= top_k:
            break
    return merged


def fanout_search_code(
    code_dbs: list[Path],
    query: str,
    *,
    top_k: int = 10,
    on_error: Callable[[Path, Exception], None] | None = None,
) -> list[dict]:
    if not code_dbs:
        return []
    q_emb = embed_one(query)
    all_results: list[dict] = []
    with ThreadPoolExecutor(max_workers=min(len(code_dbs), 8)) as pool:
        futures = {
            pool.submit(db_search_code, db, q_emb, top_k, query): db
            for db in code_dbs
        }
        for fut in as_completed(futures):
            try:
                all_results.extend(fut.result())
            except Exception as exc:
                if on_error is not None:
                    on_error(futures[fut], exc)
    return merge_code_results(all_results, top_k=top_k)


def fanout_search_docs(
    docs_dbs: list[Path],
    query: str,
    *,
    top_k: int = 10,
    on_error: Callable[[Path, Exception], None] | None = None,
) -> list[dict]:
    if not docs_dbs:
        return []
    q_emb = embed_one(query)
    all_results: list[dict] = []
    with ThreadPoolExecutor(max_workers=min(len(docs_dbs), 8)) as pool:
        futures = {
            pool.submit(db_search_docs, db, q_emb, top_k, query): db
            for db in docs_dbs
        }
        for fut in as_completed(futures):
            try:
                all_results.extend(fut.result())
            except Exception as exc:
                if on_error is not None:
                    on_error(futures[fut], exc)
    return merge_doc_results(all_results, top_k=top_k)


def fanout_get_symbol(code_dbs: list[Path], symbol: str) -> dict | None:
    for code_db in code_dbs:
        result = db_get_symbol(code_db, symbol)
        if result is not None:
            return {
                "symbol_name": result["symbol_name"],
                "type": result["type"],
                "file_path": result["file_path"],
                "line_start": result["line_start"],
                "line_end": result["line_end"],
                "code": result["code_text"],
            }
    return None


def fanout_list_symbols(
    code_dbs: list[Path], pattern: str = "", limit: int = 200
) -> list[dict]:
    all_results: list[dict] = []
    for code_db in code_dbs:
        all_results.extend(db_list_symbols(code_db, pattern, limit))
    seen: set[str] = set()
    merged: list[dict] = []
    for r in all_results:
        name = r.get("name") or r.get("symbol_name", "")
        if name not in seen:
            seen.add(name)
            merged.append(r)
        if len(merged) >= limit:
            break
    return merged


def fanout_get_page_context(
    docs_dbs: list[Path],
    doc_name: str,
    page_number: int,
    padding_pages: int = 0,
) -> dict | None:
    for docs_db in docs_dbs:
        res = db_get_page_context(
            docs_db,
            doc_name=doc_name,
            page_number=int(page_number),
            padding_pages=int(padding_pages),
        )
        if res is not None:
            return res
    return None


def fanout_lookup_register(
    code_dbs: list[Path],
    docs_dbs: list[Path],
    *,
    address: str | None = None,
    soc: str | None = None,
    register_name: str | None = None,
    base_address: str | None = None,
    offset: str | None = None,
    value: str | None = None,
    on_error: Callable[[Path, Exception], None] | None = None,
) -> dict[str, Any]:
    if not any([address, register_name, base_address, offset]):
        raise ValueError(
            "Provide at least one of: address, register_name, base_address, offset"
        )

    addr_int = parse_int_literal(address)
    base_int = parse_int_literal(base_address)
    off_int = parse_int_literal(offset)
    val_int = parse_int_literal(value)

    candidates: list[dict[str, str]] = []
    if addr_int is not None and base_int is None and off_int is None:
        candidates = [
            {"base_address": b, "offset": o}
            for b, o in split_address_candidates(addr_int)
        ]
    elif base_int is not None and off_int is not None:
        candidates = [{"base_address": format_hex(base_int, 8), "offset": format_hex(off_int)}]

    registers: list[dict] = []
    bitfields: list[dict] = []
    code_hits: list[dict] = []
    doc_hits: list[dict] = []

    kwargs = dict(
        address=address,
        register_name=register_name,
        base_address=base_address,
        offset=offset,
        soc=soc,
    )

    n_dbs = len(code_dbs) + len(docs_dbs)
    if n_dbs > 0:
        with ThreadPoolExecutor(max_workers=min(n_dbs, 8)) as pool:
            code_futs = {pool.submit(db_lookup_register_code, db, **kwargs): db for db in code_dbs}
            doc_futs = {pool.submit(db_lookup_register_docs, db, **kwargs): db for db in docs_dbs}
            for fut in as_completed(code_futs):
                try:
                    res = fut.result()
                    registers.extend(res.get("registers", []))
                    bitfields.extend(res.get("bitfields", []))
                    code_hits.extend(res.get("code_hits", []))
                except Exception as exc:
                    if on_error is not None:
                        on_error(code_futs[fut], exc)
            for fut in as_completed(doc_futs):
                try:
                    doc_hits.extend(fut.result())
                except Exception as exc:
                    if on_error is not None:
                        on_error(doc_futs[fut], exc)

    seen_bf: set[tuple[str, str]] = set()
    unique_bf: list[dict] = []
    for bf in bitfields:
        key = (bf.get("name", ""), bf.get("mask", ""))
        if key not in seen_bf:
            seen_bf.add(key)
            unique_bf.append(bf)

    code_hits.sort(key=lambda r: r.get("lexical_score", 0), reverse=True)
    doc_hits.sort(key=lambda r: r.get("lexical_score", 0), reverse=True)

    payload: dict[str, Any] = {
        "query": {
            "address": format_hex(addr_int, 8) if addr_int is not None else address,
            "base_address": format_hex(base_int, 8) if base_int is not None else base_address,
            "offset": format_hex(off_int) if off_int is not None else offset,
            "register_name": register_name,
            "soc": soc,
        },
        "base_offset_candidates": candidates,
        "registers": registers[:20],
        "bitfields": unique_bf[:64],
        "code_hits": code_hits[:8],
        "doc_hits": doc_hits[:5],
    }

    if val_int is not None:
        payload["decoded_value"] = {
            "raw": value,
            "hex": format_hex(val_int, 8),
            "fields": decode_register_value(val_int, unique_bf),
        }

    return payload


def search_code(
    query: str,
    *,
    top_k: int = 10,
    versions: list[str] | None = None,
) -> list[dict]:
    """Hybrid search over active code databases."""
    code_dbs, _ = resolve_dbs(versions)
    return fanout_search_code(code_dbs, query, top_k=top_k)


def search_docs(
    query: str,
    *,
    top_k: int = 10,
    versions: list[str] | None = None,
) -> list[dict]:
    """Hybrid search over active docs databases."""
    _, docs_dbs = resolve_dbs(versions)
    return fanout_search_docs(docs_dbs, query, top_k=top_k)


def get_symbol(symbol: str, *, versions: list[str] | None = None) -> dict | None:
    """Retrieve exact symbol definition without loading the embedding model."""
    code_dbs, _ = resolve_dbs(versions)
    return fanout_get_symbol(code_dbs, symbol)


def list_symbols(
    pattern: str = "",
    *,
    limit: int = 200,
    versions: list[str] | None = None,
) -> list[dict]:
    """List indexed symbols without loading the embedding model."""
    code_dbs, _ = resolve_dbs(versions)
    return fanout_list_symbols(code_dbs, pattern=pattern, limit=limit)


def get_page_context(
    doc_name: str,
    page_number: int,
    *,
    padding_pages: int = 0,
    versions: list[str] | None = None,
) -> dict | None:
    """Retrieve contiguous document pages without loading the embedding model."""
    _, docs_dbs = resolve_dbs(versions)
    return fanout_get_page_context(
        docs_dbs, doc_name=doc_name, page_number=page_number, padding_pages=padding_pages
    )


def lookup_register(
    address: str | None = None,
    *,
    soc: str | None = None,
    register_name: str | None = None,
    base_address: str | None = None,
    offset: str | None = None,
    value: str | None = None,
    versions: list[str] | None = None,
) -> dict[str, Any]:
    """Look up a hardware register by address/base+offset/name without loading embeddings."""
    code_dbs, docs_dbs = resolve_dbs(versions)
    return fanout_lookup_register(
        code_dbs,
        docs_dbs,
        address=address,
        soc=soc,
        register_name=register_name,
        base_address=base_address,
        offset=offset,
        value=value,
    )
