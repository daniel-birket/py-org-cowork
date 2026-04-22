# Session Status

## 2026-04-21 — End of Second Session

### Completed This Session

- Three full cold-reads of `design/requirements.md`, each finding and
  reporting issues. Daniel edited between rounds; Claude made the final
  round of edits directly.
- Issues resolved across all rounds (cumulative):
  - Renamed filter params to `todo_filter`/`tag_filter` (now `list[str] | None`)
  - Fixed return dict: `todo: str` (was `todos: list`), `priority: str`,
    `planning: str`, `timestamp: str` — all use `""` for absent, not `None`
  - Added `body_line` to return dict; fixed body slice formula
  - Made `body_line` and `end_line` 0-based slice indices; `line` stays
    1-based hint. Body slice is now `lines[body_line:end_line]` — clean.
  - Fixed `add_heading` usage example (title is positional arg, not in dict)
  - Moved bare-timestamp regex from planning-line section to Timestamp Line section
  - Resolved multi-keyword planning line detection: check for presence of
    SCHEDULED:/DEADLINE:/CLOSED: substring
  - `list_todos`: falls back to `{"active":["TODO"],"done":["DONE"]}` if
    no `#+TODO:` line found (does not raise; compatible with vanilla org files)
  - `list_tags`: returns union of `#+TAGS:` declarations and heading tags
  - `DuplicateIdError` documented in §5.1 and §8
  - `properties_remove`/`properties_set` CUSTOM_ID protection documented
  - `tags_add`/`tags_remove` idempotent behavior documented
  - Fixed single-quote/backtick inconsistencies throughout
  - Removed all answered prompt blocks

### Current State

`design/requirements.md` is in good shape — no known open issues remain.
Ready to serve as input for `design/design.md`.

### Next Steps

1. Write `design/design.md`:
   - Internal data structures (heading block in memory)
   - Parsing pass: single-walk file scan
   - Edit pass: surgical line replacement strategy
   - Key algorithms: slug generator, planning line assembly, note insertion
   - Module and function docstrings (draft)
2. Stub out `org.py` with all signatures, type hints, constants, docstrings
3. Implement and test function by function, starting with `list_todos`,
   `list_headings`, and `get_heading`

### Files of Note

| File | Status |
|------|--------|
| `design/requirements.md` | Complete, reviewed, no known open issues |
| `design/wish-list.md` | Reference — end-user API conversation |
| `design/require-notes.md` | Reference — Daniel's requirement notes |
| `reference/Org-Syntax.md` | Reference — org-mode syntax spec |
| `design/design.md` | Not yet written |
