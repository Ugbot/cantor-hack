"""Canton low-level lab CLI — C8 DevNet."""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal, InvalidOperation

from admin_client import SpliceValidatorClient
from auth import CantonAuthClient
from balance import BalanceService
from config import CantonConfig
from keys import (
    generate_key_material,
    key_file_path,
    load_key_material,
    save_key_material,
)
from ledger_client import CantonLedgerClient
from party_store import StoredParty, load_party, resolve_party_id, save_party
from preapproval import PreApprovalService
from transfer import TransferService


async def cmd_auth_test(_: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    auth = CantonAuthClient(config)
    token = await auth.get_token()
    print(f"JWT acquired (expires_in={token.expires_in}s)")
    print(f"token_prefix={token.access_token[:24]}...")
    return 0


async def cmd_party_allocate(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    auth = CantonAuthClient(config)
    ledger = CantonLedgerClient(config, auth)
    hint = args.hint or config.party_hint
    party_id = await ledger.allocate_party(hint)
    save_party(
        config.party_store_path,
        StoredParty(party_id=party_id, mode="internal", hint=hint),
    )
    _print_party_id(party_id, config, quiet=getattr(args, "quiet", False))
    return 0


def _print_party_id(party_id: str, config: CantonConfig, *, quiet: bool) -> None:
    if quiet:
        print(party_id)
        return
    print(f"partyId={party_id}")
    print(f"Stored at {config.party_store_path}")


async def cmd_party_show(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    party_id = resolve_party_id(config.party_store_path, args.party)
    if args.quiet:
        print(party_id)
    else:
        stored = load_party(config.party_store_path)
        print(f"partyId={party_id}")
        if stored is not None:
            print(f"mode={stored.mode} hint={stored.hint}")
    return 0


async def cmd_party_generate(args: argparse.Namespace) -> int:
    """Create a new party on DevNet and print its partyId."""
    if args.method == "internal":
        return await cmd_party_allocate(args)
    return await cmd_party_onboard_topology(
        argparse.Namespace(
            hint=args.hint,
            key_file=args.key_file,
            backend=args.backend,
            quiet=args.quiet,
        ),
    )


async def _onboard_topology_splice(
    config: CantonConfig,
    auth: CantonAuthClient,
    hint: str,
    key_path,
    material,
) -> str:
    validator = SpliceValidatorClient(config, auth)
    generated = await validator.generate_topology(hint, material.public_key_hex)
    await validator.submit_topology(material.public_key_hex, material, generated.transactions)
    return generated.party_id


async def _onboard_topology_ledger(
    config: CantonConfig,
    auth: CantonAuthClient,
    hint: str,
    material,
) -> str:
    ledger = CantonLedgerClient(config, auth)
    generated = await ledger.generate_external_topology(hint, material.public_key_hex)
    return await ledger.allocate_external_party(material, generated)


async def cmd_party_onboard_topology(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    auth = CantonAuthClient(config)
    hint = args.hint or config.party_hint
    backend = args.backend

    key_path = args.key_file or key_file_path(config.keys_dir, hint)
    if key_path.is_file():
        material = load_key_material(key_path)
    else:
        material = generate_key_material(hint)
        save_key_material(key_path, material)

    if backend == "splice":
        party_id = await _onboard_topology_splice(config, auth, hint, key_path, material)
    else:
        party_id = await _onboard_topology_ledger(config, auth, hint, material)

    material.party_id = party_id
    save_key_material(key_path, material)
    save_party(
        config.party_store_path,
        StoredParty(
            party_id=party_id,
            mode="topology",
            hint=hint,
            key_file=str(key_path),
        ),
    )
    if not getattr(args, "quiet", False):
        print(f"Topology backend: {backend}")
        print(f"Key material: {key_path}")
    _print_party_id(party_id, config, quiet=getattr(args, "quiet", False))
    return 0


async def cmd_preapproval_setup(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    auth = CantonAuthClient(config)
    ledger = CantonLedgerClient(config, auth)
    service = PreApprovalService(config, ledger)
    party_id = resolve_party_id(config.party_store_path, args.party)
    result = await service.setup(party_id, skip_accept=args.proposal_only)
    print(result.message)
    if result.proposal_update_id:
        print(f"proposal_update_id={result.proposal_update_id}")
    if result.accept_update_id:
        print(f"accept_update_id={result.accept_update_id}")
    if result.proposal_contract_id:
        print(f"proposal_contract_id={result.proposal_contract_id}")
    return 0


async def cmd_balance_show(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    auth = CantonAuthClient(config)
    ledger = CantonLedgerClient(config, auth)
    service = BalanceService(config, ledger)
    party_id = resolve_party_id(config.party_store_path, args.party)
    report = await service.report(party_id)
    print(report.summary())
    return 0


async def cmd_transfer_send(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    auth = CantonAuthClient(config)
    ledger = CantonLedgerClient(config, auth)
    service = TransferService(config, auth, ledger)

    sender = resolve_party_id(config.party_store_path, args.sender)
    receiver = args.to or config.transfer_receiver
    if not receiver:
        raise ValueError("Provide --to or set CANTON_TRANSFER_RECEIVER.")

    try:
        amount = Decimal(args.amount)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid amount: {args.amount}") from exc

    result = await service.send(sender=sender, receiver=receiver, amount=amount)
    print(result.message)
    print(f"update_id={result.update_id}")
    print(f"factory_id={result.factory_id}")
    print(f"transfer: {result.sender} -> {result.receiver} amount={result.amount}")
    return 0


async def cmd_lab_run_all(args: argparse.Namespace) -> int:
    config = CantonConfig.from_env()
    hint = args.hint or config.party_hint

    if args.mode == "internal":
        await cmd_party_allocate(argparse.Namespace(hint=hint))
    else:
        await cmd_party_onboard_topology(
            argparse.Namespace(
                hint=hint,
                key_file=None,
                backend=getattr(args, "backend", "splice"),
            ),
        )

    stored = load_party(config.party_store_path)
    if stored is None:
        print("Party onboarding failed.", file=sys.stderr)
        return 1

    print(f"\n=== Share this PartyId with C8 for CC faucet ===\n{stored.party_id}\n")

    try:
        await cmd_preapproval_setup(argparse.Namespace(party=stored.party_id, proposal_only=False))
    except ValueError as exc:
        print(f"PreApproval skipped: {exc}")

    await cmd_balance_show(argparse.Namespace(party=stored.party_id))
    print("\nNext steps:")
    print("  1. Share partyId with C8 team for Canton Coins")
    print("  2. Re-run: python main.py balance show")
    print("  3. Optional: python main.py transfer send --to <receiver> --amount 1.0")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cantor",
        description="Cantor hack — Canton Network low-level lab CLI (C8 DevNet)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    auth_parser = sub.add_parser("auth", help="Authentication commands")
    auth_sub = auth_parser.add_subparsers(dest="auth_cmd", required=True)
    auth_sub.add_parser("test", help="Fetch JWT from Keycloak")

    party_parser = sub.add_parser("party", help="Party onboarding")
    party_sub = party_parser.add_subparsers(dest="party_cmd", required=True)

    generate = party_sub.add_parser(
        "generate",
        help="Create a new party and print partyId (default entry point)",
    )
    generate.add_argument("--hint", help="Party id hint (default: CANTON_PARTY_HINT)")
    generate.add_argument(
        "--method",
        choices=["internal", "topology"],
        default="internal",
        help="internal=POST /v2/parties (default); topology=external-party onboarding",
    )
    generate.add_argument(
        "--backend",
        choices=["splice", "ledger"],
        default="splice",
        help="Topology backend when --method topology",
    )
    generate.add_argument("--key-file", type=str, help="Path to Ed25519 key JSON (topology only)")
    generate.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Print only the partyId (for scripts)",
    )

    show = party_sub.add_parser("show", help="Print stored partyId")
    show.add_argument("--party", help="Party id override (default: stored party)")
    show.add_argument("-q", "--quiet", action="store_true", help="Print only the partyId")

    allocate = party_sub.add_parser("allocate", help="Allocate custodial internal party")
    allocate.add_argument("--hint", help="Party id hint")

    topology = party_sub.add_parser(
        "onboard-topology",
        help="Onboard via topology generate/submit",
    )
    topology.add_argument("--hint", help="Party hint")
    topology.add_argument("--key-file", type=str, help="Path to Ed25519 key JSON")
    topology.add_argument(
        "--backend",
        choices=["splice", "ledger"],
        default="splice",
        help="splice=Splice Validator REST (lab default); ledger=JSON Ledger /v2/parties/external/*",
    )

    preapproval_parser = sub.add_parser("preapproval", help="PreApproval setup")
    preapproval_sub = preapproval_parser.add_subparsers(dest="preapproval_cmd", required=True)
    setup = preapproval_sub.add_parser("setup", help="Create (+ accept) TransferPreapprovalProposal")
    setup.add_argument("--party", help="Party id (default: stored party)")
    setup.add_argument(
        "--proposal-only",
        action="store_true",
        help="Only create proposal; skip provider accept",
    )

    balance_parser = sub.add_parser("balance", help="ACS balance queries")
    balance_sub = balance_parser.add_subparsers(dest="balance_cmd", required=True)
    show = balance_sub.add_parser("show", help="Show CC holdings and preapprovals")
    show.add_argument("--party", help="Party id (default: stored party)")

    transfer_parser = sub.add_parser("transfer", help="Token Standard transfers")
    transfer_sub = transfer_parser.add_subparsers(dest="transfer_cmd", required=True)
    send = transfer_sub.add_parser("send", help="Send CC via TransferFactory")
    send.add_argument("--sender", help="Sender party (default: stored party)")
    send.add_argument("--to", help="Receiver party id")
    send.add_argument("--amount", default="1.0", help="Amount to transfer")

    lab = sub.add_parser("lab", help="Run lab checklist")
    lab_sub = lab.add_subparsers(dest="lab_cmd", required=True)
    run_all = lab_sub.add_parser("run-all", help="Party + preapproval + balance")
    run_all.add_argument("--hint", help="Party hint")
    run_all.add_argument(
        "--mode",
        choices=["internal", "topology"],
        default="internal",
        help="Party onboarding mode",
    )
    run_all.add_argument(
        "--backend",
        choices=["splice", "ledger"],
        default="splice",
        help="Topology backend when --mode topology",
    )

    return parser


async def async_main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "auth" and args.auth_cmd == "test":
            return await cmd_auth_test(args)
        if args.command == "party" and args.party_cmd == "generate":
            return await cmd_party_generate(args)
        if args.command == "party" and args.party_cmd == "show":
            return await cmd_party_show(args)
        if args.command == "party" and args.party_cmd == "allocate":
            return await cmd_party_allocate(args)
        if args.command == "party" and args.party_cmd == "onboard-topology":
            return await cmd_party_onboard_topology(args)
        if args.command == "preapproval" and args.preapproval_cmd == "setup":
            return await cmd_preapproval_setup(args)
        if args.command == "balance" and args.balance_cmd == "show":
            return await cmd_balance_show(args)
        if args.command == "transfer" and args.transfer_cmd == "send":
            return await cmd_transfer_send(args)
        if args.command == "lab" and args.lab_cmd == "run-all":
            return await cmd_lab_run_all(args)
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


def main() -> None:
    raise SystemExit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
