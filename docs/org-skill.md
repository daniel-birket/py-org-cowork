# org.py — Claude Cowork Skill Reference

`org.py` provides surgical read/write access to Emacs org-mode heading
metadata.  Copy or install it, then `import org`.

**Scope:** heading line, planning line, PROPERTIES drawer, log notes,
timestamp line.  Body text is outside scope — use the Read/Edit tools
with `body_line0` and `end_line0` from any returned record.

---

## Workflow

1. **Always call `list_headings()` or `list_titles()` first.** This
   assigns CUSTOM_IDs to any heading that lacks one (writing the file
   if needed), so all subsequent calls can target headings by stable ID.

2. Use `get_heading()` for full metadata + notes + body preview.
   Use `get_text()` when you only need notes and body.

3. Use `update_heading()` to change state, add notes, etc.

4. Use `add_heading()` to create new headings.

---

## Exceptions

| Exception | When raised |
|---|---|
| `FileNotFoundError` | file path does not exist |
| `org.HeadingNotFoundError` | CUSTOM_ID not found in file |
| `org.OrgParseError` | malformed PROPERTIES drawer |
| `org.DuplicateIdError` | two headings share a CUSTOM_ID |
| `ValueError` | bad argument (message includes hint) |

---

## Return dict shape (HeadingDict)

All listing/get functions return dicts with these keys:

```
id          str          CUSTOM_ID
title       str          heading text
level       int          count of leading asterisks
todo        str          keyword or ""
priority    str          single letter or ""
tags        list[str]    plain strings, no colons
planning    str          raw planning line or ""
properties  dict[str,str] PROPERTIES entries (CUSTOM_ID excluded)
timestamp   str          raw timestamp line or ""
head_line0  int          0-based index of heading line
body_line0  int          0-based index of first body line
end_line0   int          0-based exclusive index of next heading
```

`get_heading` and `get_text` also include:

```
notes       str          log note lines joined, up to notes_limit chars
body        str          body lines joined, up to body_limit chars
```

`list_titles` returns only `{"id": str, "title": str}`.

---

## Functions

### `list_headings(file, todo_filter=None, tag_filter=None, priority_filter=None, id_generator=None) → list[dict]`

Returns all matching headings.  Assigns missing CUSTOM_IDs (writes
file if any were added).

- `todo_filter`: list of keywords to match, e.g. `["TODO", "WAIT"]`.
  Pass `[""]` for headings with no TODO keyword.
- `tag_filter`: list of tags; returns headings with at least one match.
- `priority_filter`: string of priority letters to match.
  `" "` (space) matches headings with *no* explicit priority (org sorts
  these as B/Normal).  `" B"` = all Normal items.  `None`/`""` = no filter.
- `id_generator`: optional `callable(title, existing_ids) → str`.

```python
# All open issues tagged "legal"
items = org.list_headings("issues.org",
                          todo_filter=["TODO", "WAIT"],
                          tag_filter=["legal"])
```

---

### `list_titles(file, ...) → list[dict]`

Same filters as `list_headings`.  Returns `[{"id": str, "title": str}]`.
Same file-writing side effect.  Use when metadata is not needed.

```python
titles = org.list_titles("contacts.org")
```

---

### `get_heading(file, id, notes_limit=300, body_limit=300) → dict | None`

Returns full record for one heading, or `None` if not found.
Does not modify the file.

- `notes_limit` / `body_limit`: max characters (line-complete).
  `0` → `""`.  `None` → full text.

```python
rec = org.get_heading("issues.org", "fix-the-fence-covenant")
if rec:
    print(rec["planning"], rec["notes"])
```

---

### `get_text(file, id, notes_limit=300, body_limit=300) → dict | None`

Returns `{"notes": str, "body": str}` only, or `None` if not found.
Use after `list_headings` when you already have metadata.

```python
text = org.get_text("issues.org", "fix-the-fence-covenant")
```

---

### `update_heading(file, id, changes, author="") → dict`

Applies changes to a heading.  Returns updated HeadingDict (no
`notes`/`body` keys).  `author` is required when `changes["note"]`
is present.

**`changes` keys** (all optional; `None` = leave unchanged):

