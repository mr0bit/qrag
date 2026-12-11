"""Hex normalization, register/macro extraction, and bitfield decoding helpers."""
from __future__ import annotations

import re
from dataclasses import dataclass

_HEX_UNDERSCORE_RE = re.compile(r"\b0[xX]([0-9a-fA-F]+(?:_[0-9a-fA-F]+)+)[uUlL]*\b")
_HEX_C_SUFFIX_RE = re.compile(r"\b0[xX]([0-9a-fA-F_]+)[uUlL]+\b")
_HEX_ZERO_PAD_RE = re.compile(r"\b0[xX]0+([0-9a-fA-F]+)\b")
_HEX_SUFFIX_H_RE = re.compile(r"\b([0-9a-fA-F]{1,16})[hH]\b")
_HEX_LITERAL_RE = re.compile(r"^\(?0[xX]([0-9a-fA-F_]+)[uUlL]*\)?$")
_HEX_H_LITERAL_RE = re.compile(r"^([0-9a-fA-F_]+)[hH]$")
_DEC_LITERAL_RE = re.compile(r"^\(?(\d+)[uUlL]*\)?$")

_DEFINE_SIMPLE_RE = re.compile(
    r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)\s+(.+?)(?:/\*.*\*/|//.*)?$"
)
_ADD_EXPR_RE = re.compile(
    r"^\(?\s*([A-Za-z_][A-Za-z0-9_]*|0[xX][0-9a-fA-F_]+[uUlL]*)\s*\+\s*"
    r"(0[xX][0-9a-fA-F_]+[uUlL]*|\d+[uUlL]*|[A-Za-z_][A-Za-z0-9_]*)\s*\)?$"
)
_SHIFT_EXPR_RE = re.compile(
    r"^\(?\s*(0[xX][0-9a-fA-F_]+[uUlL]*|\d+[uUlL]*)\s*<<\s*"
    r"([A-Za-z_][A-Za-z0-9_]*|\d+[uUlL]*)\s*\)?$"
)
_STRUCT_FIELD_RE = re.compile(
    r"^\s*(?:volatile\s+|const\s+|__IO\s+|__I\s+|__O\s+)*"
    r"(uint32_t|uint16_t|uint8_t|uint64_t|int32_t|int16_t|int8_t|unsigned\s+int)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?\s*;"
    r"(?:\s*(?:/\*+(.*?)\*/|//\s*(.*)))?"
)
_BIT_RANGE_RE = re.compile(r"^\[?\s*(\d+)(?:\s*:\s*(\d+))?\s*\]?$")

_TYPE_SIZES = {
    "uint8_t": 1,
    "int8_t": 1,
    "uint16_t": 2,
    "int16_t": 2,
    "uint32_t": 4,
    "int32_t": 4,
    "unsigned int": 4,
    "uint64_t": 8,
    "int64_t": 8,
}

_BITFIELD_SUFFIXES = ("_MASK", "_MSK", "_SHIFT", "_POS", "_MAX", "_RESETVAL")
_BASE_SUFFIXES = ("_BASE", "_BASE_ADDR", "_BASEADDR")
_APERTURE_MASKS = (0xFFFFF000, 0xFFFF0000, 0xFFF00000, 0xFF000000)


@dataclass
class RegisterEntry:
    """Extracted hardware register, base+offset, or bitfield macro record."""

    register_name: str
    module: str = ""
    base_address: str = ""
    offset: str = ""
    full_address: str = ""
    mask: str = ""
    shift: str = ""
    file_path: str = ""
    line_number: int = 0
    description: str = ""


