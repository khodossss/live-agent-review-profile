from live_agent_review_profile.hunks import WHOLE, parse_diff, parse_request

DIFF = """\
diff --git a/src/a.py b/src/a.py
index 1..2 100644
--- a/src/a.py
+++ b/src/a.py
@@ -3,2 +3,4 @@ def f():
@@ -10 +12 @@ def g():
@@ -20,3 +22,0 @@ def h():
diff --git a/new.py b/new.py
new file mode 100644
--- /dev/null
+++ b/new.py
@@ -0,0 +1,5 @@
diff --git a/gone.py b/gone.py
deleted file mode 100644
--- a/gone.py
+++ /dev/null
@@ -1,3 +0,0 @@
"""


def test_ranges_on_the_new_side() -> None:
    files = parse_diff(DIFF)
    assert files["src/a.py"].ranges == [(3, 6), (12, 12), (22, 22)]
    assert not files["src/a.py"].new


def test_new_file_is_whole_and_deleted_file_is_gone() -> None:
    files = parse_diff(DIFF)
    assert files["new.py"].new and files["new.py"].ranges == [(1, WHOLE)]
    assert "gone.py" not in files


def test_request_diff_section_per_copy() -> None:
    request = (
        "rules\n\n## Task goal (user requests, oldest first)\n[1] do it\n\n"
        "## Diff of the changed files (per working copy)\n"
        "### Working copy C:/w/one\n"
        + DIFF
        + "### Generated files (content left out)\n"
        "- uv.lock: +3 -1 lines\n\n"
        "### Working copy C:/w/two\n"
        "diff --git a/b.ts b/b.ts\n--- a/b.ts\n+++ b/b.ts\n@@ -1 +1 @@\n\n"
        "## Changed files you can read with Read\n"
        "diff --git a/not.py b/not.py\n@@ -1 +1 @@\n"
    )
    copies = parse_request(request)
    assert set(copies) == {"C:/w/one", "C:/w/two"}
    assert set(copies["C:/w/one"]) == {"src/a.py", "new.py"}
    assert copies["C:/w/two"]["b.ts"].ranges == [(1, 1)]


def test_request_without_diff_section() -> None:
    assert parse_request("## Task goal\nnothing") == {}
