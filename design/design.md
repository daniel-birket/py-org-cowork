# Design: py-org-cowork

**Version:** 0.1\
**Date:** 2026-04-22\
**Author:** Claude & Daniel Birket\
**Status:** Draft

---

## 1. Overview

This document describes the internal design of `org.py`, the
single-file Python module specified in `design/requirements.md`. It
covers data flow, internal types, parsing algorithms, key regex
patterns, editing strategy, and function docstrings. Read requirements
first; this document does not repeat what is already decided there.

**Implementation target:** Python 3.10+, standard library only,
single file `org.py`.

---

## 2. Module Layout

`org.py` is organized top-to-bottom in this order:

1. Module docstring
2. Imports (`re`, `os`, `datetime`, `dataclasses`, `pathlib`)
3. Constants
4. Custom exception classes
5. `_HeadingBlock` dataclass (internal)
6. Parsing helpers (prefixed `_`)
7. ID-generation helpers (prefixed `_`)
8. Timestamp helpers (prefixed `_`)
9. Editing helpers (prefixed `_`)
10. Public functions (`list_headings`, `list_titles`, `get_heading`,
    `get_text`, `update_heading`, `add_heading`, `list_tags`,
    `list_todos`, `make_planning`)

All names prefixed with `_` are private implementation details.

---

## 3. Module Docstring

```python
"""
org — surgical read/write access to org-mode heading metadata.

PURPOSE
-------
Allows Claude (in Claude Cowork) to search, read, and update Emacs
org-mode files without a full parser. Scope is limited to the
structured elements adjacent to headings: TODO keyword, priority,
tags, planning line, PROPERTIES drawer, log notes, and timestamp line.
Body text between headings is left to the caller (use Read/Edit with
the body_line0/end_line0 slice).

GUIDING RULE
------------
Every write touches only the minimum lines required.  All other lines
are passed through byte-for-byte.  Emacs must see no unexpected
changes after any call.

TYPICAL WORKFLOW
----------------
1. Call list_headings() or list_titles() first.  It assigns
   CUSTOM_IDs to every heading that lacks one, so subsequent calls can
   target headings by stable ID.
   It also detects duplicate IDs (DuplicateIdError) before you proceed.

2. Use get_heading() to read one heading's full record including notes
   and body preview.  Or use get_text() to get only notes and body text.

3. Use update_heading() to change TODO state, priority, tags, planning,
   properties, or to append a log note.  Passing todo= to a done-state
   keyword automatically adds a CLOSED: timestamp to the planning line.

4. Use add_heading() to insert a new heading.  CUSTOM_ID is generated
   automatically.

5. list_tags() and list_todos() return the file's declared and actual
   tag/todo vocabulary.

6. make_planning() is a pure helper that builds valid planning line
   components or bare timestamps.  Join multiple components with a
   space:

       " ".join([
           make_planning("SCHEDULED:", "2026-05-01"),
           make_planning("DEADLINE:", "2026-06-01"),
       ])

IDENTITY
--------
CUSTOM_ID (stored in each heading's PROPERTIES drawer) is the stable
key.  Line numbers returned in 'head_line0', 'body_line0', 'end_line0'
are 0-based indices valid until the next write.  Use body_line0 and
end_line0 as offset/limit for the Read tool to read body text directly.

EXCEPTIONS
----------
FileNotFoundError   file path does not exist
HeadingNotFoundError  CUSTOM_ID not found in file
OrgParseError       malformed PROPERTIES drawer, unsafe to edit
DuplicateIdError    two headings share the same CUSTOM_ID
ValueError          bad argument value (message includes usage hint)
"""
```

---

## 4. Constants

```python
# Planning keyword strings (used as literal tokens in planning lines)
SCHEDULED  = "SCHEDULED:"
DEADLINE   = "DEADLINE:"
CLOSED     = "CLOSED:"

_PLANNING_KEYWORDS = (SCHEDULED, DEADLINE, CLOSED)

# Default TODO states when no #+TODO: line is present
_DEFAULT_ACTIVE = ["TODO"]
_DEFAULT_DONE   = ["DONE"]

# Slug truncation length (characters)
_SLUG_MAX = 40
```

---

## 5. Custom Exception Classes

```python
class HeadingNotFoundError(Exception):
    """Raised when a CUSTOM_ID is not found in the file."""

class OrgParseError(Exception):
    """Raised when a PROPERTIES drawer is malformed and cannot be
    safely edited."""

class DuplicateIdError(Exception):
    """Raised by list_headings when two headings share the same
    CUSTOM_ID."""
```

**Error message templates** (use f-strings at raise sites):

| Exception                    | Message template                                                              |
|------------------------------|-------------------------------------------------------------------------------|
| `HeadingNotFoundError`       | `f"No heading with CUSTOM_ID '{id}' found in '{file}'"`                       |
| `OrgParseError`              | `f"Malformed :PROPERTIES: drawer starting at line {n} in '{file}': {detail}"` |
| `DuplicateIdError`           | `f"Duplicate CUSTOM_ID '{id}' at lines {line1} and {line2} in '{file}'"`      |
| `ValueError` (changes)       | see §11.3                                                                     |
| `ValueError` (make_planning) | see §11.7                                                                     |

---

## 6. Internal Data Model

The central internal type is `_HeadingBlock`, a dataclass that holds
both the parsed metadata and the exact line-index positions of every
structural element within a heading's section.  All indices are
0-based into the `lines` list returned by `_read_file`.

