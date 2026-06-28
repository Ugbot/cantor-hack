"""Ed25519 key generation and topology transaction signing."""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


@dataclass
class PartyKeyMaterial:
    party_hint: str
    public_key_hex: str
    private_key_hex: str
    party_id: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> PartyKeyMaterial:
        return cls(
            party_hint=str(data["party_hint"]),
            public_key_hex=str(data["public_key_hex"]),
            private_key_hex=str(data["private_key_hex"]),
            party_id=str(data["party_id"]) if data.get("party_id") else None,
        )


def generate_key_material(party_hint: str) -> PartyKeyMaterial:
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    private_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return PartyKeyMaterial(
        party_hint=party_hint,
        public_key_hex=public_bytes.hex(),
        private_key_hex=private_bytes.hex(),
    )


def public_key_raw_base64(public_key_hex: str) -> str:
    return base64.b64encode(bytes.fromhex(public_key_hex)).decode("ascii")


def ledger_signing_public_key(public_key_hex: str) -> dict[str, str]:
    """JSON Ledger API SigningPublicKey for Ed25519 raw keys."""
    return {
        "format": "CRYPTO_KEY_FORMAT_RAW",
        "keyData": public_key_raw_base64(public_key_hex),
        "keySpec": "SIGNING_KEY_SPEC_EC_CURVE25519",
    }


def sign_topology_hash(private_key_hex: str, hash_hex: str) -> str:
    """Sign a topology tx hash (Splice Validator API — hex hash, hex signature)."""
    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_key_hex))
    signature = private_key.sign(bytes.fromhex(hash_hex))
    return signature.hex()


def sign_multi_hash_base64(private_key_hex: str, multi_hash: str) -> str:
    """Sign combined multiHash (JSON Ledger API — base64 signature)."""
    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_key_hex))
    hash_bytes = _decode_hash_bytes(multi_hash)
    signature = private_key.sign(hash_bytes)
    return base64.b64encode(signature).decode("ascii")


def ledger_signature(
    private_key_hex: str,
    multi_hash: str,
    public_key_fingerprint: str,
) -> dict[str, str]:
    """JSON Ledger API Signature for multiHashSignatures."""
    return {
        "format": "SIGNATURE_FORMAT_RAW",
        "signature": sign_multi_hash_base64(private_key_hex, multi_hash),
        "signedBy": public_key_fingerprint,
        "signingAlgorithmSpec": "SIGNING_ALGORITHM_SPEC_ED25519",
    }


def _decode_hash_bytes(multi_hash: str) -> bytes:
    stripped = multi_hash.strip()
    try:
        return bytes.fromhex(stripped)
    except (ValueError, binascii.Error):
        try:
            return base64.b64decode(stripped)
        except binascii.Error:
            return stripped.encode("utf-8")


def key_file_path(keys_dir: Path, party_hint: str) -> Path:
    safe_hint = party_hint.replace(":", "_").replace("/", "_")
    return keys_dir / f"{safe_hint}.json"


def save_key_material(path: Path, material: PartyKeyMaterial) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(material.to_dict(), indent=2) + "\n", encoding="utf-8")


def load_key_material(path: Path) -> PartyKeyMaterial:
    data = json.loads(path.read_text(encoding="utf-8"))
    return PartyKeyMaterial.from_dict(data)
