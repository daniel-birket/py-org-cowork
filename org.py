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

import re
import os
import datetime
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCHEDULED = "SCHEDULED:"
DEADLINE  = "DEADLINE:"
CLOSED    = "CLOSED:"

_PLANNING_KEYWORDS = (SCHEDULED, DEADLINE, CLOSED)

_DEFAULT_ACTIVE = ["TODO"]
_DEFAULT_DONE   = ["DONE"]

_SLUG_MAX = 40


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class HeadingNotFoundError(Exception):
    """Raised when a CUSTOM_ID is not found in the file."""

class OrgParseError(Exception):
    """Raised when a PROPERTIES drawer is malformed and cannot be safely edited."""

class DuplicateIdError(Exception):
    """Raised by list_headings when two headings share the same CUSTOM_ID."""


# ---------------------------------------------------------------------------
# Internal data model
# ---------------------------------------------------------------------------

@dataclass
class _HeadingBlock:
    # position fields (0-based indices into lines list)
    heading_idx:   int
    planning_idx:  int | None
    props_start:   int | None
    props_end:     int | None
    notes_start:   int | None
    notes_end:     int
    timestamp_idx: int | None
    body_start:    int
    end_idx:       int           # exclusive: index of next heading or len(lines)

    # parsed metadata
    level:      int
    todo:       str
    priority:   str
    title:      str
    tags:       list[str]
    custom_id:  str
    properties: dict[str, str]
    planning:   str
    timestamp:  str


# ---------------------------------------------------------------------------
# Compiled regex patterns
# ---------------------------------------------------------------------------

_TODO_RE        = re.compile(r'^#\+TODO:\s*(.+)$', re.IGNORECASE)
_TAGS_RE        = re.compile(r'^#\+TAGS:\s*(.+)$', re.IGNORECASE)
_PROPS_OPEN     = re.compile(r'^\s*:PROPERTIES:\s*$')
_PROPS_ENTRY    = re.compile(r'^\s*:([^:]+):\s*(.*?)\s*$')
_PROPS_END      = re.compile(r'^\s*:END:\s*$')
_NOTE_HEADER    = re.compile(r'^- Note \[')
_NOTE_CONT      = re.compile(r'^  \S')
_TIMESTAMP_LINE_RE = re.compile(r'^\s*<\d{4}-\d{2}-\d{2}[^>]*>\s*$')
_CLOSED_COMP_RE = re.compile(r'CLOSED:\s*\[[^\]]*\]\s*')
_DATE_RE        = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_TIME_RE        = re.compile(r'^\d{1,2}:\d{2}$')


# ---------------------------------------------------------------------------
# File I/O helpers
# ---------------------------------------------------------------------------

def _read_file(file: str) -> list[str]:
    """Read file as UTF-8 and return lines with newlines preserved."""
    with open(file, encoding="utf-8") as fh:
        return fh.readlines()


def _write_file(file: str, lines: list[str]) -> None:
    """Atomically write lines to file using a same-directory temp file."""
    dir_ = os.path.dirname(os.path.abspath(file))
    fd, tmp = tempfile.mkstemp(dir=dir_)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.writelines(lines)
        os.replace(tmp, file)
    except Exception:
        os.unlink(tmp)
        raise


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def _parse_todos(lines: list[str]) -> dict:
    """Return {"active": [...], "done": [...]} from #+TODO: or defaults."""
    for line in lines:
        if line.startswith('*'):
            break
        m = _TODO_RE.match(line)
        if m:
            value = m.group(1)
            if '|' in value:
                before, after = value.split('|', 1)
                active = before.split()
                done   = after.split()
            else:
                active = value.split()
                done   = []
            return {"active": [s.upper() for s in active],
                    "done":   [s.upper() for s in done]}
    return {"active": _DEFAULT_ACTIVE[:], "done": _DEFAULT_DONE[:]}


def _build_heading_re(todos: dict) -> re.Pattern:
    """Build heading regex from known TODO keywords."""
    all_kw  = todos["active"] + todos["done"]
    kw_pat  = "|".join(re.escape(k) for k in all_kw)
    pattern = (
        r'^(\*+)\s+'
        r'(?:(' + kw_pat + r')\s+)?'
        r'(?:\[#([A-Z])\]\s+)?'
        r'(.*?)'
        r'(?:\s+(:[A-Za-z0-9_@#%][A-Za-z0-9_@#%:]*:))?'
        r'\s*$'
    )
    return re.compile(pattern)


