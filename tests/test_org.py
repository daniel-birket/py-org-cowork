"""Tests for org.py."""

import os
import tempfile
import pytest
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import org


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SIMPLE_ORG = """\
#+TODO: TODO WAIT | DONE DEAD

* TODO [#A] First heading :tag1:tag2:
  :PROPERTIES:
  :CUSTOM_ID: first-heading
  :END:
  Body text here.

* WAIT Second heading :tag2:
  :PROPERTIES:
  :CUSTOM_ID: second-heading
  :END:
  SCHEDULED: <2026-05-01 Fri>
  More body.

* DONE Third heading
  :PROPERTIES:
  :CUSTOM_ID: third-heading
  :END:
  CLOSED: [2026-04-20 Mon 10:00]
"""

NO_IDS_ORG = """\
* First heading

* Second heading

* Third heading
"""


def make_temp_org(content: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".org")
    with os.fdopen(fd, "w") as fh:
        fh.write(content)
    return path


@pytest.fixture
def simple_file(tmp_path):
    p = tmp_path / "simple.org"
    p.write_text(SIMPLE_ORG, encoding="utf-8")
    return str(p)


@pytest.fixture
def no_ids_file(tmp_path):
    p = tmp_path / "no_ids.org"
    p.write_text(NO_IDS_ORG, encoding="utf-8")
    return str(p)


# ---------------------------------------------------------------------------
# make_planning
# ---------------------------------------------------------------------------

class TestMakePlanning:
    def test_scheduled(self):
        result = org.make_planning("SCHEDULED:", "2026-05-01")
        assert result == "SCHEDULED: <2026-05-01 Fri>"

    def test_deadline(self):
        result = org.make_planning("DEADLINE:", "2026-06-01")
        assert result == "DEADLINE: <2026-06-01 Mon>"

    def test_closed_with_time(self):
        result = org.make_planning("CLOSED:", "2026-04-21", "14:30")
        assert result == "CLOSED: [2026-04-21 Tue 14:30]"

    def test_bare_active(self):
        result = org.make_planning("", "2026-04-21")
        assert result == "<2026-04-21 Tue>"

    def test_bare_inactive(self):
        result = org.make_planning("", "2026-04-21", active=False)
        assert result == "[2026-04-21 Tue]"

    def test_time_range_same_day(self):
        result = org.make_planning("", "2026-04-21", "09:00", end_time="17:00")
        assert result == "<2026-04-21 Tue 09:00-17:00>"

    def test_date_range(self):
        result = org.make_planning("DEADLINE:", "2026-06-01", end_date="2026-06-03")
        assert result == "DEADLINE: <2026-06-01 Mon>--<2026-06-03 Wed>"

    def test_join_two(self):
        result = " ".join([
            org.make_planning("SCHEDULED:", "2026-05-01"),
            org.make_planning("DEADLINE:", "2026-06-01"),
        ])
        assert result == "SCHEDULED: <2026-05-01 Fri> DEADLINE: <2026-06-01 Mon>"

    def test_bad_keyword(self):
        with pytest.raises(ValueError, match="keyword must be"):
            org.make_planning("BOGUS:", "2026-05-01")

    def test_bad_date(self):
        with pytest.raises(ValueError, match="date must be"):
            org.make_planning("SCHEDULED:", "not-a-date")

    def test_bad_time(self):
        with pytest.raises(ValueError, match="time must be"):
            org.make_planning("", "2026-04-21", time="25:99")

    def test_end_time_without_time(self):
        with pytest.raises(ValueError, match="end_time requires time"):
            org.make_planning("", "2026-04-21", end_time="17:00")


# ---------------------------------------------------------------------------
# list_headings
# ---------------------------------------------------------------------------

class TestListHeadings:
    def test_returns_all(self, simple_file):
        result = org.list_headings(simple_file)
        assert len(result) == 3

    def test_todo_filter(self, simple_file):
        result = org.list_headings(simple_file, todo_filter=["TODO"])
        assert len(result) == 1
        assert result[0]["id"] == "first-heading"

    def test_tag_filter(self, simple_file):
        result = org.list_headings(simple_file, tag_filter=["tag2"])
        assert len(result) == 2

    def test_priority_filter(self, simple_file):
        result = org.list_headings(simple_file, priority_filter="A")
        assert len(result) == 1
        assert result[0]["priority"] == "A"

    def test_priority_filter_space_matches_no_priority(self, simple_file):
        result = org.list_headings(simple_file, priority_filter=" ")
        ids = [r["id"] for r in result]
        assert "second-heading" in ids
        assert "third-heading" in ids
        assert "first-heading" not in ids

    def test_assigns_ids(self, no_ids_file):
        result = org.list_headings(no_ids_file)
        assert all(r["id"] for r in result)

    def test_file_written_when_ids_assigned(self, no_ids_file):
        before = os.path.getmtime(no_ids_file)
        org.list_headings(no_ids_file)
        after = os.path.getmtime(no_ids_file)
        assert after >= before

    def test_head_line0_present(self, simple_file):
        result = org.list_headings(simple_file)
        for r in result:
            assert "head_line0" in r
            assert isinstance(r["head_line0"], int)

    def test_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            org.list_headings("/no/such/file.org")


