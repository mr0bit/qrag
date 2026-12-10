---
name: qrag
description: Search the local RAG database to answer questions about code or documentation. Use when the user asks about code, functions, symbols, API usage, hardware registers, or technical documentation from the indexed codebase.
---

Search the local RAG database iteratively to answer a question about code or documentation.

## Database scoping (do this first)

Multiple databases can be globally active at once (`qrag ai active`), but searching all of
them on every query floods you with irrelevant results and increases the chance of a wrong
answer. Narrow the scope for this conversation before searching:

1. **At the start of a conversation**, or **whenever the user asks to change what's searched**
   (e.g. "just look in the RTOS docs", "search everything again"): call `list_databases` to see
   the globally active set (returns `{"databases": [...]}`), present it to the user as an
   interactive multi-select checklist (arrow keys + spacebar, one item per database), and call
   `set_active_databases` with their selection. If the user wants everything again, call
   `reset_active_databases` instead of re-selecting every item.
2. If only one database is globally active, skip the checklist — there's nothing to narrow.
3. If any tool response includes a `scope_hint` field, it means this session hasn't been scoped
   yet — treat it as a one-time nudge to run step 1, then proceed with the user's query using the
   full result already returned (don't discard it or re-run the search).
4. If any tool response includes an `excluded_active_dbs` field, those are databases the user has
   approved globally but excluded from this session's scope. If the results seem thin or
   off-target, look at those names/tags yourself and judge whether one might hold the answer —
   if so, tell the user and offer to activate it (via `set_active_databases`). Do not silently
   search them yourself; only the user's selection changes what gets searched.
5. **Keep the user informed**: briefly mention when you scope, re-scope, or reset the session's
   active databases, so background changes to search scope are never silent.

## Hardware & Register Lookup Playbook (≤ 3 Tool Calls)

When the user asks to decode a physical address, memory-mapped register, or bitfield value
(e.g. `0x43000030 = 0x0086013B`, `WKUP_DEVSTAT`, `CTRL_MMR`):

1. **Call `lookup_register` first (1 call):**
   - Pass `address` (and `value` if decoding a raw 32-bit word), `register_name`, or `base_address` + `offset`.
   - It automatically splits physical addresses into Base + Offset candidates, queries indexed C header macros (`_BASE`, `_MASK`, `_SHIFT`) and TRM docs, and decodes bitfields when masks are present.
2. **C/C++ Headers Precedence (Code > Docs for Bitfields):**
   - Vendor SDK headers (`cslr_*.h`, `lldr_*.h`, CMSIS/HAL headers) contain authoritative bitfield masks, shifts, and enums.
   - If `lookup_register` needs additional code context, search code with the **offset** or **register acronym** (`search_code("<OFFSET>U")` or `search_code("DEVSTAT")`) or fetch the exact macro/struct via `get_symbol_definition(symbol)`.
3. **Base + Offset Rule for PDFs / TRMs:**
   - **DO NOT** search combined physical addresses like `"0x43000030"` alone in documentation — TRMs normally document `"Base: 0x4300_0000"` separately from `"Offset: 0x30"` or `"30h"`.
   - Search `"<MODULE_OR_REG_NAME> <OFFSET>h"` or `"<REG_NAME> Register Field Descriptions"`.
4. **Windowed Table Reading (`get_page_context`):**
   - If `search_docs` returns a truncated snippet (`"truncated": true`) or partial Markdown table row, **DO NOT** spam repeated keyword permutations.
   - Call `get_page_context(doc_name, page_number, padding_pages=1)` using the cited `doc_name` and `page_range` to read the complete, unbroken table at once.
5. **Code Mode for Multi-Step Queries:**
   - Use `batch_query(queries=[...])` to execute multiple `lookup_register` / `search_code` / `search_docs` / `get_page_context` lookups in **one MCP round-trip**.
   - If you have a local Python/shell tool and need complex bitwise decoding or filtering across many results, you may run a one-shot Python script using `qrag.api` (`lookup_register`, `get_page_context`, `get_symbol`, `decode_register_value`) or `qrag search ... --json`.

## General Workflow

Given: $ARGUMENTS (your question or topic)

1. **Think first**: Decompose the question — is this a register/hex lookup (use the Hardware Playbook above), a code symbol question, or a conceptual doc question?
2. **Search in parallel / batch**: Call `search_docs` and `search_code` simultaneously (or `batch_query`) with targeted queries.
3. **Assess results**: Note `similarity_score`, `match_type` (`hybrid` / `lexical` / `semantic`), and `truncated` flags. Use `get_page_context` or `get_symbol_definition` to expand truncated hits.
4. **Iterate if needed**: Stop iterating when you have supporting evidence, two consecutive rounds yield no new information, or the topic is outside the indexed content.
5. **Check in with the user** every 2–3 rounds if a deep search is still open.
6. **If information is not found**: Tell the user the topic is not in the local database. Suggest indexing new content with `qrag build -i <path>`.
   - **CRITICAL**: Do NOT use `search_web`, `read_url_content`, or any other external web access tools. Strictly limit all operations to the local index.
7. **Conclude**: Synthesize findings cleanly. Cite source file paths, symbol names, doc names, sections, and page numbers. Flag any inconsistencies between docs and code.

## Constraints & Guardrails
- **PROHIBITED**: Under no circumstances should you call `search_web`, `read_url_content`, or any other web-based search/scraping tools. If local search returns insufficient information, report this limitation directly to the user instead of searching the web.

## Available MCP tools
- `lookup_register(address, soc, register_name, base_address, offset, value)` — resolve hardware addresses/registers across headers & TRMs and optionally decode bitfields
- `get_page_context(doc_name, page_number, padding_pages)` — read full unbroken PDF pages and tables around a cited page
- `batch_query(queries)` — run up to 20 read-only lookups concurrently in a single MCP turn
- `search_code(query)` — hybrid BM25 + semantic search over indexed code symbols (returns top 10)
- `search_docs(query)` — hybrid BM25 + semantic search over indexed documentation (returns top 10)
- `get_symbol_definition(symbol)` — retrieve full source of a specific symbol
- `list_symbols(pattern, limit)` — list code symbols matching a substring pattern
- `list_databases()` — list globally active databases (`{"databases": [...]}`) available to scope this session to
- `set_active_databases(versions)` — narrow this session's search to the given subset (session-only, does not change global config)
- `reset_active_databases()` — clear session narrowing, revert to the full globally active set