def _is_planning_line(line: str) -> bool:
    """Return True if line is a planning line (SCHEDULED/DEADLINE/CLOSED)."""
    stripped = line.strip()
    return (
        not stripped.startswith('*') and
        any(kw in stripped for kw in _PLANNING_KEYWORDS)
    )


def _parse_properties_drawer(
    lines: list[str],
    start: int,
    file: str,
) -> tuple[int, int, str, dict[str, str]]:
    """Parse PROPERTIES drawer starting at lines[start].

    Returns (props_start, props_end, custom_id, properties).
    Raises OrgParseError if malformed.
    """
    custom_id  = ""
    properties = {}
    i = start + 1
    while i < len(lines):
        line = lines[i]
        if _PROPS_END.match(line):
            return start, i, custom_id, properties
        if line.startswith('*'):
            break
        m = _PROPS_ENTRY.match(line)
        if not m:
            raise OrgParseError(
                f"Malformed :PROPERTIES: drawer starting at line {start} "
                f"in '{file}': unexpected line: {line!r}"
            )
        key, val = m.group(1).strip(), m.group(2).strip()
        if key == "CUSTOM_ID":
            custom_id = val
        else:
            properties[key] = val
        i += 1
    raise OrgParseError(
        f"Malformed :PROPERTIES: drawer starting at line {start} "
        f"in '{file}': no :END: found"
    )


def _parse_content_after_drawer(
    lines: list[str],
    start: int,
    section_end: int,
) -> tuple[int | None, int, int | None, int]:
    """Parse notes, optional timestamp, and body start after the drawer.

    Returns (notes_start, notes_end, timestamp_idx, body_start).
    """
    i           = start
    notes_start = None
    in_note     = False

    while i < section_end:
        line = lines[i]
        if _NOTE_HEADER.match(line):
            if notes_start is None:
                notes_start = i
            in_note = True
            i += 1
        elif in_note and _NOTE_CONT.match(line):
            i += 1
        else:
            in_note = False
            break

    notes_end = i

    timestamp_idx = None
    if i < section_end and _TIMESTAMP_LINE_RE.match(lines[i]):
        timestamp_idx = i
        i += 1

    body_start = i
    return notes_start, notes_end, timestamp_idx, body_start


def _next_heading_idx(lines: list[str], start: int) -> int:
    """Return index of next heading line at or after start, or len(lines)."""
    for i in range(start, len(lines)):
        if lines[i].startswith('*'):
            return i
    return len(lines)


def _parse_file(lines: list[str], file: str) -> tuple[dict, list[_HeadingBlock]]:
    """Parse all headings from lines.  Returns (todos, blocks).

    Raises DuplicateIdError if two headings share a CUSTOM_ID.
    """
    todos      = _parse_todos(lines)
    heading_re = _build_heading_re(todos)
    blocks: list[_HeadingBlock] = []

    i = 0
    while i < len(lines):
        m = heading_re.match(lines[i])
        if not m:
            i += 1
            continue

        heading_idx  = i
        level        = len(m.group(1))
        todo         = m.group(2) or ""
        priority     = m.group(3) or ""
        title        = (m.group(4) or "").strip()
        raw_tags     = m.group(5) or ""
        tags         = [t for t in raw_tags.split(':') if t]

        section_end  = _next_heading_idx(lines, heading_idx + 1)

        j            = heading_idx + 1
        planning_idx = None
        props_start  = None
        props_end    = None
        custom_id    = ""
        properties   = {}
        planning     = ""

        if j < section_end and _is_planning_line(lines[j]):
            planning_idx = j
            planning     = lines[j].strip()
            j += 1

        if j < section_end and _PROPS_OPEN.match(lines[j]):
            props_start, props_end, custom_id, properties = \
                _parse_properties_drawer(lines, j, file)
            j = props_end + 1

        after_start = j
        notes_start, notes_end, timestamp_idx, body_start = \
            _parse_content_after_drawer(lines, after_start, section_end)

        timestamp = lines[timestamp_idx].strip() if timestamp_idx is not None else ""

        blocks.append(_HeadingBlock(
            heading_idx   = heading_idx,
            planning_idx  = planning_idx,
            props_start   = props_start,
            props_end     = props_end,
            notes_start   = notes_start,
            notes_end     = notes_end,
            timestamp_idx = timestamp_idx,
            body_start    = body_start,
            end_idx       = section_end,
            level         = level,
            todo          = todo,
            priority      = priority,
            title         = title,
            tags          = tags,
            custom_id     = custom_id,
            properties    = properties,
            planning      = planning,
            timestamp     = timestamp,
        ))
        i += 1

    seen: dict[str, int] = {}
    for b in blocks:
        if b.custom_id:
            if b.custom_id in seen:
                raise DuplicateIdError(
                    f"Duplicate CUSTOM_ID '{b.custom_id}' at lines "
                    f"{seen[b.custom_id]} and {b.heading_idx} in '{file}'"
                )
            seen[b.custom_id] = b.heading_idx

    return todos, blocks


