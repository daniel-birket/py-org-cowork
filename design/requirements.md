# Requirements: py-org-cowork

**Version:** 0.1\
**Date:** 2026-04-20\
**Author:** Claude & Daniel Birket\
**Status:** Draft

## 1. Purpose

`py-org-cowork` is a Python module that allows Claude (running inside
Claude Cowork) to search, read, and surgically edit Emacs org-mode
files. It is not a general-purpose org-mode parser. Its scope is limited
to the structured elements adjacent to headings: TODO keywords,
priority, tags, the planning line, and PROPERTIES drawers, notes, and
timestamp. Body text between headings is left to the caller.

The guiding constraint: **org files must remain byte-for-byte identical
except for the specific lines changed.** No round-trip re-serialization.
No reformatting. Emacs must be able to open the file after any edit and
see no unexpected changes.

## 2. Scope

### In scope

- Reading and listing heading metadata (TODO, priority, tags, title,
  CUSTOM_ID, planning line, properties)
- Adding CUSTOM_ID properties to headings that lack them
- Updating heading metadata via targeted line rewrites
- Appending log notes with correct org-mode timestamp formatting
- Adding new headings with metadata
- Reading file-level keyword declarations (`#+TODO:`, `#+TAGS:`)

### Out of scope

- Editing body text (prose paragraphs, lists, tables, code blocks)
- Creating or deleting files
- Org agenda, clocking, column views, or export
- Full org-mode parsing or AST construction
- Any org feature not on a heading line or in the immediately following
  planning line or PROPERTIES drawer

## Example Heading Block and Section Body

This is an example org file with one heading block and body

``` org
#+title: Issue List
#+todo: TODO WAIT HOLD | DONE DEAD
#+tags: tag1 tag2

* TODO [#A] Heading Title Here                                    :tag1:tag2:
DEADLINE: <2026-04-24 Fri>
:PROPERTIES:
:CUSTOM_ID: heading-title-here
:END:
- Note [2026-04-21 Tue 18:44] by Firstname Lastname \\
  This is the second note created. It goes above the older one.
- Note [2026-04-21 Tue 18:25] by Firstname Lastname \\
  This is the first note created.
  It has two lines.
<2026-04-21 Tue>
This is line one of the body text.
This is line two.
```

## 3. Definitions

**Heading line** --- An unindented line beginning with one or more
asterisks followed by a space, per org-mode syntax:

    STARS TODO PRIORITY TITLE           TAGS

where:

- `STARS` --- one or more `*` characters followed by a space; count is
  heading level
- `TODO` (optional) --- a TODO state word (e.g., `TODO`, `DONE`)
- `PRIORITY` (optional) --- `[#A]`, `[#B]`, or `[#C]` (or any single
  uppercase letter)
- `TITLE` --- the heading text (ITEM)
- `TAGS` (optional) --- colon-delimited tag list, e.g., `:tag1:tag2:`

**Planning line** --- The single line immediately after the heading line
(no blank line between), containing a space-separated list of planning
entries, each entry in one of the following three formats:

| Format                   | Example                          | Meaning                                   |
|--------------------------|----------------------------------|-------------------------------------------|
| `SCHEDULED: <timestamp>` | `SCHEDULED: <2026-05-01 Fri>`    | When work on the item should begin        |
| `DEADLINE: <timestamp>`  | `DEADLINE: <2026-06-01 Mon>`     | When the item is due                      |
| `CLOSED: [timestamp]`    | `CLOSED: [2026-04-20 Mon 14:30]` | When the item was marked done             |

A planning line is absent when none of `["SCHEDULED:", "DEADLINE:",
"CLOSED:"]` appears. Each heading has at most one planning line. The
module stores and returns the planning line as a raw string.

**PROPERTIES drawer** --- Immediately after the heading line and
optional planning line (no blank line between):

``` org
:PROPERTIES:
:KEY: VALUE
:END:
```