def parse_int_literal(text: str | None, *, allow_decimal: bool = True) -> int | None:
    """Parse hex (`0x4300_0030U`, `30h`) or decimal (`48U`) literal into an int."""
    if not text:
        return None
    s = text.strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    m = _HEX_LITERAL_RE.match(s)
    if m:
        return int(m.group(1).replace("_", ""), 16)
    m = _HEX_H_LITERAL_RE.match(s)
    if m:
        return int(m.group(1).replace("_", ""), 16)
    if allow_decimal:
        m = _DEC_LITERAL_RE.match(s)
        if m:
            return int(m.group(1), 10)
    return None


def format_hex(value: int, width: int = 0) -> str:
    """Format an integer as lowercase `0x...`, optionally zero-padded."""
    if width > 0:
        return f"0x{value:0{width}x}"
    return f"0x{value:x}"


def normalize_text_for_fts(text: str) -> str:
    """Append canonical hex forms so `0x4300_0000`, `0x30U`, and `30h` match `0x30`."""
    extras: list[str] = []
    for m in _HEX_UNDERSCORE_RE.finditer(text):
        cleaned = m.group(1).replace("_", "").lower()
        extras.append("0x" + cleaned)
        stripped = cleaned.lstrip("0") or "0"
        if stripped != cleaned:
            extras.append("0x" + stripped)
    for m in _HEX_C_SUFFIX_RE.finditer(text):
        cleaned = m.group(1).replace("_", "").lower()
        extras.append("0x" + cleaned)
        stripped = cleaned.lstrip("0") or "0"
        if stripped != cleaned:
            extras.append("0x" + stripped)
    for m in _HEX_ZERO_PAD_RE.finditer(text):
        extras.append("0x" + m.group(1).lower())
    for m in _HEX_SUFFIX_H_RE.finditer(text):
        raw = m.group(1).lstrip("0") or "0"
        extras.append("0x" + raw.lower())
    if not extras:
        return text
    unique_extras = " ".join(dict.fromkeys(extras))
    return f"{text} {unique_extras}"


def split_address_candidates(address: int) -> list[tuple[str, str]]:
    """Return deduplicated `(base_hex, offset_hex)` candidates for a physical address."""
    if address < 0x1000:
        return []
    candidates: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    high_bits = address & ~0xFFFFFFFF
    low_32 = address & 0xFFFFFFFF
    for mask in _APERTURE_MASKS:
        base = high_bits | (low_32 & mask)
        offset = address - base
        if base == 0:
            continue
        pair = (format_hex(base, 8), format_hex(offset))
        if pair not in seen:
            seen.add(pair)
            candidates.append(pair)
    return candidates


def offset_query_variants(offset_int: int) -> list[str]:
    """Return common formatting variants of a register offset for lexical matching."""
    variants = [
        f"0x{offset_int:x}",
        f"0x{offset_int:02x}",
        f"0x{offset_int:04x}",
        f"0x{offset_int:08x}",
        f"{offset_int:x}h",
        f"{offset_int:02x}h",
    ]
    return list(dict.fromkeys(variants))


def _trailing_zeros(mask: int) -> int:
    if mask <= 0:
        return 0
    return (mask & -mask).bit_length() - 1


def _bits_range_from_mask(mask: int, shift: int | None = None) -> str:
    if mask <= 0:
        return ""
    lsb = shift if shift is not None else _trailing_zeros(mask)
    shifted = mask >> lsb
    width = shifted.bit_length()
    msb = lsb + width - 1
    return f"[{msb}]" if msb == lsb else f"[{msb}:{lsb}]"


def _strip_macro_suffix(name: str) -> tuple[str, str] | None:
    upper = name.upper()
    for suf in _BITFIELD_SUFFIXES:
        if upper.endswith(suf):
            return name[: len(name) - len(suf)], suf
    return None


