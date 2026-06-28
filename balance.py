"""ACS balance queries for Holding and TransferPreapproval contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from config import CantonConfig
from ledger_client import CantonLedgerClient


@dataclass
class HoldingBalance:
    contract_id: str
    amount: Decimal
    instrument_admin: str | None = None
    instrument_id: str | None = None
    raw_view: dict[str, Any] = field(default_factory=dict)


@dataclass
class BalanceReport:
    party_id: str
    holdings: list[HoldingBalance]
    preapproval_contract_ids: list[str]
    total_cc: Decimal

    def summary(self) -> str:
        lines = [
            f"Party: {self.party_id}",
            f"Total CC (Holdings): {self.total_cc}",
            f"Holding UTXOs: {len(self.holdings)}",
            f"TransferPreapproval contracts: {len(self.preapproval_contract_ids)}",
        ]
        for holding in self.holdings:
            instrument = holding.instrument_id or "unknown"
            admin = holding.instrument_admin or "unknown"
            lines.append(
                f"  - {holding.amount} ({instrument} @ {admin}) cid={holding.contract_id[:16]}...",
            )
        for cid in self.preapproval_contract_ids:
            lines.append(f"  - PreApproval cid={cid[:16]}...")
        return "\n".join(lines)


class BalanceService:
    def __init__(self, config: CantonConfig, ledger: CantonLedgerClient) -> None:
        self._config = config
        self._ledger = ledger

    async def report(self, party_id: str) -> BalanceReport:
        holding_rows = await self._ledger.active_contracts(
            party_id=party_id,
            interface_id=self._config.interface_holding,
        )
        holdings = [h for row in holding_rows if (h := _parse_holding(row)) is not None]

        preapproval_cids: list[str] = []
        for template_hint in (
            self._config.template_preapproval_proposal,
            "#splice-wallet:Splice.Wallet.TransferPreapproval:TransferPreapproval",
        ):
            try:
                rows = await self._ledger.query_template_contracts(
                    party_id=party_id,
                    template_id=template_hint,
                )
            except RuntimeError:
                continue
            preapproval_cids.extend(_collect_contract_ids(rows))

        total = sum((h.amount for h in holdings), start=Decimal("0"))
        return BalanceReport(
            party_id=party_id,
            holdings=holdings,
            preapproval_contract_ids=sorted(set(preapproval_cids)),
            total_cc=total,
        )


def _parse_holding(row: dict[str, Any]) -> HoldingBalance | None:
    created = row.get("createdEvent") or row.get("contractEntry", {}).get("JsActiveContract", {})
    if isinstance(created, dict) and "createdEvent" in created:
        created = created["createdEvent"]
    if not isinstance(created, dict):
        return None

    contract_id = created.get("contractId")
    if not contract_id:
        return None

    view: dict[str, Any] = {}
    for interface_view in created.get("interfaceViews") or []:
        if interface_view.get("viewValue"):
            view = interface_view["viewValue"]
            break
    if not view:
        view = created.get("createArgument") or {}

    amount_raw = view.get("amount")
    if amount_raw is None:
        return None

    try:
        amount = Decimal(str(amount_raw))
    except (InvalidOperation, ValueError):
        return None

    instrument = view.get("instrument") or view.get("instrumentId") or {}
    instrument_admin = instrument.get("admin") if isinstance(instrument, dict) else None
    instrument_id = instrument.get("id") if isinstance(instrument, dict) else None

    return HoldingBalance(
        contract_id=str(contract_id),
        amount=amount,
        instrument_admin=str(instrument_admin) if instrument_admin else None,
        instrument_id=str(instrument_id) if instrument_id else None,
        raw_view=view,
    )


def _collect_contract_ids(rows: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for row in rows:
        created = row.get("createdEvent") or row
        if isinstance(created, dict):
            nested = created.get("createdEvent") or created
            cid = nested.get("contractId")
            if cid:
                ids.append(str(cid))
    return ids