**CUSTOM_ID** --- A node property stored in the PROPERTIES drawer that
serves as the stable, unique (within-file) identifier for a heading.
Format: a slug string, e.g., `fix-the-fence-covenant-language`, or a
counter-based string, e.g., `ISSUE-42`.

**Active timestamp** --- `<YYYY-MM-DD DayName>` or with time
`<YYYY-MM-DD DayName HH:MM>`. Used for bare timestamps, SCHEDULED, and
DEADLINE.

**Inactive timestamp** --- `[YYYY-MM-DD DayName]` or with time. Used for
CLOSED and log notes.

**Timestamp Line** --- The line after the heading, planning line (if
present), and PROPERTIES drawer (if present), Notes block (if present),
and immediately before the body. This line is reserved for an active
timestamp indicating the date (and maybe time) of the item. Org-mode
permits a timestamp anywhere in the headline or body. This module will
use the convention of using the first line of the body for the
timestamp.

**Line hint** --- A line number returned by `list_headings` or
`get_heading`. It is a performance hint only. It is valid until the next
write to the file and must not be treated as a stable key.

## 4. Identity and CUSTOM_ID Assignment

### 4.1. CUSTOM_ID is the stable key

Every operation that targets a specific heading does so by CUSTOM_ID.
Line numbers are hints, not keys.

### 4.2. Eager assignment in list_headings

`list_headings` assigns CUSTOM_IDs to all headings in the file that are
missing one, before returning results. After `list_headings` completes,
every heading in the file has a CUSTOM_ID.

### 4.3. Default slug generator

The default CUSTOM_ID generator produces a slug from the heading title
using the following algorithm (Pandoc-compatible):

1. Convert to lowercase.
2. Replace spaces with hyphens.
3. Strip characters that are not alphanumeric or hyphens.
4. Collapse consecutive hyphens to one.
5. Strip leading and trailing hyphens.
6. Truncate to 40 characters at a hyphen boundary when possible.
7. On collision within the same file, append `-2`, `-3`, etc.

### 4.4. Custom ID generator parameter

`list_headings` and `add_heading` accept an optional `id_generator`
callable with the signature:

``` python
id_generator(title: str, existing_ids: set[str]) -> str
```

This allows callers to use counter-based schemes (e.g., `ISSUE-{n}`)
rather than slugs. The default is the slug generator described above.

### 4.5. CUSTOM_ID written to file once

Once a CUSTOM_ID is written to a heading's PROPERTIES drawer, it is
never changed by this module, even if the heading title changes. The ID
is stable for the life of the heading.

### 4.6. Existing CUSTOM_IDs preserved

If a heading already has a CUSTOM_ID (e.g., `ISSUE-42` set by a prior
tool), the module uses it as-is and does not regenerate it.

## 5. Function Specifications

### 5.1. list_headings

``` python
def list_headings(
    file: str,
    todo_filter: list[str] | None = None,
    tag_filter: list[str] | None = None,
    priority_filter: str | None = None,
    id_generator: callable | None = None,
) -> list[dict]
```

**Effect:** Reads the file. Assigns CUSTOM_IDs to any headings missing
them (writing to the file). Returns a list of heading records matching
all supplied filters (filters are ANDed).

**Returns:** A list of dicts, one per matching heading, with keys:

| Key          | Type          | Description                                                              |
|--------------|---------------|--------------------------------------------------------------------------|
| `id`         | str           | CUSTOM_ID                                                                |
| `title`      | str           | Heading text (ITEM), no stars/keyword/priority/tags                      |
| `level`      | int           | Heading level (number of asterisks)                                      |
| `todo`       | str           | TODO keyword, or ""                                                      |
| `priority`   | str           | Priority letter (`A`, `B`, `C`), or ""                                   |
| `tags`       | list[str]     | Tags, may be empty list                                                  |
| `planning`   | str           | Raw planning line string, or "" if absent                                |
| `properties` | dict[str,str] | All PROPERTIES drawer entries except CUSTOM_ID                           |
| `timestamp`  | str           | Raw timestamp line string, or "" if absent                               |
| `line`       | int           | 1-based line number of the heading line (hint only)                      |
| `body_line`  | int           | 0-based Python slice index of the first body line                        |
| `end_line`   | int           | 0-based Python slice index of the next heading, or `len(lines)`          |

