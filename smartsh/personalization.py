"""Local personalization engine for smartsh command ranking."""

from __future__ import annotations

import difflib
import math
import os
import re
import shlex
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .private import holds_secret
from .storage import DATA_DIR, read_json, update_json

SCHEMA_VERSION = 1
LEARNING_PATH = DATA_DIR / "learning.json"


# not worth offering again: trivial, or (cd) only right in the folder it was typed in
NOT_SUGGESTED = {"cd", "clear", "pwd", "exit"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat()


def _from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def default_learning_data() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": _to_iso(_utc_now()),
        "commands": {},
    }


def _is_usable(data: dict) -> bool:
    return data.get("schema_version") == SCHEMA_VERSION and isinstance(data.get("commands"), dict)


def _make_usable(data: dict) -> None:
    if not _is_usable(data):
        data.clear()
        data.update(default_learning_data())
    data["commands"] = {cmd: entry for cmd, entry in data["commands"].items() if isinstance(entry, dict)}


def _extract_base_command(line: str) -> str:
    stripped = line.strip()
    if not stripped:
        return ""
    try:
        parts = shlex.split(stripped)
    except ValueError:
        parts = stripped.split()
    return parts[0] if parts else ""


def extract_base_command(line: str) -> str:
    return _extract_base_command(line)


def is_sensitive_command(line: str, denylist_patterns: Iterable[str]) -> bool:
    """Whether the line matches a denylist pattern, or contains a password or key by its shape."""
    if holds_secret(line):
        return True
    lowered = line.lower()
    for pattern in denylist_patterns:
        if not pattern:
            continue
        try:
            if re.search(pattern, lowered, flags=re.IGNORECASE):
                return True
        except re.error:
            if pattern.lower() in lowered:
                return True
    return False


@dataclass
class RankingWeights:
    match: float = 0.55
    frequency: float = 0.2
    recency: float = 0.2
    context: float = 0.05


