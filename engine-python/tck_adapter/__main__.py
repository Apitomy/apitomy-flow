"""Entry point: ``python -m tck_adapter`` serves protocol requests from stdin to stdout."""

import io
import sys

from tck_adapter.protocol import serve


def main() -> None:
    """Serve requests; ``sys.stdout`` is redirected to stderr so stray prints cannot corrupt the protocol."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    sys.stdout = sys.stderr
    stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    serve(stdin, out)
    out.flush()


if __name__ == "__main__":
    main()