def _resolve_macro_value(
    expr: str, resolved: dict[str, int]
) -> tuple[int | None, int | None, int | None]:
    """Return `(value, base_val, offset_val)` for a `#define` RHS expression."""
    direct = parse_int_literal(expr)
    if direct is not None:
        return direct, None, None

    m_add = _ADD_EXPR_RE.match(expr.strip())
    if m_add:
        lhs_s, rhs_s = m_add.group(1), m_add.group(2)
        lhs = parse_int_literal(lhs_s)
        if lhs is None:
            lhs = resolved.get(lhs_s)
        rhs = parse_int_literal(rhs_s)
        if rhs is None:
            rhs = resolved.get(rhs_s)
        if lhs is not None and rhs is not None:
            return lhs + rhs, lhs, rhs

    m_sh = _SHIFT_EXPR_RE.match(expr.strip())
    if m_sh:
        val_s, sh_s = m_sh.group(1), m_sh.group(2)
        val = parse_int_literal(val_s)
        sh = parse_int_literal(sh_s)
        if sh is None:
            sh = resolved.get(sh_s)
        if val is not None and sh is not None:
            return val << sh, None, None

    return None, None, None


def _extract_struct_registers(chunk) -> list[RegisterEntry]:
    """Extract sequential byte-offset fields from C/C++ register-map structs."""
    entries: list[RegisterEntry] = []
    offset = 0
    in_body = False
    for line_idx, line in enumerate(chunk.code_text.splitlines()):
        if "{" in line:
            in_body = True
            continue
        if "}" in line:
            break
        if not in_body:
            continue
        m = _STRUCT_FIELD_RE.match(line)
        if not m:
            continue
        ctype, fname, count_s, c1, c2 = m.groups()
        size = _TYPE_SIZES.get(" ".join(ctype.split()), 4)
        count = int(count_s) if count_s else 1
        desc = (c1 or c2 or "").strip()
        lower = fname.lower()
        if not (lower.startswith("rsvd") or lower.startswith("reserved")):
            entries.append(
                RegisterEntry(
                    register_name=f"{chunk.symbol_name}.{fname}",
                    module=chunk.symbol_name,
                    offset=format_hex(offset),
                    file_path=chunk.file_path,
                    line_number=chunk.line_start + line_idx,
                    description=desc,
                )
            )
        offset += size * count
    return entries