def _find_in_blocks(
    blocks: list[_HeadingBlock],
    id: str,
) -> _HeadingBlock | None:
    """Return the block with matching custom_id, or None."""
    for b in blocks:
        if b.custom_id == id:
            return b
    return None


# ---------------------------------------------------------------------------
# Text limiting
# ---------------------------------------------------------------------------

def _apply_text_limit(lines_slice: list[str], limit: int | None) -> str:
    """Join lines with line-complete truncation.

    limit=0 → "".  limit=None → all lines.  Otherwise include complete
    lines until total characters >= limit (may slightly exceed limit).
    """
    if limit == 0:
        return ""
    if limit is None:
        return "".join(lines_slice)
    result = []
    total  = 0
    for line in lines_slice:
        result.append(line)
        total += len(line)
        if total >= limit:
            break
    return "".join(result)


# ---------------------------------------------------------------------------
# Block → public dict
# ---------------------------------------------------------------------------

def _block_to_dict(
    block: _HeadingBlock,
    lines: list[str],
    include_text: bool = False,
    notes_limit: int | None = 300,
    body_limit: int | None = 300,
) -> dict:
    """Convert a _HeadingBlock to the public HeadingDict."""
    d = {
        "id":         block.custom_id,
        "title":      block.title,
        "level":      block.level,
        "todo":       block.todo,
        "priority":   block.priority,
        "tags":       list(block.tags),
        "planning":   block.planning,
        "properties": dict(block.properties),
        "timestamp":  block.timestamp,
        "head_line0": block.heading_idx,
        "body_line0": block.body_start,
        "end_line0":  block.end_idx,
    }
    if include_text:
        notes_lines = (
            lines[block.notes_start:block.notes_end]
            if block.notes_start is not None else []
        )
        body_lines = lines[block.body_start:block.end_idx]
        d["notes"] = _apply_text_limit(notes_lines, notes_limit)
        d["body"]  = _apply_text_limit(body_lines,  body_limit)
    return d


# ---------------------------------------------------------------------------
# ID generation
# ---------------------------------------------------------------------------

def _slug(title: str, existing_ids: set[str]) -> str:
    """Generate a Pandoc-compatible slug from title, avoiding existing_ids."""
    s = title.lower()
    s = s.replace(' ', '-')
    s = re.sub(r'[^a-z0-9-]', '', s)
    s = re.sub(r'-+', '-', s)
    s = s.strip('-')
    if not s:
        s = "heading"
    if len(s) > _SLUG_MAX:
        cut = s.rfind('-', 0, _SLUG_MAX)
        s = s[:cut] if cut > 0 else s[:_SLUG_MAX]
    base = s
    n    = 2
    while s in existing_ids:
        s = f"{base}-{n}"
        n += 1
    return s


def _insert_custom_id_into_lines(
    lines: list[str],
    block: _HeadingBlock,
    new_id: str,
) -> list[str]:
    """Return new lines list with CUSTOM_ID inserted for block."""
    lines = list(lines)
    if block.props_start is not None:
        insert_at = block.props_start + 1
        lines.insert(insert_at, f":CUSTOM_ID: {new_id}\n")
    else:
        if block.planning_idx is not None:
            insert_at = block.planning_idx + 1
        else:
            insert_at = block.heading_idx + 1
        drawer = [
            ":PROPERTIES:\n",
            f":CUSTOM_ID: {new_id}\n",
            ":END:\n",
        ]
        for offset, dl in enumerate(drawer):
            lines.insert(insert_at + offset, dl)
    return lines


