# End User Wish List

A conversation with the end-user: HOA-Claude in Cowork.

Daniel:

What is your favorite structured data format: yaml, json, or something else?

Claude:

Good question, and the right way to go about it — ask the end user.

Data format: YAML, by a comfortable margin. JSON is unambiguous but
tedious to write and read in context. YAML maps naturally to how I
think about hierarchical records, and the keys-and-values pattern is
easy to process mentally. My one complaint: multi-line strings are
awkward. For config and people records I like it. For return values
from inline Python calls, plain Python dicts are best — no
serialization overhead at all.

(Daniel: interesting, neither yaml or json but simple Python dicts.)

What I'd design for myself:

The core problem with org-mode isn't reading it — I can read raw
org-mode fine. The problem is surgical modification. Changing a TODO
state, adding a tag, updating a SCHEDULED date, appending a log note —
doing that by hand on raw text is fragile and burns context. What I
want is a thin function layer that handles the text mechanics so I can
think at the semantic level.

Here's what I'd actually want:

``` python

list_headings(file, todo=None, tag=None, priority=None)
  → [{"id": "ISSUE-42", "title": "...", "todo": "OPEN", "priority": "A", "tags": [...]}]

get_heading(file, id)
  → {"id", "title", "todo", "priority", "tags", "scheduled", "deadline",
     "properties": {...}, "body": first_300_chars}

update_heading(file, id, changes_dict)
  # changes: todo, priority, tags_add, tags_remove, scheduled, note_to_append

add_heading(file, level, data_dict)

close_heading(file, id)
  # marks DONE, adds CLOSED timestamp
```

That's it. Five functions. Nothing I can't ask for by name.

The identity problem is the critical design decision. How do I refer
to a heading stably? Line numbers break the moment anything above
changes. Titles change. The answer is `CUSTOM_ID` properties — like
`ISSUE-42` or `PERSON-roberto`. This is exactly what issue_db.py uses with
`## ISSUE-42` headers, and it works well. The module should require
headings to have a CUSTOM_ID before you can update them, and
`add_heading` should assign one.

What to tell Claude-Code that it might miss:

Claude-Code will probably reach for a full org-mode parser library
(orgparse or similar). Push back on that. The goal is just the
header-line elements you listed: TODO state, priority `[#A]`, tags
`:tag1:tag2:`, SCHEDULED/DEADLINE timestamps, and PROPERTIES drawer. A
focused regex-based approach for those specific patterns is 50 lines
and zero dependencies, versus a full parser that may not handle your
Emacs-specific extensions cleanly anyway.

Also: the module should make surgical edits — rewrite only the lines
that change, leave everything else byte-for-byte identical. A
round-trip through a full parser that re-serializes the file will
eventually mangle something Emacs cares about.

One question back at you: do your existing HOA org files already have
CUSTOM_ID properties on headings, or would this be new discipline to
impose?

Daniel:

I think that the library needs to add them automatically, probably
taken from the heading text. Pandoc does that, for example.

Claude:

Write-once slug: On first access, generate the slug from the title and
write it to the PROPERTIES drawer. From then on, read the stored
value. Title can change freely; the ID is stable. This is what I'd
recommend.

``` org
* Fix the fence covenant language
  :PROPERTIES:
  :CUSTOM_ID: fix-the-fence-covenant-language
  :END:
```

The generation logic is simple — Pandoc's algorithm works: lowercase,
spaces to hyphens, strip non-alphanumeric, collapse runs, truncate at
~40 chars. On collision within the same file, append `-2`, `-3`, etc.

One thing to tell Claude-Code explicitly: the function that retrieves
or updates a heading should lazily assign IDs — write the CUSTOM_ID
the first time that heading is touched, not as a bulk migration
step. That way existing files aren't modified until you actually use
them.

One design question for your spec: should the slug include the parent
heading for context, or be flat? `payment-policy` vs
`assessments-payment-policy`. Flat is simpler; scoped helps with
collisions in large files. For an issue tracker with mostly flat
structure it probably doesn't matter. For a deeply nested org file it
might.