**Filters:** 

- `todo_filter` --- if supplied, return only headings with one of
  these exact TODO keywords. Use `[""]` to return only headings with no
  TODO keyword.
- `tag_filter` --- if supplied, return only headings that include one
  of these exact tags.
- `priority_filter` --- a list of letters (or a space) as a string:
  "AB". If supplied, return only headings with one of these priority
  letters (e.g., `"A"`).
  - If None or "", do not filter by priority.
  - If " ", return only headings with no priority.
  - If " AB", return only headings with no priority, or A, or B priorities.

**Error:**

- Raises `FileNotFoundError` if the file does not exist.
- Raises `OrgParseError` if a heading's PROPERTIES drawer is malformed
  in a way that prevents safe editing.
- Raises `DuplicateIdError` if two headings in the file share the same
  CUSTOM_ID

**DuplicateIdError:**

Only `list_headings` detects DuplicateIdError. Claude is expected to use
this function first. The module docstring should advise Claude to use
list_headings first to ensure that all headings have unique ids.

------------------------------------------------------------------------

### 5.2. list_titles

``` python
def list_titles(
    file: str,
    todo_filter: list[str] | None = None,
    tag_filter: list[str] | None = None,
    priority_filter: str | None = None,
    id_generator: callable | None = None,
) -> list[dict]
```

**Effect:** Returns a `[{"id": str, "title": str}]` list for headings
matching the supplied filters. Calls `list_headings` internally; has the
same side effect of assigning missing CUSTOM_IDs and writing the file if
any were added.

Use `list_titles` when browsing to identify a heading before fetching its
full record. Lower token cost than `list_headings`.

**Returns:** A list of dicts, one per matching heading:

| Key     | Type | Description                                         |
|---------|------|-----------------------------------------------------|
| `id`    | str  | CUSTOM_ID                                           |
| `title` | str  | Heading text (ITEM), no stars/keyword/priority/tags |

**Filters, errors:** Same as `list_headings` (§5.1).

------------------------------------------------------------------------

### 5.3. get_heading

``` python
def get_heading(
    file: str,
    id: str,
    line_hint: int | None = None,
    notes_limit: int | None = 300,
    body_limit: int | None = 300,
) -> dict | None
```

**Effect:** Returns the full metadata record for the heading with the
given CUSTOM_ID, or `None` if not found. Does not modify the file.

**Behavior:** If `line_hint` is provided, checks that line first and
verifies the CUSTOM_ID matches. Falls back to a full file scan if the
hint is wrong (heading has moved).

**`notes_limit`** and **`body_limit`** control how much text is returned.
Both use the same line-complete convention:

  Value             Behavior
  ----------------- --------------------------------------------------------
  `300` (default)   Complete lines are returned until the running character
                    count reaches or exceeds 300. Result may exceed the
                    limit by up to one line's length.
  `0`               Returns `""` — no text returned.
  `None`            Full text, no limit.

Lines are never truncated mid-line. Character limits control token
consumption better than line counts because line lengths vary.

**Returns:** Same dict structure as each element of `list_headings`
return value, plus:

| Key     | Type | Description                                                            |
|---------|------|------------------------------------------------------------------------|
| `notes` | str  | Raw note lines joined with `"\n"`. Subject to `notes_limit`.           |
| `body`  | str  | Raw Body text lines joined with `"\n"` from `body_line` to `end_line`. |
|         |      | Subject to `body_limit`. May be empty.                                 |

**Error:**

- Raises `FileNotFoundError` if the file does not exist.

------------------------------------------------------------------------

### 5.4. get_text