def _assign_custom_ids(
    lines: list[str],
    blocks: list[_HeadingBlock],
    id_generator: callable,
) -> list[str]:
    """Assign CUSTOM_IDs to all blocks missing them.  Returns updated lines.

    Processes blocks bottom-up so insertions don't invalidate indices of
    headings above the current one.
    """
    existing_ids = {b.custom_id for b in blocks if b.custom_id}
    to_assign    = [b for b in blocks if not b.custom_id]
    to_assign.sort(key=lambda b: b.heading_idx, reverse=True)

    for block in to_assign:
        new_id = id_generator(block.title, existing_ids)
        existing_ids.add(new_id)
        block.custom_id = new_id
        lines = _insert_custom_id_into_lines(lines, block, new_id)

    return lines


# ---------------------------------------------------------------------------
# Timestamp utilities
# ---------------------------------------------------------------------------

def _day_name(date_str: str) -> str:
    """Return three-letter day abbreviation for a YYYY-MM-DD string."""
    return datetime.date.fromisoformat(date_str).strftime('%a')


def _now_inactive_ts() -> str:
    """Return current datetime as an org inactive timestamp [YYYY-MM-DD Day HH:MM]."""
    now = datetime.datetime.now()
    return now.strftime("[%Y-%m-%d %a %H:%M]")


# ---------------------------------------------------------------------------
# Editing helpers
# ---------------------------------------------------------------------------

def _build_heading_line(
    level: int,
    todo: str,
    priority: str,
    title: str,
    tags: list[str],
) -> str:
    """Reconstruct a heading line from components.  Returns string ending with \\n."""
    stars = '*' * level
    parts = [stars]
    if todo:
        parts.append(todo)
    if priority:
        parts.append(f"[#{priority}]")
    parts.append(title)
    if tags:
        tag_str = ':' + ':'.join(tags) + ':'
        return ' '.join(parts) + '  ' + tag_str + '\n'
    return ' '.join(parts) + '\n'


def _edit_properties_drawer(
    lines: list[str],
    block: _HeadingBlock,
    props_set: dict[str, str],
    props_remove: list[str],
) -> list[str]:
    """Return new lines list with PROPERTIES drawer edited in place."""
    updated = dict(block.properties)
    for key in props_remove:
        updated.pop(key, None)
    updated.update(props_set)

    new_drawer = [":PROPERTIES:\n", f":CUSTOM_ID: {block.custom_id}\n"]
    new_drawer += [f":{k}: {v}\n" for k, v in updated.items()]
    new_drawer += [":END:\n"]

    lines = list(lines)
    lines[block.props_start : block.props_end + 1] = new_drawer
    return lines


def _insert_note(
    lines: list[str],
    block: _HeadingBlock,
    note_text: str,
    author: str,
) -> list[str]:
    """Return new lines list with a log note inserted before existing notes."""
    ts         = _now_inactive_ts()
    first_line = f"- Note {ts} by {author} \\\\\n"
    cont_lines = [f"  {l}\n" for l in note_text.splitlines()]
    note_lines = [first_line] + cont_lines

    if block.notes_start is not None:
        insert_at = block.notes_start
    else:
        insert_at = block.props_end + 1

    lines = list(lines)
    for offset, nl in enumerate(note_lines):
        lines.insert(insert_at + offset, nl)
    return lines


