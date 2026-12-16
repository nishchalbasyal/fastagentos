from agentos.pillars.feedback_agent.diff_checks import analyse_diff

SECRET = "sk-ant-api03-supersecretvalue"


def diff(*lines: str, path: str = "app.py") -> bytes:
    header = [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}", "@@ -1 +1 @@"]
    return ("\n".join(header + list(lines)) + "\n").encode()


def test_each_secret_rule_matches_its_example() -> None:
    for line in (
        f"+key = '{SECRET}'",
        "+-----BEGIN OPENSSH PRIVATE KEY-----",
        "+id = 'AKIAABCDEFGHIJKLMNOP'",
        "+t = 'ghp_" + "b" * 36 + "'",
        "+s = 'xoxp-1-2'",
    ):
        result = analyse_diff(["app.py"], diff(line))
        assert result.forbidden_content, line
        assert [f.file for f in result.findings] == ["app.py"]


def test_only_added_lines_are_scanned() -> None:
    result = analyse_diff(["app.py"], diff(f"-key = '{SECRET}'", "+key = env('KEY')"))
    assert not result.forbidden_content
    assert result.findings == ()


def test_env_file_is_forbidden() -> None:
    for path in (".env", "config/.env.local"):
        result = analyse_diff([path], diff("+A=1", path=path))
        assert result.forbidden_content
        assert result.findings[0].file == path


def test_secret_text_never_appears_in_findings() -> None:
    result = analyse_diff(["app.py"], diff(f"+key = '{SECRET}'"))
    assert result.forbidden_content
    for finding in result.findings:
        dumped = finding.model_dump_json()
        assert "sk-ant-" not in dumped
        assert "supersecretvalue" not in dumped
    assert "credential" in result.findings[0].detail


def test_large_diff_and_binary_are_informational() -> None:
    binary = diff("Binary files a/logo.png and b/logo.png differ", path="logo.png")
    many_paths = [f"f{i}.py" for i in range(501)]
    big = diff(*["+x = 1"] * 200_000)
    for paths, body in ((["logo.png"], binary), (many_paths, diff("+x")), (["app.py"], big)):
        result = analyse_diff(paths, body)
        assert not result.forbidden_content
        assert result.findings
        assert all(f.kind == "diff" and f.status == "info" for f in result.findings)


def test_secret_in_a_file_with_a_quoted_path_is_found() -> None:
    diff = (
        b'diff --git "a/t\\303\\251.txt" "b/t\\303\\251.txt"\n'
        b"new file mode 100644\n"
        b"--- /dev/null\n"
        b'+++ "b/t\\303\\251.txt"\n'
        b"@@ -0,0 +1 @@\n"
        b"+k=sk-ant-api03-supersecretvalue\n"
    )
    analysis = analyse_diff(["té.txt"], diff)

    assert analysis.forbidden_content
    [finding] = analysis.findings
    assert finding.file == "té.txt"
    assert "supersecretvalue" not in finding.model_dump_json()


def test_added_line_starting_with_plus_plus_is_scanned() -> None:
    diff = (
        b"diff --git a/app.py b/app.py\n"
        b"--- a/app.py\n"
        b"+++ b/app.py\n"
        b"@@ -1 +1,2 @@\n"
        b" x = 1\n"
        b"+++ sk-ant-api03-supersecretvalue\n"
    )
    analysis = analyse_diff(["app.py"], diff)

    assert analysis.forbidden_content
    assert [(f.file, f.line) for f in analysis.findings] == [("app.py", 2)]


def test_secret_before_any_file_header_still_fails_closed() -> None:
    analysis = analyse_diff([], b"+KEY = 'sk-ant-api03-supersecretvalue'\n")

    assert analysis.forbidden_content


def test_deleting_an_env_file_is_not_forbidden() -> None:
    diff = (
        b"diff --git a/.env b/.env\n"
        b"deleted file mode 100644\n"
        b"--- a/.env\n"
        b"+++ /dev/null\n"
        b"@@ -1 +0,0 @@\n"
        b"-TOKEN=x\n"
    )
    analysis = analyse_diff([".env"], diff)

    assert not analysis.forbidden_content
    assert analysis.findings == ()


def test_adding_an_env_file_is_forbidden() -> None:
    diff = (
        b"diff --git a/.env b/.env\n"
        b"new file mode 100644\n"
        b"--- /dev/null\n"
        b"+++ b/.env\n"
        b"@@ -0,0 +1 @@\n"
        b"+DEBUG=1\n"
    )
    analysis = analyse_diff([".env"], diff)

    assert analysis.forbidden_content
    assert [(f.file, f.detail) for f in analysis.findings] == [(".env", "environment file")]
