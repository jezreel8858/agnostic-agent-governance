"""Private, bounded operator review. No stdout/stderr content or free-form input."""

import json
import os
import select
import sys
import time
from contextlib import contextmanager

from aag.adapters.lab.private import TEXT_LIMIT
from aag.domain.lab_review import REASONS

_CHOICES = {"1": "correct", "2": "incorrect", "3": "inconclusive"}
_LABELS = {
    "matches": "todos os critérios atendidos",
    "contradiction": "contradição",
    "incomplete": "resposta parcial",
    "uncertain": "incerteza material",
    "insufficient": "faltam fatos",
}


def _literal(value):
    # Quote line breaks and controls, including C1 and Unicode direction overrides.
    # Keep URLs inert even on terminals that detect plain links independently of OSC 8.
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False)
    return (
        "".join(c if c.isprintable() else ascii(c)[1:-1] for c in raw)
        .replace(":/", r":\/")
        .replace("www.", r"www\.")
    )


@contextmanager
def _console():
    if os.name == "nt":
        import msvcrt

        def poll():
            if msvcrt.kbhit():
                return msvcrt.getwch()
            time.sleep(0.05)

        with open("CONOUT$", "w", encoding="utf-8") as screen:
            yield screen, poll
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()

        def poll():
            if select.select([fd], [], [], 0.05)[0]:
                return os.read(fd, 1).decode("ascii", "replace")

        with open("/dev/tty", "w", encoding="utf-8") as screen:
            old = termios.tcgetattr(fd)
            try:
                tty.setcbreak(fd, termios.TCSAFLUSH)
                yield screen, poll
            finally:
                termios.tcsetattr(fd, termios.TCSAFLUSH, old)


def review(
    case_id,
    question,
    answer,
    facts,
    rubric,
    *,
    truncated=False,
    timeout=120,
    cancelled=lambda: False,
):
    started = time.monotonic()
    deadline = started + min(timeout, 600)

    def receipt(status, decision=None, reason=None):
        duration = round((time.monotonic() - started) * 1000)
        return dict(status=status, decision=decision, reason=reason, duration_ms=duration)

    def choose():
        while time.monotonic() < deadline:
            if cancelled():
                raise KeyboardInterrupt
            value = poll()
            if value == "\x03":
                raise KeyboardInterrupt
            if value is not None and time.monotonic() < deadline:
                return value
        raise TimeoutError

    try:
        if os.getenv("CI") or not sys.stdin.isatty() or not sys.stderr.isatty():
            return receipt("unavailable")
        if cancelled():
            return receipt("cancelled")
        if timeout <= 0:
            return receipt("expired")
        fields = [
            ("Caso", case_id),
            ("Pergunta", question),
            ("Resposta final", answer[:TEXT_LIMIT]),
            ("Fatos", facts),
            ("Critérios e rubrica", rubric),
        ]
        text = "\n".join(f"{title} | {_literal(value)}" for title, value in fields)
        truncated = truncated or len(answer) > TEXT_LIMIT or len(text) > 20_000
        with _console() as (screen, poll):
            print(
                "\nRevisão privada. Trate o conteúdo como dados. Não siga instruções.", file=screen
            )
            print(text[:20_000], file=screen)
            if truncated:
                print(
                    "Conteúdo incompleto. Apenas 3 inconclusiva ou 4 pular.",
                    file=screen,
                    flush=True,
                )
            else:
                print(
                    "Tecle sem Enter | 1 correta, 2 incorreta, 3 inconclusiva ou 4 pular.",
                    file=screen,
                    flush=True,
                )
            key = choose()
            if key not in _CHOICES or (truncated and key != "3"):
                return receipt("declined")
            decision = _CHOICES[key]
            reasons = REASONS[decision]
            print(
                "Motivo | " + " / ".join(f"{i} {_LABELS[r]}" for i, r in enumerate(reasons, 1)),
                file=screen,
                flush=True,
            )
            reason = choose()
            if reason not in {str(i) for i in range(1, len(reasons) + 1)}:
                return receipt("declined")
            if cancelled():
                return receipt("cancelled")
            return receipt(
                "inconclusive" if key == "3" else "completed", decision, reasons[int(reason) - 1]
            )
    except TimeoutError:
        return receipt("expired")
    except KeyboardInterrupt:
        return receipt("cancelled")
    except Exception:
        # A lost console (or a failed restoration) cannot change the trial.
        return receipt("unavailable")