def _apply_closed_logic(
    planning: str,
    old_todo: str,
    new_todo: str,
    done_states: list[str],
) -> str:
    """Add or remove CLOSED: component based on todo state transition."""
    if new_todo in done_states and "CLOSED:" not in planning:
        ts      = _now_inactive_ts()
        prefix  = planning + " " if planning else ""
        return prefix + f"CLOSED: {ts}"
    if new_todo not in done_states and old_todo in done_states:
        planning = _CLOSED_COMP_RE.sub('', planning).strip()
    return planning


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _validate_changes(changes: dict, author: str) -> None:
    """Raise ValueError for any invalid entry in changes dict."""
    if changes.get("title") == "":
        raise ValueError("title cannot be empty string; use None to leave unchanged")
    if changes.get("note") == "":
        raise ValueError("note cannot be empty string; use None to leave unchanged")
    if "" in changes.get("tags_add", []):
        raise ValueError("tags_add contains empty string")
    if "" in changes.get("tags_remove", []):
        raise ValueError("tags_remove contains empty string")
    if "" in changes.get("properties_remove", []):
        raise ValueError("properties_remove contains empty string")
    if "CUSTOM_ID" in changes.get("properties_set", {}):
        raise ValueError("CUSTOM_ID cannot be set via properties_set")
    if "CUSTOM_ID" in changes.get("properties_remove", []):
        raise ValueError("CUSTOM_ID cannot be removed via properties_remove")
    priority = changes.get("priority")
    if priority is not None and priority != "" and (
            len(priority) != 1 or not priority.isupper()):
        raise ValueError(
            f"priority must be a single uppercase letter or ''; got '{priority}'"
        )
    if "note" in changes and changes["note"] is not None and not author:
        raise ValueError("author is required when 'note' is provided")
    planning = changes.get("planning")
    if planning is not None and "CLOSED:" in planning.upper():
        raise ValueError(
            "planning may not contain CLOSED: — it is managed automatically; "
            "use todo= to transition to a done state"
        )


def _validate_date(date: str, param: str) -> None:
    """Raise ValueError if date is not YYYY-MM-DD."""
    if not _DATE_RE.match(date):
        raise ValueError(f"{param} must be YYYY-MM-DD; got '{date}'")
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise ValueError(f"{param} must be YYYY-MM-DD; got '{date}'")