```python
from dataclasses import dataclass, field

@dataclass
class _HeadingBlock:
    # --- position fields (0-based indices into lines list) ---
    heading_idx:   int        # index of the heading line itself
    planning_idx:  int | None # index of planning line, or None
    props_start:   int | None # index of :PROPERTIES: line, or None
    props_end:     int | None # index of :END: line, or None
    notes_start:   int | None # index of first note line, or None
    notes_end:     int        # exclusive index past last note line
                              # (== notes_start when no notes)
    timestamp_idx: int | None # index of timestamp line, or None
    body_start:    int        # index of first body line
    end_idx:       int        # exclusive: index of next heading,
                              # or len(lines) if last heading

    # --- parsed metadata ---
    level:      int
    todo:       str            # keyword or ""
    priority:   str            # single letter or ""
    title:      str
    tags:       list[str]      # plain strings, no colons
    custom_id:  str            # "" if not yet assigned
    properties: dict[str, str] # all PROPERTIES entries except CUSTOM_ID
    planning:   str            # raw planning line string or ""
    timestamp:  str            # raw timestamp line string or ""
```

**Key relationships:**

- `heading_idx + 1` ≤ `planning_idx` (if present) ≤ `props_start`
  (if present) ≤ `notes_start` (if present) ≤ `timestamp_idx` (if
  present) ≤ `body_start` ≤ `end_idx`
- `notes_end == notes_start` when there are no notes (both point to
  the line after the drawer, or `body_start` if there is also no
  timestamp)
- The body slice is `lines[body_start:end_idx]`

---

## 7. Public Return Dict

Every public function returns dicts with this shape (referred to as
`HeadingDict` below).  `get_heading` and `get_text` add `notes` and
`body`; `list_titles` returns only `id` and `title`.

```python
{
    "id":         str,          # CUSTOM_ID
    "title":      str,          # heading text only
    "level":      int,          # count of leading asterisks
    "todo":       str,          # keyword or ""
    "priority":   str,          # single letter or ""
    "tags":       list[str],    # plain strings, no colons
    "planning":   str,          # raw planning line string or ""
    "properties": dict[str,str],# PROPERTIES entries, CUSTOM_ID excluded
    "timestamp":  str,          # raw timestamp line string or ""
    "head_line0": int,          # 0-based index of heading line
    "body_line0": int,          # 0-based index of first body line
    "end_line0":  int,          # 0-based index of next heading (exclusive)
    # get_heading and get_text only:
    "notes":      str,          # raw note lines joined with "\n", or "", subject to notes_limit
    "body":       str,          # raw body text lines joined with "\n", or "", subject to body_limit
}
```

`_block_to_dict(block, lines, include_text, notes_limit, body_limit)`
converts a `_HeadingBlock` to this dict.  Notes and body are produced
via `_apply_text_limit` (§8.11) with their respective limits.

---

## 8. Parsing Pipeline

### 8.1 `_read_file(file: str) -> list[str]`

Reads the file as UTF-8 and returns a list of lines with their
newline characters preserved.  Uses `open(file, encoding="utf-8")` +
`readlines()`.

Raises `FileNotFoundError` (built-in) if the path does not exist.

### 8.2 `_write_file(file: str, lines: list[str]) -> None`

Atomic write: write `lines` to a temp file in the same directory as
`file` (using `tempfile.NamedTemporaryFile(dir=..., delete=False)`),
then call `os.replace(tmp_path, file)`.

Preserves the original file's trailing-newline state: if the last
line of the original `lines` list ends with `\n`, the written file
does too; if not, neither does it.  (This is automatic when lines are
from `readlines()`.)

### 8.3 `_parse_todos(lines: list[str]) -> dict`

Scans `lines` for a `#+TODO:` (case-insensitive) file keyword before
the first heading line (i.e., while the line does not start with `*`).

```python
_TODO_RE = re.compile(r'^#\+TODO:\s*(.+)$', re.IGNORECASE)
```

Splits the value on `|`: everything before `|` is active states,
everything after is done states.  Each state is an uppercase word.

Returns `{"active": [...], "done": [...]}`.  If no `#+TODO:` line
is found, returns `{"active": ["TODO"], "done": ["DONE"]}`.

### 8.4 `_build_heading_re(todos: dict) -> re.Pattern`

Builds and compiles the heading-line regex from the file's known TODO
keywords.  Called once per `_parse_file` invocation.

```python
all_kw = todos["active"] + todos["done"]
kw_pat = "|".join(re.escape(k) for k in all_kw)
pattern = (
    r'^(\*+)\s+'
    r'(?:(' + kw_pat + r')\s+)?'
    r'(?:\[#([A-Z])\]\s+)?'
    r'(.*?)'
    r'(?:\s+(:[A-Za-z0-9_@#%][A-Za-z0-9_@#%:]*:))?'
    r'\s*$'
)
return re.compile(pattern)
```

Groups: (1) stars, (2) TODO keyword or None, (3) priority letter or
None, (4) title text, (5) raw tags string `:tag1:tag2:` or None.

Tags are extracted from group 5 with:
`[t for t in raw.split(':') if t]` where `raw = m.group(5) or ""`.

### 8.5 `_is_planning_line(line: str) -> bool`

Returns `True` if the (stripped) line starts with or contains one of
`SCHEDULED:`, `DEADLINE:`, or `CLOSED:` as a token, and does not
start with `*` (i.e., is not a heading).

```python
stripped = line.strip()
return (
    not stripped.startswith('*') and
    any(kw in stripped for kw in _PLANNING_KEYWORDS)
)
```