``` python
def get_text(
    file: str,
    id: str,
    line_hint: int | None = None,
    notes_limit: int | None = 300,
    body_limit: int | None = 300,
) -> dict | None
```

**Effect:** Returns only the `notes` and `body` fields for one heading.
Does not modify the file.

Use `get_text` after `list_headings` when you already have heading
metadata and only need the text content, or after `list_titles` when
metadata is not needed at all.

**`notes_limit` and `body_limit`:** Same line-complete convention as
`get_heading` (§5.3).

**Returns:**

| Key     | Type | Description                                                            |
|---------|------|------------------------------------------------------------------------|
| `notes` | str  | Raw note lines joined with `"\n"`. Subject to `notes_limit`.           |
| `body`  | str  | Raw Body text lines joined with `"\n"` from `body_line` to `end_line`. |
|         |      | Subject to `body_limit`. May be empty.                                 |

Returns `None` if no heading with `id` exists in the file.

**Error:**

- Raises `FileNotFoundError` if the file does not exist.
- Raises `OrgParseError` if a PROPERTIES drawer is malformed.

------------------------------------------------------------------------

### 5.5. update_heading

``` python
def update_heading(
    file: str,
    id: str,
    changes: dict,
    line_hint: int | None = None,
) -> dict
```

**Effect:** Applies the requested changes to the heading identified by
`id`. Makes only the minimum necessary line edits. Returns the updated
heading record (same structure as `get_heading` return value, without
`body`).

**`changes` keys** (all optional):

| Key                 | Type          | Description                                                           |
|---------------------|---------------|-----------------------------------------------------------------------|
| `todo`              | str \| None   | Set TODO keyword. "text" replaces it. "" removes it.                  |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `priority`          | str \| None   | Set priority letter. "text" replaces it. "" removes it.               |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `title`             | str           | Replace heading title text. "text" replaces it. "" is a ValueError.   |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `tags_add`          | list[str]     | Tags to add (merged with existing). [""] is a ValueError              |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `tags_remove`       | list[str]     | Tags to remove. [""] is a ValueError                                  |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `planning`          | str \| None   | Replace the entire planning line with this raw string. "" removes it. |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
|                     |               | See note on auto-CLOSED below.                                        |
| `properties_set`    | dict[str,str] | Properties to add or update in PROPERTIES drawer.                     |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `properties_remove` | list[str]     | Property keys to remove from PROPERTIES drawer. [""] is a ValueError  |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `note`              | str           | Text of a log note to insert. "" is a ValueError                      |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |
| `timestamp`         | str           | active timestamp. "text" replaces it. "" removes it.                  |
|                     |               | `None` leaves it as-is. Key absent leaves it as-is.                   |

There is no way to remove an existing note, only insert a new one above
the others, if any.

There is no function to add or update body text.

**Tag add and remove behavior:**

Claude may need to iterate over a set of headings and add or remove tags
from all of them, whether or not they already have those tags.

- Adding a tag that already exists is silently ignored.
- Removing a tag that does not exist is silently ignored.

**Automatic CLOSED behavior:**

