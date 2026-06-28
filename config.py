"""Canton DevNet configuration from environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CantonConfig:
    idp_url: str
    client_id: str
    client_secret: str
    admin_url: str
    ledger_url: str
    party_hint: str
    data_dir: Path
    provider_party: str | None
    dso_party: str | None
    cc_registry_url: str | None
    cc_instrument_admin: str | None
    cc_instrument_id: str
    transfer_receiver: str | None
    synchronizer_id: str | None
    ledger_user_id: str | None
    template_preapproval_proposal: str
    interface_holding: str
    interface_transfer_factory: str
    template_amulet_rules: str

    @classmethod
    def from_env(cls) -> CantonConfig:
        data_dir = Path(os.getenv("DATA_DIR", ".data"))
        return cls(
            idp_url=os.getenv(
                "CANTON_IDP_URL",
                "https://auth.dev.digik.cantor8.tech",
            ).rstrip("/"),
            client_id=os.getenv("CANTON_CLIENT_ID", "hackathon"),
            client_secret=os.getenv("CANTON_CLIENT_SECRET", ""),
            admin_url=os.getenv(
                "CANTON_ADMIN_URL",
                "https://api.validator.dev.digik.cantor8.tech/api/validator",
            ).rstrip("/"),
            ledger_url=os.getenv(
                "CANTON_LEDGER_URL",
                "https://api.validator.dev.digik.cantor8.tech/api/ledger",
            ).rstrip("/"),
            party_hint=os.getenv("CANTON_PARTY_HINT", "hackathon-team1"),
            data_dir=data_dir,
            provider_party=_optional("CANTON_PROVIDER_PARTY"),
            dso_party=_optional("CANTON_DSO_PARTY"),
            cc_registry_url=_optional("CANTON_CC_REGISTRY_URL"),
            cc_instrument_admin=_optional("CANTON_CC_INSTRUMENT_ADMIN"),
            cc_instrument_id=os.getenv("CANTON_CC_INSTRUMENT_ID", "Amulet"),
            transfer_receiver=_optional("CANTON_TRANSFER_RECEIVER"),
            synchronizer_id=_optional("CANTON_SYNCHRONIZER_ID"),
            ledger_user_id=_optional("CANTON_LEDGER_USER_ID"),
            template_preapproval_proposal=os.getenv(
                "CANTON_TEMPLATE_PREAPPROVAL_PROPOSAL",
                "#splice-wallet:Splice.Wallet.TransferPreapproval:TransferPreapprovalProposal",
            ),
            interface_holding=os.getenv(
                "CANTON_INTERFACE_HOLDING",
                "#splice-api-token-holding-v1:Splice.Api.Token.HoldingV1:Holding",
            ),
            interface_transfer_factory=os.getenv(
                "CANTON_INTERFACE_TRANSFER_FACTORY",
                "#splice-api-token-transfer-instruction-v1:Splice.Api.Token.TransferInstructionV1:TransferFactory",
            ),
            template_amulet_rules=os.getenv(
                "CANTON_TEMPLATE_AMULET_RULES",
                "#splice-amulet:Splice.AmuletRules:AmuletRules",
            ),
        )

    @property
    def token_url(self) -> str:
        return f"{self.idp_url}/realms/master/protocol/openid-connect/token"

    @property
    def canton_data_dir(self) -> Path:
        return self.data_dir / "canton"

    @property
    def party_store_path(self) -> Path:
        return self.canton_data_dir / "party.json"

    @property
    def keys_dir(self) -> Path:
        return self.canton_data_dir / "keys"


def _optional(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None
