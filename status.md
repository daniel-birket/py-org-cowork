# Session Status

## 2026-04-23 — End of Fifth Session

### Completed This Session

Design review of `design/design.md` against `design/requirements.md`,
conducted as a pair-programming discussion. Six categories of issues
were identified and resolved, then applied to both documents:

1. **`include_notes` → `include_text`** in `_block_to_dict` — the flag
   controls both notes and body, so the old name was misleading.

2. **Properties are unordered** — removed the "preserve original order"
   rule from `_edit_properties_drawer` (§11.2). Python dict insertion
   order is used but not guaranteed to callers. CUSTOM_ID always first.

3. **Missing PROPERTIES drawer → `OrgParseError`** — clarified that
   headings found by CUSTOM_ID always have a PROPERTIES drawer; a
   missing one is malformed. This case cannot arise after `list_headings`
   runs.

4. **`CLOSED:` is module-managed only** — callers may not include
   `CLOSED:` in `changes["planning"]`; raises `ValueError`. CLOSED is
   added/removed automatically on TODO↔done transitions, mirroring
   Emacs org-mode behavior. Updated requirements §5.5 auto-CLOSED
   section, `changes["planning"]` table row, `update_heading` docstring,
   `_validate_changes`, and added a §14 design decision.

5. **`#+TAGS?:` → `#+TAGS:`** — removed the erroneous `?` making the
   `S` optional in the tags regex (§12.7).

6. **Line number naming and base convention** — after discussion:
   - All line numbers are **0-based** throughout (internal and external)
   - Internal `_HeadingBlock` fields keep `_idx` suffix (unchanged)
   - Public dict fields renamed: `line` → `head_line0`,
     `body_line` → `body_line0`, `end_line` → `end_line0`
   - `Read` tool `offset` parameter is 0-based, so `body_line0` maps
     directly: `Read(file, offset=body_line0, limit=end_line0-body_line0)`
   - `line_hint` parameter dropped from `get_heading`, `get_text`, and
     `update_heading` — premature optimization for files with < 100
     headings; `_find_in_blocks` simplified to plain linear scan

### Current State

Both `design/requirements.md` and `design/design.md` are updated and
internally consistent. The public API is stable at 9 functions:
`list_headings`, `list_titles`, `get_heading`, `get_text`,
`update_heading`, `add_heading`, `list_tags`, `list_todos`, `make_planning`.

No open design questions remain. Neither `org.py` nor tests exist yet.

### Next Steps

1. Begin coding `org.py` top-down:
   - Module docstring, imports, constants, exception classes
   - `_HeadingBlock` dataclass
   - All public function signatures with type hints and docstrings
   - All private function stubs with docstrings
2. Implement bottom-up:
   `list_todos` → `list_tags` → `list_headings` → `list_titles` →
   `get_heading` → `get_text` → `make_planning` →
   `update_heading` → `add_heading`
3. Write test suite alongside or immediately after each function.

### Files of Note

| File | Status |
|------|--------|
| `design/requirements.md` | Updated this session — line names, CLOSED, line_hint |
| `design/design.md` | Updated this session — matching changes |
| `design/wish-list.md` | Reference — end-user API conversation |
| `design/require-notes.md` | Reference — Daniel's requirement notes |
| `offline-prompts.md` | Empty |
| `reference/Org-Syntax.md` | Reference — org-mode syntax spec |
| `org.py` | Not yet written |