| Key | Type | Effect |
|---|---|---|
| `todo` | `str` | Set TODO keyword (`""` removes it) |
| `priority` | `str` | Set priority letter (`""` removes) |
| `title` | `str` | Replace heading title |
| `tags_add` | `list[str]` | Tags to add (idempotent) |
| `tags_remove` | `list[str]` | Tags to remove (idempotent) |
| `planning` | `str` | Replace SCHEDULED/DEADLINE; `""` removes them.  **Never include CLOSED:** — managed automatically |
| `properties_set` | `dict[str,str]` | Properties to add/overwrite |
| `properties_remove` | `list[str]` | Property keys to remove |
| `note` | `str` | Log note to prepend (requires `author`) |
| `timestamp` | `str` | Active timestamp line (`""` removes) |

**Auto-CLOSED:** when `todo` transitions *to* a done state, `CLOSED:`
is added to the planning line automatically.  When transitioning *away*
from a done state, `CLOSED:` is removed.

```python
# Close an issue
org.update_heading("issues.org", "fix-the-fence-covenant",
                   {"todo": "DONE"}, author="Claude")

# Add a note and tag
org.update_heading("issues.org", "fix-the-fence-covenant",
                   {"note": "Bob confirmed by email.",
                    "tags_add": ["waiting"]},
                   author="Claude")

# Reschedule
org.update_heading("issues.org", "fix-the-fence-covenant",
                   {"planning": org.make_planning("SCHEDULED:", "2026-06-01")})
```

---

### `add_heading(file, title, data=None, parent_id=None, id_generator=None) → dict`

Inserts a new heading and returns its HeadingDict.  CUSTOM_ID is
assigned automatically.  Without `parent_id`, appends at end of file.

**`data` keys** (all optional):

| Key | Type | Default |
|---|---|---|
| `level` | `int` | parent level + 1, or 1 |
| `todo` | `str` | |
| `priority` | `str` | |
| `tags` | `list[str]` | |
| `planning` | `str` | |
| `properties` | `dict[str,str]` | (not CUSTOM_ID) |
| `timestamp` | `str` | |
| `body` | `str` | trailing `\n` added if missing |

```python
rec = org.add_heading(
    "issues.org",
    "Repaint the front gate",
    data={
        "todo": "TODO",
        "priority": "B",
        "planning": org.make_planning("SCHEDULED:", "2026-06-01"),
    },
)
print(rec["id"])   # → "repaint-the-front-gate"
```

---

### `list_tags(file) → list[str]`

Returns sorted list of all tag strings used in the file (from `#+TAGS:`
and from heading lines).  No colons.  Does not modify the file.

---

### `list_todos(file) → dict`

Returns `{"active": [...], "done": [...]}` from `#+TODO:` or defaults
`{"active": ["TODO"], "done": ["DONE"]}`.

---

### `make_planning(keyword, date, time=None, end_date=None, end_time=None, active=True) → str`

Pure function — no file I/O.  Builds one planning component or bare
timestamp string.

- `keyword`: `""`, `"SCHEDULED:"`, `"DEADLINE:"`, or `"CLOSED:"`.
  `""` = bare timestamp.
- `date`: `"YYYY-MM-DD"`.  Day name computed automatically.
- `active`: for bare timestamps only — `True` → `<...>`, `False` → `[...]`.

Compose planning lines by joining with a space:

```python
" ".join([
    org.make_planning("SCHEDULED:", "2026-05-01"),
    org.make_planning("DEADLINE:",  "2026-06-01"),
])
# → "SCHEDULED: <2026-05-01 Fri> DEADLINE: <2026-06-01 Mon>"

org.make_planning("CLOSED:", "2026-04-21", "14:30")
# → "CLOSED: [2026-04-21 Tue 14:30]"

org.make_planning("", "2026-04-21", "09:00", end_time="17:00")
# → "<2026-04-21 Tue 09:00-17:00>"

org.make_planning("DEADLINE:", "2026-06-01", end_date="2026-06-03")
# → "DEADLINE: <2026-06-01 Mon>--<2026-06-03 Wed>"

org.make_planning("", "2026-04-21", active=False)
# → "[2026-04-21 Tue]"
```

---

## Constants

```python
org.SCHEDULED  # "SCHEDULED:"
org.DEADLINE   # "DEADLINE:"
org.CLOSED     # "CLOSED:"
```