### 8.6 `_parse_properties_drawer`

```python
def _parse_properties_drawer(
    lines: list[str],
    start: int,
    file: str,
) -> tuple[int, int, str, dict[str, str]]
```

Given that `lines[start]` matches `:PROPERTIES:`, parses the drawer.

Returns `(props_start, props_end, custom_id, properties)` where
`props_start == start` and `props_end` is the index of the `:END:`
line.

```python
_PROPS_OPEN  = re.compile(r'^\s*:PROPERTIES:\s*$')
_PROPS_ENTRY = re.compile(r'^\s*:([^:]+):\s*(.*?)\s*$')
_PROPS_END   = re.compile(r'^\s*:END:\s*$')
```

Raises `OrgParseError` if:
- No `:END:` line is found before the next heading or EOF
- A node-property line does not match `_PROPS_ENTRY`

### 8.7 `_parse_content_after_drawer`

```python
def _parse_content_after_drawer(
    lines: list[str],
    start: int,
    section_end: int,
) -> tuple[int | None, int, int | None, int]
```

Returns `(notes_start, notes_end, timestamp_idx, body_start)`.

**Note detection algorithm:**

A notes block is a sequence of org-mode list items immediately after
the PROPERTIES drawer, where each item header matches:

```python
_NOTE_HEADER = re.compile(r'^- Note \[')
```

and continuation lines match:

```python
_NOTE_CONT = re.compile(r'^  \S')  # exactly two leading spaces + content
```

Algorithm:

```
i = start
notes_start = None
in_note = False

while i < section_end:
    line = lines[i]
    if _NOTE_HEADER.match(line):
        if notes_start is None:
            notes_start = i
        in_note = True
        i += 1
    elif in_note and _NOTE_CONT.match(line):
        i += 1          # continuation of current note
    else:
        in_note = False
        break           # end of notes block

notes_end = i           # exclusive

# Timestamp line?
timestamp_idx = None
if i < section_end and _TIMESTAMP_LINE_RE.match(lines[i]):
    timestamp_idx = i
    i += 1

body_start = i
return notes_start, notes_end, timestamp_idx, body_start
```

```python
_TIMESTAMP_LINE_RE = re.compile(r'^\s*<\d{4}-\d{2}-\d{2}[^>]*>\s*$')
```

### 8.8 `_parse_file`

```python
def _parse_file(lines: list[str], file: str) -> tuple[dict, list[_HeadingBlock]]
```

Returns `(todos, blocks)`.

Algorithm:

1. `todos = _parse_todos(lines)`
2. `heading_re = _build_heading_re(todos)`
3. Scan `lines` with index `i`:
   - On a heading match: parse its block (planning, props, content)
     using helpers above.
   - `section_end` = index of the next `*`-prefixed line, or
     `len(lines)`.
   - Append `_HeadingBlock` to `blocks`.
   - Advance `i` by 1 (not by section length — we enumerate nested
     headings by continuing the scan).
4. After building `blocks`, check for duplicate CUSTOM_IDs:
   ```python
   seen = {}
   for b in blocks:
       if b.custom_id:
           if b.custom_id in seen:
               raise DuplicateIdError(...)
           seen[b.custom_id] = b.heading_idx + 1
   ```
5. Return `(todos, blocks)`.

**Note on section_end during scan:** to find the next heading line
starting from position `j`, scan forward without considering level:

```python
def _next_heading_idx(lines: list[str], start: int) -> int:
    for i in range(start, len(lines)):
        if lines[i].startswith('*'):
            return i
    return len(lines)
```

### 8.9 `_find_in_blocks`

```python
def _find_in_blocks(
    blocks: list[_HeadingBlock],
    id: str,
) -> _HeadingBlock | None
```

Scans `blocks` linearly for `custom_id == id`.  Returns `None` if not
found.  Linear scan is sufficient: issue files have fewer than 100
headings and a full parse already costs more than the scan.

### 8.10 `_block_to_dict`

```python
def _block_to_dict(
    block: _HeadingBlock,
    lines: list[str],
    include_text: bool = False,
    notes_limit: int | None = 300,
    body_limit: int | None = 300,
) -> dict
```

Builds the public `HeadingDict` from a `_HeadingBlock`.  When
`include_text` is True, adds the `"notes"` and `"body"` keys.  When
False (default), omits both.

Body text: slice `lines[block.body_start:block.end_idx]`, then apply
`body_limit` via `_apply_text_limit`.

Notes text: slice `lines[block.notes_start:block.notes_end]` (empty
list when `notes_start is None`), then apply `notes_limit` via
`_apply_text_limit`.

### 8.11 `_apply_text_limit`

```python
def _apply_text_limit(lines_slice: list[str], limit: int | None) -> str:
```

Joins lines with line-complete truncation. Used for both `notes` and
`body`.

```python
if limit == 0:
    return ""
if limit is None:
    return "".join(lines_slice)
result = []
total = 0
for line in lines_slice:
    result.append(line)
    total += len(line)
    if total >= limit:
        break
return "".join(result)
```

Lines are never split. The result may exceed `limit` by up to one
line's length. This is intentional: a truncated line is harder to
reason about than a slightly-over-limit complete line.

---

## 9. ID Generation

### 9.1 `_slug(title: str, existing_ids: set[str]) -> str`

Implements the Pandoc-compatible slug algorithm:

```
1. title.lower()
2. Replace spaces with hyphens
3. Remove chars not in [a-z0-9-]
4. Collapse consecutive hyphens: re.sub(r'-+', '-', s)
5. Strip leading/trailing hyphens: s.strip('-')
6. Truncate to _SLUG_MAX (40) chars, preferring a hyphen boundary:
       if len(s) > _SLUG_MAX:
           cut = s.rfind('-', 0, _SLUG_MAX)
           s = s[:cut] if cut > 0 else s[:_SLUG_MAX]
7. Collision resolution: if s in existing_ids, try s+"-2", s+"-3", …
```

Empty title edge case: if the slug reduces to `""` (e.g., title is
all special characters), use `"heading"` as the base.

### 9.2 `_assign_custom_ids`

```python
def _assign_custom_ids(
    lines: list[str],
    blocks: list[_HeadingBlock],
    id_generator: callable,
) -> list[str]
```

Assigns CUSTOM_IDs to all blocks where `custom_id == ""`.  Returns a
new `lines` list with the insertions applied.

**Why bottom-up:** inserting lines into a list shifts all subsequent
indices.  By processing headings in reverse order (highest
`heading_idx` first), insertions below a heading do not affect the
indices of headings above it.

Algorithm:

```
existing_ids = {b.custom_id for b in blocks if b.custom_id}
to_assign = [b for b in blocks if not b.custom_id]
# Sort descending so we edit from bottom of file upward
to_assign.sort(key=lambda b: b.heading_idx, reverse=True)

for block in to_assign:
    new_id = id_generator(block.title, existing_ids)
    existing_ids.add(new_id)
    block.custom_id = new_id
    lines = _insert_custom_id_into_lines(lines, block, new_id)
    # Note: block indices below this point are now stale, but
    # we process bottom-up so they will not be used again.

return lines
```

`_insert_custom_id_into_lines(lines, block, new_id)`:

- If `block.props_start is not None`: insert
  `f":CUSTOM_ID: {new_id}\n"` after `lines[block.props_start]` (i.e.,
  as the first entry in the existing drawer).
- If `block.props_start is None`: determine the insertion point:
  - After `lines[block.planning_idx]` if planning exists, else
  - After `lines[block.heading_idx]`
  - Insert three lines: `:PROPERTIES:\n`, `:CUSTOM_ID: {new_id}\n`,
    `:END:\n`

---

## 10. Timestamp Utilities

### 10.1 `_day_name(date_str: str) -> str`

```python
import datetime
def _day_name(date_str: str) -> str:
    return datetime.date.fromisoformat(date_str).strftime('%a')
```

Returns the three-letter abbreviated day name (e.g., `"Mon"`).
`fromisoformat` raises `ValueError` on bad input, which propagates.

### 10.2 `_now_inactive_ts() -> str`

```python
def _now_inactive_ts() -> str:
    now = datetime.datetime.now()
    return now.strftime("[%Y-%m-%d %a %H:%M]")
```

Used for auto-CLOSED timestamps and note headers.

---

## 11. Editing Helpers

### 11.1 `_build_heading_line`

```python
def _build_heading_line(
    level: int,
    todo: str,
    priority: str,
    title: str,
    tags: list[str],
) -> str
```

Reconstructs a heading line from components.  Returns a string ending
with `\n`.

```
stars = '*' * level
parts = [stars]
if todo:
    parts.append(todo)
if priority:
    parts.append(f"[#{priority}]")
parts.append(title)
if tags:
    tag_str = ':' + ':'.join(tags) + ':'
    return ' '.join(parts) + '  ' + tag_str + '\n'  # two spaces before tags
else:
    return ' '.join(parts) + '\n'
```

Note: org-mode convention is to right-align the tags column, but this
module uses two spaces before tags for simplicity and Emacs
compatibility (Emacs re-aligns on save).

### 11.2 `_edit_properties_drawer`

```python
def _edit_properties_drawer(
    lines: list[str],
    block: _HeadingBlock,
    props_set: dict[str, str],
    props_remove: list[str],
) -> list[str]
```

Returns a new `lines` list with the PROPERTIES drawer edited in place.
Operates on the slice `lines[block.props_start : block.props_end + 1]`.

Algorithm:

1. Read existing properties (excluding CUSTOM_ID).
2. Apply `props_remove`: delete those keys if present.
3. Apply `props_set`: add or overwrite keys.
4. Rebuild the drawer lines:
   ```
   [':PROPERTIES:\n',
    f':CUSTOM_ID: {block.custom_id}\n',
    *(f':{k}: {v}\n' for k, v in updated_props.items()),
    ':END:\n']
   ```
   CUSTOM_ID is always written first.
5. If `props_remove` emptied all properties and no `props_set` was
   given, and the only remaining property would be CUSTOM_ID (which
   the module never removes), this is not an empty-drawer situation.
   The drawer is never removed by this helper because CUSTOM_ID always
   remains.
6. Splice the new drawer lines in place of the old ones.

**Rule:** CUSTOM_ID is always written first.  Remaining properties are
unordered; dict insertion order is used but not guaranteed to callers.

### 11.3 `_insert_note`

```python
def _insert_note(
    lines: list[str],
    block: _HeadingBlock,
    note_text: str,
    author: str,
) -> list[str]
```

Returns a new `lines` list with the note inserted immediately before
any existing notes (i.e., at `block.notes_start` if notes exist, or
at `block.props_end + 1` if no notes).

Note format:

