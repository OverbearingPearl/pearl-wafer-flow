"""The one record shape every check emits.

A finding is data, not an exit code. A check may report a hundred problems and
still let the next check run; the orchestrator counts ERROR records and owns
the gate.
"""

from __future__ import annotations

from dataclasses import dataclass

ERROR = "ERROR"
WARN = "WARN"


@dataclass(frozen=True)
class Finding:
    """One diagnostic: severity, check name, file, line, message."""

    severity: str
    check: str
    file: str
    line: int
    message: str

    def tsv(self) -> str:
        """The record on one line, with tabs and newlines made harmless."""
        message = self.message.replace("\t", " ").replace("\n", " ")
        message = message.replace("\r", " ")
        return "%s\t%s\t%s\t%d\t%s" % (
            self.severity,
            self.check,
            self.file,
            self.line,
            message,
        )


def error(check: str, file: str, line: int, message: str) -> Finding:
    """An ERROR record: it fails the run."""
    return Finding(ERROR, check, file, line, message)


def warn(check: str, file: str, line: int, message: str) -> Finding:
    """A WARN record: it is printed and never fails the run."""
    return Finding(WARN, check, file, line, message)


def emit_all(findings: list[Finding]) -> None:
    """Print records as TSV on stdout, one per line."""
    for item in findings:
        print(item.tsv())