class PersonalizationStore:
    def __init__(self, data_path: Path, decay_days: float = 30.0) -> None:
        self.data_path = data_path
        self.decay_days = max(decay_days, 1.0)
        self.data = self._load_or_reset()

    def _load_or_reset(self) -> dict:
        data = read_json(self.data_path)
        if not _is_usable(data):
            update_json(self.data_path, _make_usable)
            data = read_json(self.data_path)
        _make_usable(data)  # it is still unusable when the file cannot be written
        return data

    def save(self) -> None:
        def replace(data: dict) -> None:
            data.clear()
            data.update(self.data, updated_at=_to_iso(_utc_now()))

        update_json(self.data_path, replace)

    def reset(self) -> None:
        self.data = default_learning_data()
        self.save()

    def record_success(self, line: str, cwd: str, previous_base: str | None, seconds: float = 0.0) -> None:
        cmd = line.strip()
        if not cmd:
            return

        base = _extract_base_command(cmd)
        if not base:
            return

        def count(data: dict) -> None:
            _make_usable(data)
            commands = data.setdefault("commands", {})
            entry = commands.setdefault(
                cmd,
                {
                    "base": base,
                    "count": 0,
                    "last_used": None,
                    "cwd_counts": {},
                    "prev_counts": {},
                },
            )

            entry["base"] = base
            entry["count"] = int(entry.get("count", 0)) + 1
            entry["last_used"] = _to_iso(_utc_now())

            cwd_counts = entry.setdefault("cwd_counts", {})
            if cwd:
                cwd_counts[cwd] = int(cwd_counts.get(cwd, 0)) + 1

            prev_counts = entry.setdefault("prev_counts", {})
            if previous_base:
                prev_counts[previous_base] = int(prev_counts.get(previous_base, 0)) + 1
            if seconds >= 1:  # the usual time: the average, where the latest runs count most
                usual = entry.get("seconds")
                entry["seconds"] = round((usual + seconds) / 2, 1) if isinstance(usual, (int, float)) else round(seconds, 1)
            data["updated_at"] = entry["last_used"]
            self.data = data

        # counted on what the file holds now, so two open shells keep each other's commands
        if not update_json(self.data_path, count):
            count(self.data)

    def learned_commands(self) -> list[str]:
        """Whole commands that worked before, as typed."""
        return [cmd for cmd in self.data.get("commands", {}) if _extract_base_command(cmd) not in NOT_SUGGESTED]

    def used_here(self, cwd: str, query: str = "", limit: int = 4) -> list[tuple[str, int]]:
        """Commands used in this folder that contain the query, most used first, with their counts."""
        q = query.strip().lower()
        found = [
            (cmd, int(entry.get("cwd_counts", {}).get(cwd, 0)), entry.get("last_used") or "")
            for cmd, entry in self.data.get("commands", {}).items()
            if q in cmd.lower() and _extract_base_command(cmd) not in NOT_SUGGESTED
        ]
        found = [item for item in found if item[1] > 0]
        found.sort(key=lambda item: item[2], reverse=True)
        found.sort(key=lambda item: item[1], reverse=True)
        return [(cmd, count) for cmd, count, _ in found[:limit]]

    def usual_time(self, command: str) -> float:
        """In seconds; 0 when it is quick or not known."""
        usual = self.data.get("commands", {}).get(command, {}).get("seconds")
        return float(usual) if isinstance(usual, (int, float)) else 0.0

    def times_used(self, command: str) -> int:
        return int(self.data.get("commands", {}).get(command, {}).get("count", 0))

    def stats(self) -> dict:
        commands = self.data.get("commands", {})
        total_events = sum(int(v.get("count", 0)) for v in commands.values())
        return {
            "schema_version": self.data.get("schema_version", SCHEMA_VERSION),
            "entries": len(commands),
            "total_events": total_events,
            "path": str(self.data_path),
        }

    def rank(
        self,
        query: str,
        candidates: Iterable[str],
        cwd: str,
        previous_base: str | None,
        top_n: int,
        weights: RankingWeights | None = None,
    ) -> list[str]:
        clean_query = query.strip()
        weights = weights or RankingWeights()

        commands = self.data.get("commands", {})
        max_count = max((int(v.get("count", 0)) for v in commands.values()), default=0)
        max_count = max(max_count, 1)

        scored: list[tuple[float, str]] = []
        for candidate in set(candidates):
            match_score = self._match_score(clean_query, candidate)
            if clean_query and match_score <= 0.0:
                continue

            entry = commands.get(candidate, {})
            count = int(entry.get("count", 0))
            freq_score = math.log1p(count) / math.log1p(max_count) if count > 0 else 0.0

            recency_score = 0.0
            last_used = _from_iso(entry.get("last_used")) if entry else None
            if last_used is not None:
                age_days = max((_utc_now() - last_used).total_seconds() / 86400.0, 0.0)
                recency_score = math.exp(-age_days / self.decay_days)

            context_score = 0.0
            cwd_count = int(entry.get("cwd_counts", {}).get(cwd, 0)) if entry else 0
            prev_count = int(entry.get("prev_counts", {}).get(previous_base or "", 0)) if entry else 0
            if cwd_count > 0 or prev_count > 0:
                context_score = min(1.0, 0.7 * (cwd_count / max_count) + 0.3 * (prev_count / max_count))

            total = (
                weights.match * match_score
                + weights.frequency * freq_score
                + weights.recency * recency_score
                + weights.context * context_score
            )
            scored.append((total, candidate))

        scored.sort(key=lambda x: (-x[0], x[1]))
        return [cmd for _, cmd in scored[: max(top_n, 1)]]

    @staticmethod
    def _match_score(query: str, candidate: str) -> float:
        if not query:
            return 0.3

        q = query.lower()
        c = candidate.lower()
        if c.startswith(q):
            return 1.0
        if q in c:
            return 0.75

        if " " in q and " " not in c:
            return 0.0  # "npm run t" is past the program name, so other programs are only noise

        ratio = difflib.SequenceMatcher(None, q, c).ratio()
        if ratio < 0.45:
            return 0.0
        return 0.5 * ratio


def discover_path_commands() -> set[str]:
    commands: set[str] = set()
    for bin_dir in os.environ.get("PATH", "").split(os.pathsep):
        if not bin_dir:
            continue
        p = Path(bin_dir)
        try:
            if not p.is_dir():
                continue
            entries = list(p.iterdir())
        except OSError:
            continue
        for item in entries:
            try:
                if item.is_file() and os.access(item, os.X_OK):
                    commands.add(item.name)
            except OSError:
                # unreadable entries exist on real systems (for example on macOS); skip them
                continue
    return commands