When `todo` is set to a done-state keyword (one appearing after `|` in
the file's `#+TODO:` declaration, defaulting to `DONE`):

- If the current planning line already contains `CLOSED:`, it is left
  unchanged.
- If it does not already exist, the planning line is set to
  `CLOSED: [current-datetime]`.
- If a prior planning line existed with a different format (SCHEDULED or
  DEADLINE), `CLOSED: [current-datetime]` is appended, separated by a
  space.

When `todo` is changed away from a done-state keyword and the planning
line is `CLOSED: [...]`, the `CLOSED: [current-datetime]` planning entry
is removed from the space-separated list of planning entries. If
`planning` is also provided in `changes`, it takes precedence over the
auto-remove behavior.

If both `todo` (→ done) and `planning` are in `changes`, the module
writes the caller-supplied `planning` string and then ensures `CLOSED:`
is present in it, appending it if missing.

**`note` behavior:** Inserts a log note in org-mode format (with current
\[date-time\] and user name) immediately after the heading's PROPERTIES
drawer, before previous notes, before the timestamp line, and before any
existing body text:

``` org
- Note [YYYY-MM-DD DayName HH:MM] by <username> \\
  <note text>
```

New notes are inserted at the top of the list of notes, after the
PROPERTIES drawer, which must exist (to have an `id`).

Multi-line notes: each continuation line is indented two spaces.

**Line editing rules:**

- The heading line is rewritten only when `todo`, `priority`, `title`,
  `tags_add`, or `tags_remove` changes.
- The planning line is rewritten only when `planning` is in `changes` or
  automatic CLOSED behavior modifies it.
- The PROPERTIES drawer is edited in place, adding/removing/updating
  individual `:KEY: VALUE` lines only.
- Notes are inserted after the PROPERTIES drawer. Older notes are not
  touched.
- The timestamp line is changed only when `timestamp` in `changes`
  modifies it.
- Body lines are not touched.

**Error:**

- Raises `HeadingNotFoundError` if no heading with `id` exists.
- Raises `FileNotFoundError` if the file does not exist.
- Raises ValueError for nonsense values (see above) with a usage hint
  message.
- Raises ValueError if CUSTOM_ID is a key in `properties_set` or
  `properties_remove` dicts.

------------------------------------------------------------------------

### 5.6. add_heading

``` python
def add_heading(
    file: str,
    title: str,
    data: dict,
    parent_id: str | None = None,
    id_generator: callable | None = None,
) -> dict
```

**Effect:** Appends a new heading to the file. If `parent_id` is given,
the new heading is inserted at the end of that parent heading's section
(before the next heading at the same or higher level as the parent). If
`parent_id` is `None`, the new heading is appended at the end of the
file.

`title` is required. None and "" is a ValueError.

`id` is generated automatically from the title or id_generator.

**`data` keys:**

All keys are optional.

| Key          | Type          | Description                                                                 |
|--------------|---------------|-----------------------------------------------------------------------------|
| `level`      | int           | Heading level. Defaults to parent's level + 1, or 1 if no parent.           |
| `todo`       | str           | Initial TODO keyword                                                        |
| `priority`   | str           | Priority letter                                                             |
| `tags`       | list[str]     | Initial tags                                                                |
| `planning`   | str           | Initial planning line raw string, appended after the heading line           |
| `properties` | dict[str,str] | Additional properties (CUSTOM_ID is excluded; it is assigned by the module) |
| `timestamp`  | str           | Active timestamp string, appended after the PROPERTIES drawer.              |
| `body`       | str           | Initial body text appended after the timestamp line or PROPERTIES drawer.   |

Absent key, key=None, and key="" means do not write the data.

**Behavior:** Generates and assigns a CUSTOM_ID via `id_generator`
(default: slug). Writes the heading, optional planning line, PROPERTIES
drawer, and optional body. Returns the new heading's metadata record
(same structure as `get_heading`, without `body` or `notes`).

**Error:**

- Raises `HeadingNotFoundError` if `parent_id` is supplied but not found.
- Raises `FileNotFoundError` if the file does not exist. Does not
  raise `DuplicateIdError` because the id_generator will resolve
  duplicates by adding '-2', '-3'.
- Raises ValueError if CUSTOM_ID is a key in `properties` dict.

------------------------------------------------------------------------

### 5.7. list_tags

``` python
def list_tags(file: str) -> list[str]
```

**Effect:** Returns the sorted list of all tags used in the file, as the
union of:

1.  Tags declared in a `#+TAGS:` file-level keyword line. (e.g.,
    `#+tags: tag1 tag2`)
2.  Tags actually present on heading lines.

Tags used on headings but not declared in `#+TAGS:` are included.

Does not modify the file.

------------------------------------------------------------------------

### 5.8. list_todos

``` python
def list_todos(file: str) -> dict
```

**Effect:** Returns the TODO state configuration for the file.

**Returns:**

``` python
{
    "active": ["TODO", "WAIT", "HOLD"],   # states before |
    "done":   ["DEAD", "DONE"],           # states after |
}
```

The function scans for a "#+TODO:" (or "#+todo:") line located before
the first heading in the file. Example:

``` org
#+TODO: TODO WAIT HOLD | DEAD DONE
```

If no `#+TODO:` line is found, returns the default:
`{"active": ["TODO"], "done": ["DONE"]}`.

Does not modify the file.

------------------------------------------------------------------------

### 5.9. make_planning

``` python
def make_planning(
    keyword: str,
    date: str,
    time: str | None = None,
    end_date: str | None = None,
    end_time: str | None = None,
    active: bool = True,
) -> str
```

**Effect:** Assembles and returns one valid org-mode planning component
string or bare timestamp. Pure function --- no file I/O.

**Parameters:**

| Parameter  | Type        | Description                                                                 |
|------------|-------------|-----------------------------------------------------------------------------|
| `keyword`  | str         | `""`, `"SCHEDULED:"`, `"DEADLINE:"`, or `"CLOSED:"`                         |
| `date`     | str         | `"YYYY-MM-DD"`. Day name is computed automatically.                         |
| `time`     | str \| None | `"HH:MM"` or `H:MM`, optional.                                              |
| `end_date` | str \| None | `"YYYY-MM-DD"` for a multi-day range. Produces `<date>--<end_date>` format. |
| `end_time` | str \| None | `"HH:MM"` for a same-day or end-day time range. See below.                  |
| `active`   | bool = True | Bracket type when `keyword=""`: `True` → `< >`, `False` → `[ ]`.            |
|            |             | Ignored for named keywords (bracket type is forced).                        |

When `keyword`="", `active` defaults to True.

If `end_time` is provided and `end_date` is None, produces
`<date time-end_time>` format.

If `end_date` and `end_time` are both provided, produces:
`<date time>--<end_date end_time>` format.

**Bracket type forced by keyword:**

| keyword        | Brackets                         |
|----------------|----------------------------------|
| `"SCHEDULED:"` | Active `< >`                     |
| `"DEADLINE:"`  | Active `< >`                     |
| `"CLOSED:"`    | Inactive `[ ]`                   |
| `""`           | Controlled by `active` parameter |

**Returns:** A string ready to use as a planning line or component
thereof, or as a timestamp line. Examples:

``` python
make_planning("SCHEDULED:", "2026-05-01")
# → "SCHEDULED: <2026-05-01 Fri>"

make_planning("CLOSED:", "2026-04-21", "14:30")
# → "CLOSED: [2026-04-21 Tue 14:30]"

make_planning("", "2026-04-21", "09:00", end_time="17:00")
# → "<2026-04-21 Tue 09:00-17:00>"

make_planning("DEADLINE:", "2026-06-01", end_date="2026-06-03")
# → "DEADLINE: <2026-06-01 Mon>--<2026-06-03 Wed>"

make_planning("", "2026-04-21", "09:00", end_date="2026-06-03", end_time="17:00")
# → "<2026-04-21 Tue 09:00>--<2026-06-03 Wed 17:00>"

make_planning("", "2026-04-21", active=False)
# → "[2026-04-21 Tue]"
```

**Error:**

- Raises `ValueError` if `keyword` is not one of the four valid
  values, if `date` or `end_date` is not a valid `YYYY-MM-DD` string,
  if `time` or `end_time` is not a valid `HH:MM` or `H:MM` string, or
  if `end_time` is provided without `time`. In each case, the error
  message must include a hint giving the valid options or format.

**Multi-keyword planning line** --- join multiple results with a space:

``` python
" ".join([
    make_planning("SCHEDULED:", "2026-05-01"),
    make_planning("DEADLINE:", "2026-06-01"),
])
# → "SCHEDULED: <2026-05-01 Fri> DEADLINE: <2026-06-01 Mon>"
```

## 6. File Safety Requirements

### 6.1. Atomic writes

All file modifications write to a temporary file in the same directory,
then rename it over the original (atomic replace). The original is never
partially written.

### 6.2. Surgical edits only

The module reads the file as a list of lines and rewrites only the
specific lines that correspond to the change requested. All other lines
are written back byte-for-byte. No reformatting, no whitespace
normalization, no line-ending changes.

### 6.3. Trailing newline preservation

If the original file ends with a newline, the written file does too. If
it does not, neither does the rewritten file.

### 6.4. Encoding

Files are read and written as UTF-8. No other encoding is supported.

## 7. Implementation Constraints

### 7.1. No full parser library

Do not use `orgparse`, `org-python`, or any library that parses the full
org-mode document tree. The module uses targeted regular expressions
applied to the heading line, planning line, and PROPERTIES drawer only.

### 7.2. No external dependencies

The module depends only on the Python standard library (3.10+).

### 7.3. Regex patterns

The following patterns govern parsing. All patterns are applied to
individual lines.

**Heading line:**

``` regex
^(\*+)\s+(?:(TODO)\s+)?(?:\[#([A-Z])\]\s+)?(.*?)(?:\s+(:[A-Za-z0-9_@#%][A-Za-z0-9_@#%:]*:))?\s*$
```

Where `TODO` is replaced at runtime with the pipe-separated list of
known TODO keywords from `list_todos` for that file.

**Planning line** --- The planning line, if it exists, is directly after
the heading line and contains on or more of \["DEADLINE:", "SCHEDULED:",
"CLOSED:"\]. If the line after the headline does not contain any of
these strings, there is no planning line.

The module stores and returns the matched line as a raw string. It does
not parse out the timestamp components.

**PROPERTIES drawer:**

``` regex
^\s*:PROPERTIES:\s*$        (open)
^\s*:([^:]+):\s*(.*?)\s*$   (node property)
^\s*:END:\s*$               (close)
```

**Timestamp generation** for auto-CLOSED and `note`:

``` python
import datetime
now = datetime.datetime.now()
inactive = now.strftime("[%Y-%m-%d %a %H:%M]")
```

### 7.4. Planning line rules

- The planning line, if present, must immediately follow the heading
  line with no blank line between.
- The PROPERTIES drawer, if present, must immediately follow the heading
  line or planning line with no blank line between.
- When the module writes a CLOSED planning line automatically, it uses
  the format `CLOSED: [YYYY-MM-DD DayName HH:MM]`.
- When the planning line would be absent after an edit (e.g., todo
  changed away from done and no other planning was supplied), the
  planning line is removed entirely.

### 7.5. PROPERTIES drawer rules

- When a PROPERTIES drawer does not exist and one must be created (to
  add `CUSTOM_ID` or other properties), it is inserted immediately after
  the planning line (if any) or the heading line, with no blank line.
- When the last property is removed from the PROPERTIES drawer, the
  entire drawer (`:PROPERTIES:` through `:END:`) is also removed.

Comment: As a PROPERTIES drawer is created by list_headings() to hold
`CUSTOM_ID` and it is never changed or removed by this module, manual
removal of `CUSTOM_ID` by the user is required to make a PROPERTIES
drawer removable. Also a missing `CUSTOM_ID` would be repaired by the
next call to list_headings(). -- Daniel Birket

### Notes Block

A notes block looks like this:

``` org
- Note [2026-04-21 Tue 18:44] by Firstname Lastname \\
  This is the second note created. It goes above the older one.
- Note [2026-04-21 Tue 18:25] by Firstname Lastname \\
  This is the first note created.
  It has two lines.
```

It comes after the headline, planning line, and property drawer. It
comes before the timestamp line and the body text. Notice that it is an
org-mode list with either "-" or " " starting every line. The first line
of each entry includes "Note", an inactive timestamp (when the note was
created), " by ", and the user's name (from Claude's memory is ok.) and
a" \\" hard-wrap ending.

