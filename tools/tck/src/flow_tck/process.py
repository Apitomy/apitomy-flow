"""JSON Lines subprocess boundary for TCK adapters.

``AdapterProcess`` writes one request line and reads exactly one response line. Stdout is protocol-only;
stderr is drained concurrently into a bounded buffer for diagnostics. Every transport fault (start failure,
exit, timeout, oversized or malformed output, unsolicited lines, mismatched request IDs) raises
``AdapterError`` so it can never be reported as a passing or skipped case.
"""

import json
import os
import queue
import signal
import subprocess
import threading
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import IO, Any

DEFAULT_TIMEOUT: float = 30.0
MAX_RESPONSE_BYTES: int = 16 * 1024 * 1024
STDERR_LIMIT: int = 64 * 1024
#: Seconds to wait for an adapter to exit after stdout EOF or stdin close.
CLOSE_GRACE: float = 5.0


class AdapterError(Exception):
    """A transport-level adapter failure; ``kind`` is a stable machine-readable category."""

    def __init__(self, kind: str, message: str, stderr: str = "") -> None:
        """Create the error with its category, message and captured stderr tail."""
        super().__init__(f"{kind}: {message}" + (f"\n--- adapter stderr ---\n{stderr}" if stderr else ""))
        self.kind: str = kind
        self.stderr: str = stderr


class AdapterProcess:
    """A running adapter subprocess speaking the TCK JSON Lines protocol."""

    def __init__(self, command: Sequence[str], cwd: Path, timeout: float = DEFAULT_TIMEOUT,
                 max_response_bytes: int = MAX_RESPONSE_BYTES, close_grace: float = CLOSE_GRACE) -> None:
        """Start ``command`` in ``cwd`` in its own process group; ``timeout`` applies to each request."""
        self.timeout: float = timeout
        self.closeGrace: float = close_grace
        self.maxResponseBytes: int = max_response_bytes
        self._lines: queue.Queue[tuple[str, bytes]] = queue.Queue()
        self._stderr = bytearray()
        self._stderrLock = threading.Lock()
        self._answered: set[str] = set()
        self._broken: bool = False
        try:
            self._process = subprocess.Popen(list(command), cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, start_new_session=True)
        except OSError as error:
            raise AdapterError("start-failed", f"cannot start {list(command)!r}: {error}") from error
        self._stdoutThread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderrThread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdoutThread.start()
        self._stderrThread.start()

    @property
    def pid(self) -> int:
        """Return the adapter process ID."""
        return self._process.pid

    @property
    def returncode(self) -> int | None:
        """Return the exit code, or ``None`` while the adapter is running."""
        return self._process.poll()

    def stderr_text(self) -> str:
        """Return the captured (bounded) stderr tail."""
        with self._stderrLock:
            return self._stderr.decode("utf-8", errors="replace")

    def _read_stdout(self) -> None:
        stream: IO[bytes] = self._process.stdout  # type: ignore[assignment]
        while True:
            line = stream.readline(self.maxResponseBytes + 1)
            if not line:
                self._lines.put(("eof", b""))
                return
            if len(line) > self.maxResponseBytes:
                self._lines.put(("oversized", b""))
                return
            self._lines.put(("line", line))

    def _read_stderr(self) -> None:
        stream: IO[bytes] = self._process.stderr  # type: ignore[assignment]
        for chunk in iter(lambda: os.read(stream.fileno(), 4096), b""):
            with self._stderrLock:
                self._stderr.extend(chunk)
                if len(self._stderr) > STDERR_LIMIT:
                    del self._stderr[:len(self._stderr) - STDERR_LIMIT]

    def _fail(self, kind: str, message: str) -> AdapterError:
        self._broken = True
        self.kill()
        self._stderrThread.join(1.0)
        return AdapterError(kind, message, self.stderr_text())

    def request(self, message: dict[str, Any]) -> dict[str, Any]:
        """Send one request and return its single parsed JSON-object response."""
        requestId: str = str(message.get("requestId"))
        if self._broken:
            raise AdapterError("broken", "adapter process already failed")
        try:
            kind, _ = self._lines.get_nowait()
        except queue.Empty:
            pass
        else:
            raise self._fail("unsolicited-output" if kind == "line" else "exited",
                             f"adapter wrote output before request '{requestId}'")
        try:
            stdin: IO[bytes] = self._process.stdin  # type: ignore[assignment]
            stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
            stdin.flush()
        except OSError as error:
            raise self._fail("exited", f"cannot write request '{requestId}': {error}") from error
        try:
            kind, line = self._lines.get(timeout=self.timeout)
        except queue.Empty:
            raise self._fail("timeout", f"no response to request '{requestId}' within {self.timeout}s") from None
        if kind == "eof":
            try:
                self._process.wait(self.closeGrace)
            except subprocess.TimeoutExpired:
                raise self._fail("exited", f"adapter closed stdout but kept running during request "
                                           f"'{requestId}'") from None
            raise self._fail("exited", f"adapter exited with code {self._process.returncode} "
                                       f"during request '{requestId}'")
        if kind == "oversized":
            raise self._fail("oversized", f"response to '{requestId}' exceeds {self.maxResponseBytes} bytes")
        try:
            response = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise self._fail("invalid-json", f"response to '{requestId}' is not JSON: {line[:200]!r}") from error
        if not isinstance(response, dict):
            raise self._fail("invalid-json", f"response to '{requestId}' is not a JSON object")
        responseId = response.get("requestId")
        if responseId != requestId:
            if responseId in self._answered:
                raise self._fail("unsolicited-output", f"duplicate response for '{responseId}'")
            raise self._fail("request-id", f"response requestId {responseId!r} does not match {requestId!r}")
        self._answered.add(requestId)
        return response

    def kill(self) -> None:
        """Kill the adapter's whole process group immediately."""
        if self._process.poll() is None:
            try:
                os.killpg(self._process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self._process.wait()

    def close(self) -> None:
        """Close stdin, wait for exit, and fail if the adapter wrote unsolicited output or did not exit."""
        try:
            if self._process.stdin is not None and not self._process.stdin.closed:
                self._process.stdin.close()
        except OSError:
            pass
        try:
            self._process.wait(self.closeGrace)
        except subprocess.TimeoutExpired:
            raise self._fail("timeout", "adapter did not exit after stdin closed") from None
        finally:
            self.kill()
        self._stdoutThread.join(CLOSE_GRACE)
        self._stderrThread.join(CLOSE_GRACE)
        for stream in (self._process.stdout, self._process.stderr):
            if stream is not None:
                stream.close()
        if self._broken:
            return
        while True:
            try:
                kind, line = self._lines.get_nowait()
            except queue.Empty:
                return
            if kind == "line":
                self._broken = True
                raise AdapterError("unsolicited-output", f"adapter wrote unsolicited output: {line[:200]!r}",
                                   self.stderr_text())

    def __enter__(self) -> "AdapterProcess":
        """Return self for ``with`` usage."""
        return self

    def __exit__(self, excType: type[BaseException] | None, exc: BaseException | None,
                 traceback: TracebackType | None) -> None:
        """Close the adapter; transport errors at close are suppressed only when another exception is active."""
        try:
            self.close()
        except AdapterError:
            if excType is None:
                raise