# ---------------------------------------------------------------------------
# list_titles
# ---------------------------------------------------------------------------

class TestListTitles:
    def test_keys(self, simple_file):
        result = org.list_titles(simple_file)
        assert all(set(r.keys()) == {"id", "title"} for r in result)

    def test_count(self, simple_file):
        assert len(org.list_titles(simple_file)) == 3


# ---------------------------------------------------------------------------
# get_heading
# ---------------------------------------------------------------------------

class TestGetHeading:
    def test_found(self, simple_file):
        rec = org.get_heading(simple_file, "first-heading")
        assert rec is not None
        assert rec["title"] == "First heading"
        assert rec["todo"] == "TODO"
        assert rec["priority"] == "A"
        assert set(rec["tags"]) == {"tag1", "tag2"}

    def test_not_found_returns_none(self, simple_file):
        rec = org.get_heading(simple_file, "no-such-id")
        assert rec is None

    def test_notes_and_body_present(self, simple_file):
        rec = org.get_heading(simple_file, "first-heading")
        assert "notes" in rec
        assert "body" in rec

    def test_body_limit_zero(self, simple_file):
        rec = org.get_heading(simple_file, "first-heading", body_limit=0)
        assert rec["body"] == ""

    def test_body_limit_none_returns_full(self, simple_file):
        rec = org.get_heading(simple_file, "first-heading", body_limit=None)
        assert "Body text" in rec["body"]


# ---------------------------------------------------------------------------
# get_text
# ---------------------------------------------------------------------------

class TestGetText:
    def test_keys(self, simple_file):
        result = org.get_text(simple_file, "first-heading")
        assert result is not None
        assert set(result.keys()) == {"notes", "body"}

    def test_not_found(self, simple_file):
        assert org.get_text(simple_file, "no-such-id") is None


# ---------------------------------------------------------------------------
# update_heading
# ---------------------------------------------------------------------------

class TestUpdateHeading:
    def test_change_todo(self, simple_file):
        org.update_heading(simple_file, "first-heading", {"todo": "WAIT"})
        rec = org.get_heading(simple_file, "first-heading")
        assert rec["todo"] == "WAIT"

    def test_auto_closed_on_done(self, simple_file):
        org.update_heading(simple_file, "first-heading",
                           {"todo": "DONE"}, author="Claude")
        rec = org.get_heading(simple_file, "first-heading")
        assert "CLOSED:" in rec["planning"]

    def test_auto_closed_removed_on_reopen(self, simple_file):
        org.update_heading(simple_file, "third-heading", {"todo": "TODO"})
        rec = org.get_heading(simple_file, "third-heading")
        assert "CLOSED:" not in rec["planning"]

    def test_tags_add_remove(self, simple_file):
        org.update_heading(simple_file, "first-heading",
                           {"tags_add": ["new"], "tags_remove": ["tag1"]})
        rec = org.get_heading(simple_file, "first-heading")
        assert "new" in rec["tags"]
        assert "tag1" not in rec["tags"]

    def test_add_note(self, simple_file):
        org.update_heading(simple_file, "first-heading",
                           {"note": "Test note."}, author="Tester")
        rec = org.get_heading(simple_file, "first-heading", notes_limit=None)
        assert "Test note." in rec["notes"]
        assert "Tester" in rec["notes"]

    def test_change_priority(self, simple_file):
        org.update_heading(simple_file, "first-heading", {"priority": "C"})
        rec = org.get_heading(simple_file, "first-heading")
        assert rec["priority"] == "C"

    def test_remove_priority(self, simple_file):
        org.update_heading(simple_file, "first-heading", {"priority": ""})
        rec = org.get_heading(simple_file, "first-heading")
        assert rec["priority"] == ""

    def test_not_found_raises(self, simple_file):
        with pytest.raises(org.HeadingNotFoundError):
            org.update_heading(simple_file, "no-such-id", {"todo": "DONE"})

    def test_note_without_author_raises(self, simple_file):
        with pytest.raises(ValueError, match="author is required"):
            org.update_heading(simple_file, "first-heading",
                               {"note": "Some note."})

    def test_planning_with_closed_raises(self, simple_file):
        with pytest.raises(ValueError, match="CLOSED:"):
            org.update_heading(simple_file, "first-heading",
                               {"planning": "CLOSED: [2026-04-21 Tue]"})

    def test_empty_title_raises(self, simple_file):
        with pytest.raises(ValueError, match="title cannot be empty"):
            org.update_heading(simple_file, "first-heading", {"title": ""})

    def test_properties_set(self, simple_file):
        org.update_heading(simple_file, "first-heading",
                           {"properties_set": {"OWNER": "Alice"}})
        rec = org.get_heading(simple_file, "first-heading")
        assert rec["properties"].get("OWNER") == "Alice"

    def test_properties_remove(self, simple_file):
        org.update_heading(simple_file, "first-heading",
                           {"properties_set": {"TMP": "x"}})
        org.update_heading(simple_file, "first-heading",
                           {"properties_remove": ["TMP"]})
        rec = org.get_heading(simple_file, "first-heading")
        assert "TMP" not in rec["properties"]

    def test_custom_id_protected(self, simple_file):
        with pytest.raises(ValueError, match="CUSTOM_ID"):
            org.update_heading(simple_file, "first-heading",
                               {"properties_set": {"CUSTOM_ID": "hack"}})