```python
ts = _now_inactive_ts()
first_line = f"- Note {ts} by {author} \\\\\n"
# Continuation lines: indent each line of note_text with two spaces
continuation = [f"  {l}\n" for l in note_text.splitlines()]
note_lines = [first_line] + continuation
```

Multi-line `note_text` (text containing `\n`) is split and each line
becomes a two-space-indented continuation.  Single-line notes produce
one continuation line.

Insertion point:
- `block.notes_start` if `block.notes_start is not None`
- `block.props_end + 1` otherwise (right after `:END:`)

### 11.4 `_apply_closed_logic`

```python
def _apply_closed_logic(
    planning: str,
    old_todo: str,
    new_todo: str,
    done_states: list[str],
) -> str
```

Pure function.  Returns the modified planning string after applying
the auto-CLOSED behavior described in the requirements (§5.3).

Rules:

- `new_todo` in `done_states` and `CLOSED:` not in `planning`:
  append `f"CLOSED: {_now_inactive_ts()}"` (with leading space if
  `planning` is non-empty).
- `new_todo` not in `done_states` and `old_todo` in `done_states`:
  remove the `CLOSED: [...]` component from `planning`.  Use:
  ```python
  _CLOSED_COMP_RE = re.compile(r'CLOSED:\s*\[[^\]]*\]\s*')
  planning = _CLOSED_COMP_RE.sub('', planning).strip()
  ```
- Any other case: return `planning` unchanged.

---

## 12. Public Function Docstrings and Validation

### 12.1 `list_headings`

```python
def list_headings(
    file: str,
    todo_filter: list[str] | None = None,
    tag_filter: list[str] | None = None,
    priority_filter: str | None = None,
    id_generator: callable | None = None,
) -> list[dict]:
    """Return heading records from an org file, assigning missing CUSTOM_IDs.

    Reads the file, assigns a CUSTOM_ID to every heading that lacks one
    (writing the file if any IDs were added), then returns the matching
    headings as a list of dicts.

    Call this function first before using get_heading or update_heading.
    It normalizes the file so all headings have stable IDs and detects
    duplicate IDs before you proceed.

    Args:
        file: Path to the org file.
        todo_filter: If given, return only headings whose todo keyword
            is one of these strings.  Pass [""] to return headings with
            no TODO keyword.
        tag_filter: If given, return only headings that have at least
            one tag in this list.
        priority_filter: A string of priority letters to match, e.g.
            "AB" returns only A and B priority headings.
            Use " " (space) to match headings with no explicit priority
            (which org-mode sorts as Normal / B equivalent).
            Use " B" to match both no-priority and explicit B headings
            (all Normal-priority items).  Use " AB" to match High and
            Normal priority items regardless of whether priority is
            explicit.  Pass None or "" to skip priority filtering.
        id_generator: Optional callable(title, existing_ids) -> str
            used when assigning new CUSTOM_IDs.  Defaults to the
            built-in slug generator.

    Returns:
        List of HeadingDict records (see module docstring).  Does not
        include 'notes' or 'body' keys.

    Raises:
        FileNotFoundError: file does not exist.
        OrgParseError: malformed PROPERTIES drawer.
        DuplicateIdError: two headings share the same CUSTOM_ID.
    """
```

**Algorithm summary:**

1. `lines = _read_file(file)`
2. `todos, blocks = _parse_file(lines, file)` (raises DuplicateIdError
   if needed)
3. `lines = _assign_custom_ids(lines, blocks, id_generator or _slug)`
   If any IDs were assigned, `_write_file(file, lines)` and re-parse.
4. Apply filters (AND logic):
   - `todo_filter`: `block.todo in todo_filter`
   - `tag_filter`: `any(t in block.tags for t in tag_filter)`
   - `priority_filter`: build a set of chars from the string; `" "`
     (space char) matches headings with `priority == ""` (no explicit
     priority, which org-mode sorts as B/Normal)
5. Return `[_block_to_dict(b, lines) for b in matching_blocks]`

### 12.2 `list_titles`

```python
def list_titles(
    file: str,
    todo_filter: list[str] | None = None,
    tag_filter: list[str] | None = None,
    priority_filter: str | None = None,
    id_generator: callable | None = None,
) -> list[dict]:
    """Return id+title pairs for matching headings.

    Lightweight alternative to list_headings for browsing workflows.
    Delegates to list_headings internally; has the same side effect of
    assigning missing CUSTOM_IDs and writing the file if any were added.

    Args:
        file, todo_filter, tag_filter, priority_filter, id_generator:
            Same as list_headings.

    Returns:
        List of {"id": str, "title": str} dicts, one per matching
        heading.

    Raises:
        FileNotFoundError, OrgParseError, DuplicateIdError: same as
        list_headings.
    """
```

**Algorithm:** call `list_headings` with all arguments, return:

```python
[{"id": d["id"], "title": d["title"]} for d in results]
```

---

### 12.3 `get_heading`

```python
def get_heading(
    file: str,
    id: str,
    notes_limit: int | None = 300,
    body_limit: int | None = 300,
) -> dict | None:
    """Return the full record for one heading, or None if not found.

    Does not modify the file.

    Args:
        file: Path to the org file.
        id: CUSTOM_ID of the heading to retrieve.
        notes_limit: Maximum characters of notes text to return
            (line-complete: complete lines until total >= limit).
            0 returns "".  None returns full notes.  Default: 300.
        body_limit: Maximum characters of body text to return
            (line-complete, same convention as notes_limit).
            0 returns "".  None returns full body.  Default: 300.

    Returns:
        HeadingDict with 'notes' and 'body' keys added, or None if
        no heading with this CUSTOM_ID exists in the file.

    Raises:
        FileNotFoundError: file does not exist.
        OrgParseError: malformed PROPERTIES drawer.
    """
```

