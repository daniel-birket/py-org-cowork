# py-org-cowork

Surgical read/write access to Emacs org-mode heading metadata for AI
assistants (Claude Cowork and similar).

`org.py` is a single-file Python module with no external dependencies.
It lets an AI search, read, and update org-mode files without a full
parser, touching only the structured elements adjacent to headings:
TODO state, priority, tags, planning timestamps, PROPERTIES drawer, and
log notes.  Body text is left for the caller to read and edit directly
via line numbers.

## Requirements

Python 3.10 or later.  Standard library only.

## Installation

```bash
pip install py-org-cowork
```

Or copy `org.py` directly into your project — it has no dependencies.

## Quick start

```python
import org

# List all open issues
items = org.list_headings("issues.org", todo_filter=["TODO", "WAIT"])
for item in items:
    print(item["id"], item["title"])

# Read a single heading with notes and body preview
record = org.get_heading("issues.org", "fix-the-fence-covenant")
print(record["planning"])
print(record["notes"])

# Update TODO state (auto-adds CLOSED: timestamp when moving to done state)
org.update_heading("issues.org", "fix-the-fence-covenant",
                   {"todo": "DONE"}, author="Claude")

# Add a log note
org.update_heading("issues.org", "fix-the-fence-covenant",
                   {"note": "Confirmed by email from Bob."}, author="Claude")

# Add a new heading
org.add_heading("issues.org", "Repaint the front gate",
                data={"todo": "TODO", "priority": "B",
                      "planning": org.make_planning("SCHEDULED:", "2026-06-01")})
```

## Claude Cowork usage

See `docs/org-skill.md` for a compact reference card sized for loading
as a Cowork context file.

## Design

See `design/requirements.md` and `design/design.md` for the full
specification and internal design.

## License

MIT