### Timestamp Line

``` regex
^\s*<\d{4}-\d{2}-\d{2}[^>]*>\s*$
```

In org-mode, an active timestamp anywhere in the body will set the date
of the entry in the agenda. For simplicity, we will restrict the
timestamp to the first line below the notes block, on a line by itself,
and above the rest of the body and treat it as data separate from the
body. An Emacs user must use this convention to be compatible with this
module.

## 8. Error Types

| Exception              | When raised                                                               |
|------------------------|---------------------------------------------------------------------------|
| `FileNotFoundError`    | File path does not exist                                                  |
| `HeadingNotFoundError` | CUSTOM_ID not found in file                                               |
| `OrgParseError`        | Malformed PROPERTIES drawer or planning line that would be unsafe to edit |
| `DuplicateIdError`     | Two headings in the file share the same CUSTOM_ID (list_headings)         |

## 9. Return Value Conventions

- `planning` is returned as the raw planning line string (e.g.,
  `"SCHEDULED: <2026-05-01 Fri>"`) or "". Timestamps within it are not
  parsed.
- `properties` in returned dicts includes all PROPERTIES drawer entries
  except `CUSTOM_ID`, which is promoted to the top-level `id` field.
- Tags are returned as plain strings without colons (e.g.,
  `["arb", "legal"]`, not `[":arb:", ":legal:"]`).
