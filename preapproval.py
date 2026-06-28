"""Low-level TransferPreapproval setup via Ledger API (no setup-proposal shortcut)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from config import CantonConfig
from ledger_client import CantonLedgerClient


@dataclass
class PreApprovalSetupResult:
    proposal_update_id: str | None
    accept_update_id: str | None
    proposal_contract_id: str | None
    message: str


class PreApprovalService:
    def __init__(self, config: CantonConfig, ledger: CantonLedgerClient) -> None:
        self._config = config
        self._ledger = ledger

    async def setup(self, party_id: str, *, skip_accept: bool = False) -> PreApprovalSetupResult:
        provider = self._require(self._config.provider_party, "CANTON_PROVIDER_PARTY")
        dso = self._require(self._config.dso_party, "CANTON_DSO_PARTY")

        create_cmd = {
            "CreateCommand": {
                "templateId": self._config.template_preapproval_proposal,
                "createArguments": {
                    "receiver": party_id,
                    "provider": provider,
                    "expectedDso": dso,
                },
            },
        }
        proposal_tx = await self._ledger.submit_and_wait_for_transaction(
            act_as=[party_id],
            commands=[create_cmd],
        )
        proposal_update_id = _update_id(proposal_tx)
        proposal_cid = _find_created_contract_id(
            proposal_tx,
            self._config.template_preapproval_proposal,
        )

        if skip_accept:
            return PreApprovalSetupResult(
                proposal_update_id=proposal_update_id,
                accept_update_id=None,
                proposal_contract_id=proposal_cid,
                message="Created TransferPreapprovalProposal; accept skipped.",
            )

        if proposal_cid is None:
            proposal_cid = await self._find_proposal_contract(party_id)
        if proposal_cid is None:
            raise RuntimeError(
                "Proposal transaction succeeded but proposal contract id was not found.",
            )

        expires_at = (datetime.now(tz=UTC) + timedelta(days=90)).isoformat().replace("+00:00", "Z")
        payment_context = await self._build_payment_context(provider)

        accept_cmd = {
            "ExerciseCommand": {
                "templateId": self._config.template_preapproval_proposal,
                "contractId": proposal_cid,
                "choice": "TransferPreapprovalProposal_Accept",
                "choiceArgument": {
                    "context": payment_context,
                    "inputs": [],
                    "expiresAt": expires_at,
                },
            },
        }
        try:
            accept_tx = await self._ledger.submit_and_wait_for_transaction(
                act_as=[provider],
                read_as=[party_id, provider],
                commands=[accept_cmd],
            )
        except RuntimeError as exc:
            return PreApprovalSetupResult(
                proposal_update_id=proposal_update_id,
                accept_update_id=None,
                proposal_contract_id=proposal_cid,
                message=(
                    "Proposal created. Accept failed — provider JWT may lack rights or "
                    f"inputs/context are incomplete: {exc}"
                ),
            )

        return PreApprovalSetupResult(
            proposal_update_id=proposal_update_id,
            accept_update_id=_update_id(accept_tx),
            proposal_contract_id=proposal_cid,
            message="TransferPreapproval setup complete.",
        )

    async def _find_proposal_contract(self, party_id: str) -> str | None:
        rows = await self._ledger.query_template_contracts(
            party_id=party_id,
            template_id=self._config.template_preapproval_proposal,
        )
        for row in rows:
            event = row.get("createdEvent") or row.get("contractEntry", {}).get("JsActiveContract", {})
            if isinstance(event, dict):
                nested = event.get("createdEvent") or event
                cid = nested.get("contractId")
                if cid:
                    return str(cid)
        return None

    async def _build_payment_context(self, provider: str) -> dict[str, Any]:
        """Build PaymentTransferContext using the active AmuletRules contract."""
        rows = await self._ledger.query_template_contracts(
            party_id=provider,
            template_id=self._config.template_amulet_rules,
        )
        amulet_rules_cid: str | None = None
        for row in rows:
            event = row.get("createdEvent") or row
            if isinstance(event, dict):
                nested = event.get("createdEvent") or event
                cid = nested.get("contractId")
                if cid:
                    amulet_rules_cid = str(cid)
                    break
        context: dict[str, Any] = {
            "amuletRules": amulet_rules_cid,
            "context": {
                "openMiningRound": None,
                "issuingMiningRounds": [],
                "validatorRights": [],
            },
        }
        if amulet_rules_cid is None:
            raise RuntimeError(
                "No AmuletRules contract found for provider; "
                "set CANTON_PROVIDER_PARTY and ensure provider can read AmuletRules.",
            )
        return context

    @staticmethod
    def _require(value: str | None, env_name: str) -> str:
        if not value:
            raise ValueError(f"{env_name} must be set for PreApproval setup.")
        return value


def _update_id(tx_response: dict[str, Any]) -> str | None:
    transaction = tx_response.get("transaction") or tx_response
    update_id = transaction.get("updateId")
    return str(update_id) if update_id else None


def _find_created_contract_id(tx_response: dict[str, Any], template_id: str) -> str | None:
    transaction = tx_response.get("transaction") or tx_response
    events = transaction.get("events") or []
    template_suffix = template_id.split(":")[-1]
    for event in events:
        created = event.get("CreatedEvent")
        if not created:
            continue
        tid = str(created.get("templateId", ""))
        if template_id in tid or tid.endswith(template_suffix):
            cid = created.get("contractId")
            if cid:
                return str(cid)
    return None