def _validate_time(t: str, param: str) -> None:
    """Raise ValueError if t is not H:MM or HH:MM with valid hour/minute values."""
    if not _TIME_RE.match(t):
        raise ValueError(f"{param} must be H:MM or HH:MM; got '{t}'")
    h, m = t.split(':')
    if int(h) > 23 or int(m) > 59:
        raise ValueError(f"{param} must be H:MM or HH:MM; got '{t}'")


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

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
    gen   = id_generator or _slug
    lines = _read_file(file)
    todos, blocks = _parse_file(lines, file)

    ids_before = {b.custom_id for b in blocks if b.custom_id}
    lines = _assign_custom_ids(lines, blocks, gen)
    ids_after = {b.custom_id for b in blocks if b.custom_id}
    if ids_after != ids_before:
        _write_file(file, lines)
        todos, blocks = _parse_file(lines, file)

    priority_chars: set[str] | None = None
    if priority_filter:
        priority_chars = set(priority_filter)

    result = []
    for b in blocks:
        if todo_filter is not None and b.todo not in todo_filter:
            continue
        if tag_filter is not None and not any(t in b.tags for t in tag_filter):
            continue
        if priority_chars is not None:
            match_key = " " if b.priority == "" else b.priority
            if match_key not in priority_chars:
                continue
        result.append(_block_to_dict(b, lines))
    return result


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
        List of {"id": str, "title": str} dicts, one per matching heading.

    Raises:
        FileNotFoundError, OrgParseError, DuplicateIdError: same as
        list_headings.
    """
    results = list_headings(file, todo_filter, tag_filter,
                            priority_filter, id_generator)
    return [{"id": d["id"], "title": d["title"]} for d in results]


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
    lines = _read_file(file)
    _, blocks = _parse_file(lines, file)
    block = _find_in_blocks(blocks, id)
    if block is None:
        return None
    return _block_to_dict(block, lines, include_text=True,
                          notes_limit=notes_limit, body_limit=body_limit)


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
    lines = _read_file(file)
    _, blocks = _parse_file(lines, file)
    block = _find_in_blocks(blocks, id)
    if block is None:
        return None
    d = _block_to_dict(block, lines, include_text=True,
                       notes_limit=notes_limit, body_limit=body_limit)
    return {"notes": d["notes"], "body": d["body"]}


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
            --------------- --------------- -----------------------------------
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
        Updated HeadingDict (without 'notes' or 'body' keys).

    Raises:
        FileNotFoundError: file does not exist.
        HeadingNotFoundError: no heading with this CUSTOM_ID found.
        OrgParseError: malformed PROPERTIES drawer.
        ValueError: invalid value in changes dict.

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
    _validate_changes(changes, author)

    lines = _read_file(file)
    todos, blocks = _parse_file(lines, file)
    block = _find_in_blocks(blocks, id)
    if block is None:
        raise HeadingNotFoundError(
            f"No heading with CUSTOM_ID '{id}' found in '{file}'"
        )

    # Determine effective heading components
    new_todo     = changes["todo"]     if "todo"     in changes and changes["todo"]     is not None else block.todo
    new_priority = changes["priority"] if "priority" in changes and changes["priority"] is not None else block.priority
    new_title    = changes["title"]    if "title"    in changes and changes["title"]    is not None else block.title

    new_tags = list(block.tags)
    for t in changes.get("tags_add", []) or []:
        if t not in new_tags:
            new_tags.append(t)
    for t in changes.get("tags_remove", []) or []:
        if t in new_tags:
            new_tags.remove(t)

    heading_changed = (
        new_todo     != block.todo or
        new_priority != block.priority or
        new_title    != block.title or
        new_tags     != block.tags
    )
    if heading_changed:
        new_line = _build_heading_line(
            block.level, new_todo, new_priority, new_title, new_tags
        )
        lines = list(lines)
        lines[block.heading_idx] = new_line

    # Determine effective planning
    new_planning = block.planning
    if "todo" in changes and changes["todo"] is not None:
        new_planning = _apply_closed_logic(
            new_planning, block.todo, new_todo, todos["done"]
        )
    if "planning" in changes and changes["planning"] is not None:
        # Merge: preserve CLOSED: component, replace the rest
        closed_match = _CLOSED_COMP_RE.search(new_planning)
        closed_part  = closed_match.group(0).strip() if closed_match else ""
        user_planning = changes["planning"].strip()
        if closed_part and new_todo in todos["done"]:
            new_planning = (user_planning + " " + closed_part).strip() if user_planning else closed_part
        else:
            new_planning = user_planning

    if new_planning != block.planning:
        lines = list(lines)
        if block.planning_idx is not None:
            if new_planning:
                lines[block.planning_idx] = new_planning + "\n"
            else:
                del lines[block.planning_idx]
        elif new_planning:
            lines.insert(block.heading_idx + 1, new_planning + "\n")

    # Re-parse after heading/planning edits to get correct indices
    todos, blocks = _parse_file(lines, file)
    block = _find_in_blocks(blocks, id)

    # Properties
    props_set    = changes.get("properties_set")    or {}
    props_remove = changes.get("properties_remove") or []
    if props_set or props_remove:
        lines = _edit_properties_drawer(lines, block, props_set, props_remove)
        todos, blocks = _parse_file(lines, file)
        block = _find_in_blocks(blocks, id)

    # Note
    note = changes.get("note")
    if note is not None:
        lines = _insert_note(lines, block, note, author)
        todos, blocks = _parse_file(lines, file)
        block = _find_in_blocks(blocks, id)

    # Timestamp
    if "timestamp" in changes:
        new_ts = (changes["timestamp"] or "").strip()
        lines = list(lines)
        if block.timestamp_idx is not None:
            if new_ts:
                lines[block.timestamp_idx] = new_ts + "\n"
            else:
                del lines[block.timestamp_idx]
        elif new_ts:
            lines.insert(block.body_start, new_ts + "\n")
        todos, blocks = _parse_file(lines, file)
        block = _find_in_blocks(blocks, id)

    _write_file(file, lines)
    return _block_to_dict(block, lines)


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
            ----------- --------------- -----------------------------------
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
                                        if missing.

        parent_id: CUSTOM_ID of the parent heading.  New heading is
            inserted at the end of the parent's section.  If None,
            appended at end of file.
        id_generator: Optional callable for CUSTOM_ID generation.

    Returns:
        HeadingDict for the new heading (without 'notes' or 'body' keys).

    Raises:
        FileNotFoundError: file does not exist.
        HeadingNotFoundError: parent_id given but not found.
        ValueError: title is None or "".
        ValueError: data["properties"] contains "CUSTOM_ID" key.
    """
    if not title:
        raise ValueError("title cannot be None or empty")
    data = data or {}
    if "CUSTOM_ID" in (data.get("properties") or {}):
        raise ValueError(
            "data['properties'] may not contain 'CUSTOM_ID'; "
            "it is assigned automatically"
        )

    gen   = id_generator or _slug
    lines = _read_file(file)
    todos, blocks = _parse_file(lines, file)
    heading_re = _build_heading_re(todos)

    parent_block = None
    if parent_id is not None:
        parent_block = _find_in_blocks(blocks, parent_id)
        if parent_block is None:
            raise HeadingNotFoundError(
                f"No heading with CUSTOM_ID '{parent_id}' found in '{file}'"
            )

    level = data.get("level") or ((parent_block.level + 1) if parent_block else 1)
    todo      = data.get("todo")      or ""
    priority  = data.get("priority")  or ""
    tags      = data.get("tags")      or []
    planning  = data.get("planning")  or ""
    props     = data.get("properties") or {}
    timestamp = data.get("timestamp") or ""
    body      = data.get("body")      or ""

    existing_ids = {b.custom_id for b in blocks if b.custom_id}
    new_id = gen(title, existing_ids)

    heading_line = _build_heading_line(level, todo, priority, title, tags)
    new_lines: list[str] = [heading_line]
    if planning:
        new_lines.append(planning.rstrip('\n') + '\n')
    new_lines.append(":PROPERTIES:\n")
    new_lines.append(f":CUSTOM_ID: {new_id}\n")
    for k, v in props.items():
        new_lines.append(f":{k}: {v}\n")
    new_lines.append(":END:\n")
    if timestamp:
        new_lines.append(timestamp.rstrip('\n') + '\n')
    if body:
        if not body.endswith('\n'):
            body += '\n'
        new_lines.extend(body.splitlines(keepends=True))

    new_lines.append("\n")  # add blank line before next heading

    if parent_block is None:
        insert_at = len(lines)
    else:
        insert_at = parent_block.heading_idx + 1
        while insert_at < len(lines):
            m = heading_re.match(lines[insert_at])
            if m and len(m.group(1)) <= parent_block.level:
                break
            insert_at += 1

    lines = list(lines)
    for offset, nl in enumerate(new_lines):
        lines.insert(insert_at + offset, nl)

    _write_file(file, lines)

    todos, blocks = _parse_file(lines, file)
    block = _find_in_blocks(blocks, new_id)
    return _block_to_dict(block, lines)


