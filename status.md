# Session Status

## 2026-04-22 — End of Third Session

### Completed This Session

- Discussed design philosophy: what belongs in `design.md` vs. deferred
  to code.  Conclusion: design captures decisions that are expensive to
  change later — public API shapes, internal data model, key algorithms,
  regex patterns, all docstrings, and all error messages.
- Wrote `design/design.md` from scratch, covering:
  - Module layout and module docstring (ready to paste into `org.py`)
  - Constants and custom exception classes with exact message templates
  - `_HeadingBlock` dataclass: all fields with types and semantics
  - Public `HeadingDict` return type
  - Full parsing pipeline: `_read_file`, `_write_file` (atomic),
    `_parse_todos`, `_build_heading_re`, `_is_planning_line`,
    `_parse_properties_drawer`, `_parse_content_after_drawer`
    (note-detection algorithm), `_parse_file`, `_find_in_blocks`,
    `_block_to_dict`
  - ID generation: `_slug` (Pandoc algorithm) and `_assign_custom_ids`
    (bottom-up insertion to preserve earlier line indices)
  - Timestamp utilities: `_day_name`, `_now_inactive_ts`
  - Editing helpers: `_build_heading_line`, `_edit_properties_drawer`,
    `_insert_note`, `_apply_closed_logic`
  - All 7 public function docstrings with Args/Returns/Raises/Examples
  - Validation helpers with all ValueError messages
  - Key design decisions documented (rationale for choices)
- Resolved all three open design questions (§15):
  1. **Note author:** require non-empty `author` when `note` is in
     `changes`; raise `ValueError: "author is required when 'note' is
     provided"`.  Claude uses the user's name or its own from memory.
  2. **Body newline in `add_heading`:** auto-append `\n` if missing.
  3. **`priority_filter` no-priority:** space char `" "` = no explicit
     priority (sorts as B/Normal).  `" B"` = all Normal items.
     `" AB"` = High and Normal.

### Current State

`design/design.md` is complete with all questions resolved.
`design/requirements.md` remains the stable spec.
Neither `org.py` nor tests exist yet.

### Next Steps

1. Daniel reviews `design/design.md` offline and notes any issues.
2. On return: resolve any review findings, then stub out `org.py`:
   - Module docstring, imports, constants, exception classes
   - `_HeadingBlock` dataclass
   - All public function signatures with type hints and docstrings
   - All private function stubs with docstrings
3. Implement bottom-up: `list_todos` → `list_tags` → `list_headings` →
   `get_heading` → `make_planning` → `update_heading` → `add_heading`
4. Write test suite alongside or immediately after each function.

### Files of Note

| File | Status |
|------|--------|
| `design/requirements.md` | Complete, reviewed, no known open issues |
| `design/design.md` | Complete, all open questions resolved |
| `design/wish-list.md` | Reference — end-user API conversation |
| `design/require-notes.md` | Reference — Daniel's requirement notes |
| `reference/Org-Syntax.md` | Reference — org-mode syntax spec |
| `org.py` | Not yet written |