# ---------------------------------------------------------------------------
# add_heading
# ---------------------------------------------------------------------------

class TestAddHeading:
    def test_appended_at_end(self, simple_file):
        before = len(org.list_headings(simple_file))
        rec = org.add_heading(simple_file, "New heading")
        after_list = org.list_headings(simple_file)
        assert len(after_list) == before + 1
        assert after_list[-1]["id"] == rec["id"]

    def test_id_generated(self, simple_file):
        rec = org.add_heading(simple_file, "My test heading")
        assert rec["id"] == "my-test-heading"

    def test_with_data(self, simple_file):
        rec = org.add_heading(simple_file, "Scheduled heading",
                              data={"todo": "TODO", "priority": "A"})
        assert rec["todo"] == "TODO"
        assert rec["priority"] == "A"

    def test_parent_id(self, simple_file):
        rec = org.add_heading(simple_file, "Child heading",
                              parent_id="first-heading")
        assert rec["level"] == 2

    def test_empty_title_raises(self, simple_file):
        with pytest.raises(ValueError):
            org.add_heading(simple_file, "")

    def test_parent_not_found_raises(self, simple_file):
        with pytest.raises(org.HeadingNotFoundError):
            org.add_heading(simple_file, "Orphan", parent_id="no-such-id")


# ---------------------------------------------------------------------------
# list_tags / list_todos
# ---------------------------------------------------------------------------

class TestListTags:
    def test_returns_sorted(self, simple_file):
        tags = org.list_tags(simple_file)
        assert tags == sorted(tags)
        assert "tag1" in tags
        assert "tag2" in tags

class TestListTodos:
    def test_custom_todos(self, simple_file):
        result = org.list_todos(simple_file)
        assert "WAIT" in result["active"]
        assert "DEAD" in result["done"]

    def test_default_todos(self, no_ids_file):
        result = org.list_todos(no_ids_file)
        assert result == {"active": ["TODO"], "done": ["DONE"]}


# ---------------------------------------------------------------------------
# _apply_text_limit
# ---------------------------------------------------------------------------

class TestApplyTextLimit:
    def test_limit_none(self):
        lines = ["abc\n", "def\n"]
        assert org._apply_text_limit(lines, None) == "abc\ndef\n"

    def test_limit_zero(self):
        assert org._apply_text_limit(["abc\n"], 0) == ""

    def test_limit_line_complete(self):
        lines = ["abcde\n", "fghij\n", "klmno\n"]
        result = org._apply_text_limit(lines, 6)
        assert result == "abcde\n"  # first line crosses limit

    def test_empty(self):
        assert org._apply_text_limit([], 100) == ""


# ---------------------------------------------------------------------------
# _slug
# ---------------------------------------------------------------------------

class TestSlug:
    def test_basic(self):
        assert org._slug("Hello World", set()) == "hello-world"

    def test_special_chars(self):
        assert org._slug("Fix the fence!", set()) == "fix-the-fence"

    def test_collision(self):
        existing = {"hello-world"}
        assert org._slug("Hello World", existing) == "hello-world-2"

    def test_empty_title(self):
        assert org._slug("!!!", set()) == "heading"

    def test_truncation(self):
        long_title = "a " * 30
        slug = org._slug(long_title, set())
        assert len(slug) <= org._SLUG_MAX