### 12.4 `get_text`

```python
def get_text(
    file: str,
    id: str,
    notes_limit: int | None = 300,
    body_limit: int | None = 300,
) -> dict | None:
    """Return only notes and body for one heading.  Does not modify the file.

    Use after list_headings when you already have metadata and only need
    text, or after list_titles when metadata is not needed at all.

    Args:
        file: Path to the org file.
        id: CUSTOM_ID of the heading.
        notes_limit: Maximum characters of notes (line-complete).
            0 returns "".  None returns full notes.  Default: 300.
        body_limit: Maximum characters of body (line-complete).
            0 returns "".  None returns full body.  Default: 300.

    Returns:
        {"notes": str, "body": str}, or None if CUSTOM_ID not found.

    Raises:
        FileNotFoundError: file does not exist.
        OrgParseError: malformed PROPERTIES drawer.
    """
```

**Algorithm:** read and parse file, find block via `_find_in_blocks`.
If not found, return `None`.  Otherwise call `_block_to_dict` with
`include_text=True`, `notes_limit=notes_limit`,
`body_limit=body_limit`, then return only the `"notes"` and `"body"`
keys from the result.

---

### 12.5 `update_heading`

```python
def update_heading(
    file: str,
    id: str,
    changes: dict,
    author: str = "",
) -> dict:
    """Apply changes to a heading's metadata.  Returns the updated record.

    Note: when 'note' is in changes, author must be a non-empty string.
    Claude should pass the user's name or its own name from memory.

    Makes only the minimum line edits required by the changes dict.
    All other lines are passed through unchanged.

    Args:
        file: Path to the org file.
        id: CUSTOM_ID of the heading to update.
        changes: Dict of changes to apply.  All keys are optional.
            Absent key or key=None: leave that field unchanged.

            Key             Type            Effect
            ─────────────── ─────────────── ───────────────────────────────
            todo            str | None      Set TODO keyword ("" removes it)
            priority        str | None      Set priority letter ("" removes)
            title           str | None      Replace heading title text
            tags_add        list[str]       Tags to add (idempotent)
            tags_remove     list[str]       Tags to remove (idempotent)
            planning        str | None      Replace SCHEDULED/DEADLINE
                                            components of the planning line.
                                            May not contain CLOSED: — that
                                            is managed automatically.
                                            ("" removes SCHEDULED/DEADLINE)
            properties_set  dict[str,str]   Properties to add/update
            properties_remove list[str]     Property keys to remove
            note            str | None      Text of note to insert
            timestamp       str | None      Active timestamp line ("" removes)

        author: Name to use in log notes (e.g., "Claude" or the user's
            name from memory).  Required when changes["note"] is
            present; raises ValueError otherwise.

    Returns:
        Updated HeadingDict (without 'body' key).

    Raises:
        FileNotFoundError: file does not exist.
        HeadingNotFoundError: no heading with this CUSTOM_ID found.
        OrgParseError: malformed PROPERTIES drawer.
        ValueError: invalid value in changes dict.  Message includes
            the offending key and a usage hint.

    ValueError messages:
        "title cannot be empty string; use None to leave unchanged"
        "tags_add contains empty string"
        "tags_remove contains empty string"
        "properties_remove contains empty string"
        "note cannot be empty string; use None to leave unchanged"
        "CUSTOM_ID cannot be set via properties_set"
        "CUSTOM_ID cannot be removed via properties_remove"
        "priority must be a single uppercase letter or ''; got '{v}'"
        "author is required when 'note' is provided"
        "planning may not contain CLOSED: — it is managed automatically;
         use todo= to transition to a done state"
    """
```

**Algorithm summary:**

1. Read, parse.  Find block.  Raise `HeadingNotFoundError` if absent.
2. Validate `changes` dict (see ValueError messages above).
3. Determine effective `todo`, `priority`, `title`, `tags`.
4. Build new heading line if any of those changed.
5. Determine effective `planning`:
   - Start from `block.planning`
   - Apply `_apply_closed_logic` if `todo` changed
   - Apply `changes["planning"]` if provided (takes precedence; but
     still ensure CLOSED: present if todo→done, see §5.3)
6. Rebuild planning line if changed.
7. Apply `properties_set` / `properties_remove` via
   `_edit_properties_drawer`.
8. Insert note via `_insert_note` if `changes["note"]` provided.
9. Apply timestamp change if `changes["timestamp"]` provided.
10. Write file atomically.  Return updated dict.

### 12.6 `add_heading`

```python
def add_heading(
    file: str,
    title: str,
    data: dict | None = None,
    parent_id: str | None = None,
    id_generator: callable | None = None,
) -> dict:
    """Insert a new heading and return its metadata record.

    Args:
        file: Path to the org file.
        title: Heading text (required; None or "" raises ValueError).
        data: Optional dict of initial values.  All keys optional.
            Absent key, None, or "" means do not write that field.

            Key         Type            Description
            ─────────── ─────────────── ───────────────────────────────
            level       int             Heading level (default: parent+1
                                        or 1 if no parent)
            todo        str             Initial TODO keyword
            priority    str             Priority letter
            tags        list[str]       Initial tags
            planning    str             Raw planning line string
            properties  dict[str,str]   Additional properties (not
                                        CUSTOM_ID; that is assigned)
            timestamp   str             Active timestamp string
            body        str             Initial body text.  A trailing
                                        newline is appended automatically
                                        if missing, so the next heading
                                        starts on its own line.

        parent_id: CUSTOM_ID of the parent heading.  New heading is
            inserted at the end of the parent's section.  If None, the
            new heading is appended at the end of the file.
        id_generator: Optional callable for CUSTOM_ID generation.

    Returns:
        HeadingDict for the new heading (without 'body' or 'notes' keys).

    Raises:
        FileNotFoundError: file does not exist.
        HeadingNotFoundError: parent_id given but not found.
        ValueError: title is None or "".
        ValueError: data["properties"] contains "CUSTOM_ID" key.
    """
```

