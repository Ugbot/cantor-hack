"""Persist allocated / onboarded party metadata locally."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

PartyMode = Literal["internal", "topology"]


@dataclass
class StoredParty:
    party_id: str
    mode: PartyMode
    hint: str
    key_file: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> StoredParty:
        return cls(
            party_id=str(data["party_id"]),
            mode=str(data["mode"]),  # type: ignore[arg-type]
            hint=str(data["hint"]),
            key_file=str(data["key_file"]) if data.get("key_file") else None,
        )


def save_party(path: Path, party: StoredParty) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(party.to_dict(), indent=2) + "\n", encoding="utf-8")


def load_party(path: Path) -> StoredParty | None:
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return StoredParty.from_dict(data)


def resolve_party_id(path: Path, override: str | None) -> str:
    if override:
        return override
    stored = load_party(path)
    if stored is None:
        raise ValueError(
            "No party id provided and no stored party found. "
            "Run `party allocate` or `party onboard-topology` first.",
        )
    return stored.party_id
