# cantor-hack — Canton Network Low-Level Lab

[Canton Network](https://docs.canton.network) CLI for **C8 DevNet**: touch the ledger via Splice Validator + JSON Ledger APIs.

Imperial College hackathon lab tooling — party generation, PreApproval setup, ACS balance checks, and Token Standard transfers.

## Quick start

```bash
cp .env.example .env   # set CANTON_CLIENT_SECRET from the lab brief
export CANTON_CLIENT_SECRET='...'

uv sync

# Generate a partyId
uv run python main.py party generate --hint beng

# Or via installed script
uv run cantor party generate --hint beng
```

## Lab flow

| Step | CLI | Notes |
|------|-----|-------|
| 1. Auth | `python main.py auth test` | Keycloak JWT |
| 2. Generate partyId | `python main.py party generate --hint team1` | `POST /v2/parties` |
| 2b. Topology (lab) | `python main.py party generate --method topology` | Splice topology API |
| 3. PreApproval | `python main.py preapproval setup` | Ledger API |
| 4. Balance | `python main.py balance show` | ACS `Holding` filter |
| 5. Faucet | *(manual)* | Share partyId with C8 |
| 6. Transfer | `python main.py transfer send --to <party> --amount 1.0` | Token Standard |

## C8 DevNet endpoints

| API | URL |
|-----|-----|
| IdP | `https://auth.dev.digik.cantor8.tech` |
| Splice Validator | `https://api.validator.dev.digik.cantor8.tech/api/validator` |
| Ledger JSON | `https://api.validator.dev.digik.cantor8.tech/api/ledger` |

See [`.env.example`](.env.example) for all configuration variables.

## API layers

| Layer | Doc | Used for |
|-------|-----|----------|
| JSON Ledger API | [Ledger API](https://docs.canton.network/sdks-tools/api-reference/ledger-api) | Party allocate, commands, ACS |
| Splice Validator REST | [Splice APIs](https://docs.canton.network/sdks-tools/api-reference/splice-apis) | Topology onboarding |
| Canton Admin API (gRPC) | [Admin API](https://docs.canton.network/sdks-tools/api-reference/admin-api) | Not used in this lab |

## Docs

- [Canton docs](https://docs.canton.network)
- [Token Standard](https://docs.canton.network/appdev/deep-dives/token-standard)
- [Canton Coin Preapprovals](https://docs.canton.network/appdev/modules/m7-canton-coin-preapprovals.md)