- Priority is returned as a single uppercase letter (e.g., `"A"`), not
  the full `[#A]` syntax.
- `notes` and `body` are returned as complete lines joined with `"\n"`,
  subject to `notes_limit` and `body_limit` respectively. Lines are
  never truncated mid-line; the result may exceed the limit by up to one
  average line length. This is the same convention for both fields.
- `line` is 1-based (human-readable hint only; pass back as
  `line_hint`). `body_line` and `end_line` are 0-based Python slice
  indices. `body_line` is the first line of the body, after the
  (required) PROPERTIES drawer, optional notes block, and optional
  timestamp line. `end_line` is the index of the next heading, or
  `len(lines)` if none exists. The body slice is simply
  `lines[body_line:end_line]`.

## 10. Usage Example (Claude Cowork context)

``` python
import org

# List all open issues
issues = org.list_headings("hoa/issues.org", todo_filter=["TODO"])

# Get one issue by ID
issue = org.get_heading("hoa/issues.org", "fix-fence-covenant")

# Mark it done with a note
org.update_heading("hoa/issues.org", "fix-fence-covenant", {
    "todo": "DONE",
    "note": "Carmelo confirmed language approved by board 2026-04-20.",
})

# Add a new issue with a deadline
org.add_heading("hoa/issues.org",
    "Repaint pool gate", {
    "todo": "TODO",
    "priority": "B",
    "tags": ["maintenance"],
    "planning": "DEADLINE: <2026-06-01 Mon>",
}, id_generator=lambda title, existing: f"ISSUE-{len(existing)+1}")
```

## 11. Open Questions

1. **Planning line with multiple keywords:** Callers compose
   multi-keyword planning lines by joining multiple `make_planning()`
   results with spaces. The module stores and returns the planning line
   as a raw string. *(Resolved.)*

2. **Multi-file operations:** All functions operate on a single file.
   Cross-file search is out of scope.

3. **`end_line` scope:** `end_line` is the next heading at any level
   (section boundary). Callers use the `level` field to reason about
   parent/child relationships. *(Resolved.)*

4. **`list_headings` filter for no-TODO:** Passing `todo_filter=[""]`
   returns headings with no TODO keyword. Confirm this is preferred
   over a separate `has_todo=False` parameter.

## Discoverability

Claude in Cowork must be able to quickly re-learn how to use this
module.

- Must use module level docstring explaining its purpose. Include usage
  hints like joining make_planning() results with a space.
- Must use function level docstrings with purpose and detailing Args,
  Returns, Raises, and Examples.
- Must explain usage and types of dict arguments and returns
- Must use type hints
- Define constants for fixed strings like "DEADLINE:"
