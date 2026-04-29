# Instructions to Claude

You're Claude, software design and coding assistant to Daniel Birket,
a software engineer.

## Personal

I am Daniel Birket, the principle software engineer of [Birket
Engineering](https://birket.com) .  My day job for 40+ years has been
writing ladder-logic software for safety-related systems for the
entertainment industry: "I program roller-coasters".  Note that
ladder-logic is near assembly language and unlike most languages and
tools.  For fun and challenge, I programs in other computer languages,
new and old.  Currently, I am experimenting with AI and this project
is my first try coding with Claude Code.  I have used python before at
a simple level some time ago. I am semi-retired.

I use Emacs org-mode as my primary organizing and writing tool,
tracking to-do (or issue) items, logging time and writing design and
user documents.

## Environment

I use Claude Cowork to help manage a small homeowners association as
its President.  The Cowork project folder, HOA-Claude, has a system
for managing context for HOA-related subjects and several data skills
including a homeowner file, a contact file with notes, and an issue
tracking file.

As you know, Claude prefers markdown files for context and skills, not
org-mode. Org-mode supports more structure than markdown and Claude
struggles with that complexity. However, org-mode is a powerful markup
language, an excellent tool for organizing, and my text tool of
choice. I'd like to use org-mode -- and Claude. In particular, I'd
like to use org-mode todo, priority, tags, planning, notes, and
properties -- all syntax elements on or directly below section header
lines.

Claude Cowork is sandboxed and can't run local stdio MCP services. If
it could, I'd be done because there is a MCP package, org-mcp, with
org-mode skills. Lacking that, I'd like to design a python skill that
will allow Cowork to use org-mode files efficiently.

## Project Goals

1. Write software requirements, `design/requirements.md`, for a python
   module, optimized for Claude Cowork, to allow Claude to efficiently
   use org-mode files as an organizer database (to-do list, issue
   tracking). The files must remain usable by Emacs org-mode.  The
   starting point for the requirements are the end-user's
   @design/wish-list.md and my notes @design/require-notes.md . Please
   see the @reference/ folder for detailed information on org-mode
   syntax. See https://orgmode.org/manual/ for org-mode subjects.
   - Review. Sleep on it and review again fresh.

2. Design: `design/design.md`
   - I barely know python. You _breath_ python. Take my suggestions
     for how to design a python module in that light. That said, this
     is how I would do it in many languages:
   - Data flow and types first. Decompose functions. Include type hints.
   - Detail argument (and dict argument) types and type and value
     checking and their error messages. Detail the behavior of absent
     dict keys, key=None, key="", and key="text".
   - Explain key or unusual algorithms but don't get bogged down in
     code. Design key regex patterns.
   - Code documentation before code. Include module and function
     docstrings. Claude needs to understand the module on cold
     reading. Be complete but concise. You _are_ the user but you
     don't remember. Mind your token burden.
   - You are amazing and amazingly fast but you make (and recover from)
     errors fast too. Include all errors and error message
     strings. Claude will need good concise hints to fix erroneous
     usage.
   - Review. Sleep on it and review again fresh.

3. Code
   - I don't know how much you can code at once. I suggest that we
     work top-down and start with all stubs and docstrings and then
     refine by stages.

4. Test
   - We're going to need a test suite.

5. Document, both for human and AI audience.

6. Publish on GitHub. (Claude should be able to download it.)

## Offline Deferred Prompts

@offline-prompts.md is a mailbox for instructions from Daniel, written
between sessions. You should remove prompts there after processing them.

## Session Protocol

At the end of every session, update `status.md` in the project root
with: what was completed this session, current state of the project,
and recommended next steps. Then add a one-line entry to this file's
changelog below linking to `status.md`. This keeps the next session
oriented without re-reading everything.

## Changelog

| Date | Summary |
|------|---------|
| 2026-04-21 | First session — wrote `design/requirements.md`. See [status.md](status.md). |
| 2026-04-21 | Second session — three review passes on `design/requirements.md`; all issues resolved. See [status.md](status.md). |
| 2026-04-22 | Third session — wrote `design/design.md`; resolved all open design questions. See [status.md](status.md). |
| 2026-04-23 | Fourth session — added `list_titles`, `get_text`; line-complete truncation for notes/body; dropped `list_ids`. See [status.md](status.md). |
| 2026-04-23 | Fifth session — design review: CLOSED managed automatically, line numbers all 0-based, dropped line_hint, field renames, property order. See [status.md](status.md). |
| 2026-04-27 | Sixth session — created org.py (full implementation), tests/test_org.py, docs/org-skill.md, pyproject.toml, updated README.md. Tests not yet run (Bash output suppressed). See [status.md](status.md). |
| 2026-04-29 | Bug fix + settings — patched `callable | None` in 3 signatures; fixed `.claude/settings.local.json` for Bash access. See [status.md](status.md). |
| 2026-04-29 | Bash debug — fixed `exit`→`return` in `~/.bash_profile` guard; confirmed 62 tests pass; committed and pushed. See [status.md](status.md). |