def extract_registers_from_chunks(chunks: list) -> list[RegisterEntry]:
    """Extract base addresses, register offsets, and bitfield macros from CodeChunks."""
    by_file: dict[str, list] = {}
    for chunk in chunks:
        if getattr(chunk, "language", "") in ("c", "cpp", ""):
            by_file.setdefault(chunk.file_path, []).append(chunk)

    results: list[RegisterEntry] = []
    for file_path, file_chunks in by_file.items():
        macro_defs: list[tuple[str, str, int]] = []
        resolved: dict[str, int] = {}

        for c in file_chunks:
            if c.chunk_type == "macro":
                for idx, line in enumerate(c.code_text.splitlines()):
                    m = _DEFINE_SIMPLE_RE.match(line)
                    if m:
                        macro_defs.append((m.group(1), m.group(2).strip(), c.line_start + idx))
            elif c.chunk_type == "struct":
                results.extend(_extract_struct_registers(c))

        # Two passes so BASE macros defined later/earlier resolve cleanly
        raw_pairs: list[tuple[str, str, int, int | None, int | None, int | None]] = []
        for _pass in range(2):
            raw_pairs = []
            for name, expr, lineno in macro_defs:
                val, base_v, off_v = _resolve_macro_value(expr, resolved)
                if val is not None:
                    resolved[name] = val
                raw_pairs.append((name, expr, lineno, val, base_v, off_v))

        # Index explicit bitfield macros by base prefix
        masks: dict[str, tuple[int, int]] = {}   # prefix -> (mask_val, lineno)
        shifts: dict[str, tuple[int, int]] = {}  # prefix -> (shift_val, lineno)
        reg_names: set[str] = set()

        for name, _expr, lineno, val, base_v, off_v in raw_pairs:
            if val is None:
                continue
            stripped = _strip_macro_suffix(name)
            if stripped is not None:
                prefix, suf = stripped
                if suf in ("_MASK", "_MSK"):
                    masks[prefix] = (val, lineno)
                elif suf in ("_SHIFT", "_POS"):
                    shifts[prefix] = (val, lineno)
                continue

            upper = name.upper()
            if any(upper.endswith(s) for s in _BASE_SUFFIXES):
                results.append(
                    RegisterEntry(
                        register_name=name,
                        module=name,
                        base_address=format_hex(val, 8),
                        full_address=format_hex(val, 8),
                        file_path=file_path,
                        line_number=lineno,
                        description="base address macro",
                    )
                )
                continue

            if base_v is not None and off_v is not None:
                reg_names.add(name)
                results.append(
                    RegisterEntry(
                        register_name=name,
                        base_address=format_hex(base_v, 8),
                        offset=format_hex(off_v),
                        full_address=format_hex(val, 8),
                        file_path=file_path,
                        line_number=lineno,
                    )
                )
            elif 0 <= val <= 0xFFFFF:
                reg_names.add(name)
                results.append(
                    RegisterEntry(
                        register_name=name,
                        offset=format_hex(val),
                        file_path=file_path,
                        line_number=lineno,
                    )
                )
            elif val >= 0x10000:
                reg_names.add(name)
                results.append(
                    RegisterEntry(
                        register_name=name,
                        full_address=format_hex(val, 8),
                        file_path=file_path,
                        line_number=lineno,
                    )
                )

        # Pair mask/shift macros and attach to parent register if prefix matches
        all_prefixes = set(masks) | set(shifts)
        sorted_regs = sorted(reg_names, key=len, reverse=True)
        for prefix in sorted(all_prefixes):
            mask_val, m_line = masks.get(prefix, (None, 0))
            shift_val, s_line = shifts.get(prefix, (None, 0))
            if mask_val is None:
                continue
            inferred_shift = shift_val if shift_val is not None else _trailing_zeros(mask_val)
            parent = ""
            for rn in sorted_regs:
                if prefix.startswith(rn + "_"):
                    parent = rn
                    break
            results.append(
                RegisterEntry(
                    register_name=prefix,
                    module=parent,
                    mask=format_hex(mask_val, 8),
                    shift=str(inferred_shift),
                    file_path=file_path,
                    line_number=m_line or s_line,
                    description=_bits_range_from_mask(mask_val, inferred_shift),
                )
            )

    return results


def decode_register_value(value_int: int, bitfields: list[dict]) -> list[dict]:
    """Decode an integer register value against bitfield `{bits | mask, shift, name}` specs."""
    decoded: list[dict] = []
    for bf in bitfields:
        mask_val = parse_int_literal(str(bf.get("mask", ""))) if bf.get("mask") else None
        shift_val = (
            parse_int_literal(str(bf.get("shift", "")))
            if bf.get("shift") not in (None, "")
            else None
        )
        bits_str = str(bf.get("bits", "") or bf.get("description", "")).strip()

        if mask_val is None and bits_str:
            m = _BIT_RANGE_RE.match(bits_str)
            if m:
                msb = int(m.group(1))
                lsb = int(m.group(2)) if m.group(2) is not None else msb
                if msb >= lsb:
                    width = msb - lsb + 1
                    mask_val = ((1 << width) - 1) << lsb
                    shift_val = lsb

        if mask_val is None or mask_val == 0:
            continue

        lsb = shift_val if shift_val is not None else _trailing_zeros(mask_val)
        field_val = (value_int & mask_val) >> lsb
        decoded.append(
            {
                "name": bf.get("name") or bf.get("register_name", ""),
                "bits": bits_str or _bits_range_from_mask(mask_val, lsb),
                "mask": format_hex(mask_val, 8),
                "shift": lsb,
                "raw_value": field_val,
                "hex_value": format_hex(field_val),
                "description": bf.get("description", ""),
            }
        )
    return decoded