**Insertion point:**

- `parent_id` is None: append after the last line of the file.
- `parent_id` given: find parent block.  The insertion point is
  `block.end_idx` of the parent.  But we want to insert *before* the
  next sibling/uncle, which is the first heading at a level ≤ parent's
  level after the parent's `heading_idx`.  Algorithm:

  ```python
  insert_at = parent_block.heading_idx + 1
  while insert_at < len(lines):
      m = heading_re.match(lines[insert_at])
      if m and len(m.group(1)) <= parent_block.level:
          break
      insert_at += 1
  # insert_at is now the index of the next sibling/uncle, or len(lines)
  ```

  This correctly handles deeply nested children under the parent.

**New heading block text** (in order):

```
{stars} [{todo}] [{priority}] {title} [{tags}]\n
[{planning}\n]
:PROPERTIES:\n
:CUSTOM_ID: {new_id}\n
[:{key}: {val}\n  ...]
:END:\n
[{timestamp}\n]
[{body lines}]
```

The PROPERTIES drawer is always written (CUSTOM_ID is always set).

### 12.7 `list_tags`

```python
def list_tags(file: str) -> list[str]:
    """Return sorted list of all tags used in the file.

    Includes tags declared in #+TAGS: and tags found on heading lines.
    Tags on headings but not in #+TAGS: are included.  Does not modify
    the file.

    Args:
        file: Path to the org file.

    Returns:
        Sorted list of unique tag strings (no colons).

    Raises:
        FileNotFoundError: file does not exist.
    """
```

**Algorithm:** Scan for `#+TAGS:` before first heading (same approach
as `_parse_todos`).  Then collect tags from all `_HeadingBlock.tags`
lists.  Union, sort.

```python
_TAGS_RE = re.compile(r'^#\+TAGS:\s*(.+)$', re.IGNORECASE)
```

Tags in `#+TAGS:` are space-separated.  Strip each token.

### 12.8 `list_todos`

```python
def list_todos(file: str) -> dict:
    """Return the TODO state configuration for the file.

    Args:
        file: Path to the org file.

    Returns:
        {"active": [...], "done": [...]}
        where active = states before | (work states)
        and   done   = states after  | (completion states).
        Default if no #+TODO: line: {"active": ["TODO"], "done": ["DONE"]}.

    Raises:
        FileNotFoundError: file does not exist.

    Example:
        For #+TODO: TODO WAIT HOLD | DEAD DONE, returns:
        {"active": ["TODO", "WAIT", "HOLD"], "done": ["DEAD", "DONE"]}
    """
```

Delegates to `_read_file` + `_parse_todos`.

### 12.9 `make_planning`

```python
def make_planning(
    keyword: str,
    date: str,
    time: str | None = None,
    end_date: str | None = None,
    end_time: str | None = None,
    active: bool = True,
) -> str:
    """Build one org-mode planning component or bare timestamp string.

    Pure function — no file I/O.  Compose multi-keyword planning lines
    by joining results with a space:

        " ".join([
            make_planning("SCHEDULED:", "2026-05-01"),
            make_planning("DEADLINE:", "2026-06-01"),
        ])
        # → "SCHEDULED: <2026-05-01 Fri> DEADLINE: <2026-06-01 Mon>"

    Args:
        keyword: One of "", "SCHEDULED:", "DEADLINE:", "CLOSED:".
            "" produces a bare timestamp.
        date: "YYYY-MM-DD".  Day name is computed automatically.
        time: Optional "H:MM" or "HH:MM".
        end_date: Optional "YYYY-MM-DD" for a date range.
        end_time: Optional "HH:MM" for a time range.  Requires time.
        active: When keyword is "", True → <...>, False → [...].
            Ignored for named keywords (bracket forced by keyword).

    Returns:
        A ready-to-use planning component string.  Examples:
            make_planning("SCHEDULED:", "2026-05-01")
            → "SCHEDULED: <2026-05-01 Fri>"

            make_planning("CLOSED:", "2026-04-21", "14:30")
            → "CLOSED: [2026-04-21 Tue 14:30]"

            make_planning("", "2026-04-21", "09:00", end_time="17:00")
            → "<2026-04-21 Tue 09:00-17:00>"

            make_planning("DEADLINE:", "2026-06-01", end_date="2026-06-03")
            → "DEADLINE: <2026-06-01 Mon>--<2026-06-03 Wed>"

            make_planning("", "2026-04-21", "09:00",
                          end_date="2026-06-03", end_time="17:00")
            → "<2026-04-21 Tue 09:00>--<2026-06-03 Wed 17:00>"

            make_planning("", "2026-04-21", active=False)
            → "[2026-04-21 Tue]"

    Raises:
        ValueError: keyword not one of the four valid values.
            Message: "keyword must be one of '', 'SCHEDULED:',
                      'DEADLINE:', 'CLOSED:'; got '{keyword}'"
        ValueError: date or end_date not valid YYYY-MM-DD.
            Message: "date must be YYYY-MM-DD; got '{date}'"
        ValueError: time or end_time not valid H:MM or HH:MM.
            Message: "time must be H:MM or HH:MM; got '{time}'"
        ValueError: end_time provided without time.
            Message: "end_time requires time to be set"
    """
```