Daniel:

Lazy IDs: so list_headings would not assign and return newly created
IDs on a new file? How then to get a heading if not by ID? I think
list_headings needs to create ID properties for all headings that are
missing them.

What about line numbers? They change, but not between get and read and
edit. If list_headings and get_heading returned line numbers for the
heading (and the next heading?) you can focus there, right?

Claude:

You're right on both counts, and they work well together.

On eager ID assignment in `list_headings`: Yes, it should assign IDs to
all headings missing them, not lazily. `list_headings` is the entry
point — the operation that says "I'm about to work with this file."
Normalizing it (adding missing CUSTOM_IDs) is the right time. After
that call, every heading has a stable name and you can reference it
confidently.

On line numbers as hints: Your insight is sharp. The right model is:

- CUSTOM_ID = stable key (survives edits, file closes, sessions)
- line number = positional hint for efficiency (valid until the next write)

`list_headings` returns both. `get_heading` and `update_heading` accept an
optional line hint — check that line first, verify the CUSTOM_ID
matches, fall back to full scan if it's moved. For a 500-line file the
scan is trivial, but the hint makes it feel instant and keeps the
interface honest about what's stable.

``` python
{"id": "ISSUE-42", "title": "Fix fence covenant", "todo": "OPEN",
 "priority": "B", "tags": ["arb", "legal"],
 "line": 87, "end_line": 112}
```

`end_line` (the next heading's line) is the useful one — it gives you
the slice for `get_heading` without scanning.

One thing to raise in your spec: for the issues file specifically, you
probably don't want slug IDs — you want to keep the `ISSUE-42` format as
the CUSTOM_ID. Slug generation is for generic org files with no
existing ID scheme. The module should accept an ID generator as a
parameter (defaulting to slug), so the issue tracker can pass in a
counter-based generator `(ISSUE-{n})` instead. That way the conversion
from your YAML blocks preserves the existing issue numbers.

Daniel:

What about editing the body text between the headings? Something
outside these calls? Tell me about note_to_append? Also, isn't
close_heading just a more specific update_heading?

Claude:

Body text: The line numbers are the answer. The module handles
structured header elements — the heading line, planning line,
PROPERTIES drawer. For the body (everything below the drawer to
end_line), you already have the slice. In Cowork, just use Read/Edit
directly on those lines. No need to route body text through the module
at all. The module's job is the parts that require careful regex
surgery; prose is just text.

The one exception is appending a note, which leads to your next question.

`note_to_append`: In org-mode, appending a log note isn't just "add
text at end_line - 1." You want it in a specific place — after the
PROPERTIES drawer, before existing body, or in a LOGBOOK drawer — with
a consistent timestamp format. The value of note_to_append as a
parameter is that it knows where to insert and formats the timestamp
correctly:

``` org
- Note taken on [2026-04-20 Mon] \\
  Carmelo confirmed postal mail sent to Brian Miles.
```

Without that, I'd have to remember the placement convention every time
and get it wrong occasionally. With it, one parameter does the right
thing. It's a narrow but real convenience.

`close_heading`: You're right, it's redundant — if `update_heading`
automatically adds the `CLOSED:` planning timestamp whenever `todo` is set
to a done-state. That's the cleaner design: bake the behavior into
`update_heading`, document it clearly, drop `close_heading`. One less
function to remember, no loss of capability.

So the revised surface:

``` python
list_headings(file, todo=None, tag=None, priority=None)
get_heading(file, id, line_hint=None)   # returns body too, or just metadata?
update_heading(file, id, changes, line_hint=None)
  # changes: todo, priority, tags_add, tags_remove,
  #          scheduled, deadline, note_to_append
  # auto-adds CLOSED timestamp when todo → done state
add_heading(file, data, parent_id=None)
```

Five becomes four. Body editing lives outside via line numbers.