def list_tags(file: str) -> list[str]:
    """Return sorted list of all tags used in the file.

    Includes tags declared in #+TAGS: and tags found on heading lines.
    Does not modify the file.

    Args:
        file: Path to the org file.

    Returns:
        Sorted list of unique tag strings (no colons).

    Raises:
        FileNotFoundError: file does not exist.
    """
    lines = _read_file(file)
    tag_set: set[str] = set()

    for line in lines:
        if line.startswith('*'):
            break
        m = _TAGS_RE.match(line)
        if m:
            for token in m.group(1).split():
                token = token.strip()
                if token:
                    tag_set.add(token)

    _, blocks = _parse_file(lines, file)
    for b in blocks:
        tag_set.update(b.tags)

    return sorted(tag_set)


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
    return _parse_todos(_read_file(file))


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

            make_planning("", "2026-04-21", active=False)
            → "[2026-04-21 Tue]"

    Raises:
        ValueError: keyword not one of the four valid values.
        ValueError: date or end_date not valid YYYY-MM-DD.
        ValueError: time or end_time not valid H:MM or HH:MM.
        ValueError: end_time provided without time.
    """
    valid_keywords = ("", SCHEDULED, DEADLINE, CLOSED)
    if keyword not in valid_keywords:
        raise ValueError(
            f"keyword must be one of '', 'SCHEDULED:', 'DEADLINE:', 'CLOSED:'; "
            f"got '{keyword}'"
        )
    if end_time and not time:
        raise ValueError("end_time requires time to be set")

    _validate_date(date, "date")
    if end_date:
        _validate_date(end_date, "end_date")
    if time:
        _validate_time(time, "time")
    if end_time:
        _validate_time(end_time, "end_time")

    use_active = keyword in (SCHEDULED, DEADLINE) or (keyword == "" and active)
    open_b     = '<' if use_active else '['
    close_b    = '>' if use_active else ']'

    body = date + ' ' + _day_name(date)
    if time:
        body += ' ' + time
        if end_time and not end_date:
            body += '-' + end_time

    start_ts = open_b + body + close_b

    if end_date:
        end_body = end_date + ' ' + _day_name(end_date)
        if end_time:
            end_body += ' ' + end_time
        end_ts = open_b + end_body + close_b
        ts = start_ts + '--' + end_ts
    else:
        ts = start_ts

    return (keyword + ' ' + ts).strip() if keyword else ts
