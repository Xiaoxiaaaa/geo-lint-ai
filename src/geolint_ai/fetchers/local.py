"""Local files, globs and stdin."""

from __future__ import annotations

import glob
import sys
import time
from pathlib import Path

from geolint_ai.errors import InputError
from geolint_ai.fetchers.base import FetchResult, decode_html, site_path_for_file

_GLOB_CHARS = set("*?[")


def expand_targets(targets: list[str]) -> list[str]:
    """Expand globs and directories; keep URLs and '-' as they are. Order is stable."""
    out: list[str] = []
    for t in targets:
        if t == "-" or t.startswith(("http://", "https://")):
            out.append(t)
            continue
        p = Path(t)
        if p.is_dir():
            matches = sorted(glob.glob(str(p / "**" / "*.html"), recursive=True))
            if not matches:
                raise InputError(f"no .html files under directory {t}")
            out.extend(matches)
        elif _GLOB_CHARS & set(t) and not p.exists():
            matches = sorted(m for m in glob.glob(t, recursive=True) if Path(m).is_file())
            if not matches:
                raise InputError(f"no files match {t!r}")
            out.extend(matches)
        else:
            out.append(t)
    return list(dict.fromkeys(out))


def fetch_file(target: str, site_root: str | None = None) -> FetchResult:
    path = Path(target)
    started = time.perf_counter()
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise InputError(f"file not found: {target}") from None
    except IsADirectoryError:
        raise InputError(f"is a directory: {target}") from None
    except OSError as exc:
        raise InputError(f"cannot read {target}: {exc.strerror}") from None
    return FetchResult(
        target=target,
        kind="file",
        html=decode_html(data),
        byte_count=len(data),
        site_path=site_path_for_file(path, Path(site_root) if site_root else None),
        elapsed_ms=int((time.perf_counter() - started) * 1000),
    )


def fetch_stdin() -> FetchResult:
    data = sys.stdin.buffer.read()
    return FetchResult(target="<stdin>", kind="stdin", html=decode_html(data), byte_count=len(data))
