"""Pure output helpers shared by the isolated GPU-machine smoke script and unit tests."""
import json


def format_migration_tmux_diagnostic(query, *, fixture_socket_absent):
    """Return one JSON line with bounded output from the isolated tmux probe."""
    stdout = query.stdout or ""
    stderr = query.stderr or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    return json.dumps({
        "fixture_socket_absent": bool(fixture_socket_absent),
        "returncode": query.returncode,
        "stdout_repr": stdout[:200],
        "stderr_repr": stderr[:240],
    }, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