**Algorithm:**

```python
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_TIME_RE  = re.compile(r'^\d{1,2}:\d{2}$')

# Determine bracket type
use_active = keyword in (SCHEDULED, DEADLINE) or (keyword == "" and active)
open_b  = '<' if use_active else '['
close_b = '>' if use_active else ']'

# Build start timestamp body
body = date + ' ' + _day_name(date)
if time:
    body += ' ' + time
    if end_time and not end_date:
        body += '-' + end_time   # same-day time range

start_ts = open_b + body + close_b

# Build end timestamp if range
if end_date:
    end_body = end_date + ' ' + _day_name(end_date)
    if end_time:
        end_body += ' ' + end_time
    end_ts = open_b + end_body + close_b
    ts = start_ts + '--' + end_ts
else:
    ts = start_ts

return (keyword + ' ' + ts).strip() if keyword else ts
```

---

## 13. Validation Helpers

Small internal functions to keep validation out of public function bodies.

### `_validate_changes(changes: dict) -> None`

Raises `ValueError` for any of:

- `changes.get("title") == ""`
- `changes.get("note") == ""`
- `"" in changes.get("tags_add", [])` — empty string in list
- `"" in changes.get("tags_remove", [])` — empty string in list
- `"" in changes.get("properties_remove", [])` — empty string in list
- `"CUSTOM_ID" in changes.get("properties_set", {})` — managed key
- `"CUSTOM_ID" in changes.get("properties_remove", [])` — managed key
- `priority := changes.get("priority")` is not None and not a single
  uppercase letter and not `""`:
  `f"priority must be a single uppercase letter or ''; got '{priority}'"`
- `"note" in changes and changes["note"] is not None and not author`:
  `"author is required when 'note' is provided"`
- `planning := changes.get("planning")` is not None and
  `"CLOSED:" in planning.upper()`:
  `"planning may not contain CLOSED: — it is managed automatically; use todo= to transition to a done state"`

### `_validate_date(date: str, param: str) -> None`

Validates `YYYY-MM-DD` format by regex then `datetime.date.fromisoformat`.
Raises `ValueError: f"{param} must be YYYY-MM-DD; got '{date}'"`.

### `_validate_time(t: str, param: str) -> None`

Validates `H:MM` or `HH:MM` format.
Raises `ValueError: f"{param} must be H:MM or HH:MM; got '{t}'"`.

---

## 14. Design Decisions

### Why no `username` in module config

The `author` field for log notes is passed as an explicit `author`
parameter to `update_heading` (default `""`).  This is cleaner than a
module-level mutable `configure()` call, which would be stateful and
hard for Claude to reason about.  In Cowork usage, Claude passes its
name or the user's name from memory.

### Why `add_heading` always writes a PROPERTIES drawer

Every heading needs a CUSTOM_ID before it can be targeted by
`get_heading` or `update_heading`.  Writing the drawer on add
prevents the "missing ID" case entirely for newly created headings.

### Why `_parse_file` is always called (no partial parse)

Org files in this use case are typically < 500 lines with fewer than
100 headings.  A full parse takes < 1ms.  A linear scan of the block
list is equally fast.  Attempting a partial parse or hint-based
shortcut would add complexity for negligible gain.

### Why `planning` may not contain `CLOSED:`

`CLOSED:` timestamps are managed automatically when `todo` transitions
to or from a done state, mirroring how Emacs org-mode itself manages
them.  Allowing callers to write `CLOSED:` directly would require
merging two sources of truth for the same planning component.  Keeping
`CLOSED:` under the module's sole control eliminates that complexity.

### Notes detection boundary

Notes are detected strictly: a block is a notes block only if it
begins immediately after the PROPERTIES drawer with a `- Note [`
pattern.  If the first line after the drawer is a regular list item
(`- `) that is not a note, it is treated as body text, not notes.
This prevents misclassification of body lists.

### `planning` is always a raw string

The module does not parse individual components out of the planning
line.  Callers compose planning lines using `make_planning()` and pass
raw strings.  This keeps the module's parsing surface minimal and
avoids maintaining a planning-line AST.

---

## 15. Open Design Questions

1. **Note author when `author=""`:** Three options:

   - **Option 1** — include `"by "` anyway:
     `"- Note [2026-04-22 Wed 14:30] by \\"`  (looks broken, trailing "by")
   - **Option 2** — omit the `"by …"` clause entirely:
     `"- Note [2026-04-22 Wed 14:30] \\"` (clean but no attribution)
   - **Option 3** — require non-empty `author` whenever `note` is in
     `changes`; raise `ValueError: "author is required when 'note' is
     provided"`.

   *(Resolved — Option 3: require non-empty `author` when `note` is
   provided; raise ValueError otherwise.)*

2. **`add_heading` body newline handling:** *(Resolved — yes, append
   `\n` if missing.)*

3. **`priority_filter` space = no-priority:** *(Resolved — space char
   `" "` in the filter string means no explicit priority, which
   org-mode sorts as B / Normal.  `" B"` matches all Normal-priority
   items; `" AB"` matches High and Normal.)*
