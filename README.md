# DePIN Coverage Verifier Intelligent Contract

Production-grade GenLayer Intelligent Contract (`GenVM v0.4`) for staked DePIN hardware node uptime verification, geographic telemetry settlement, challenge resolution, and dual-domain native GEN custody conservation.

## GenLayer Studionet v3 Deployment (GenVM v0.4)

- **Network**: GenLayer Studionet (Chain ID: `61999`)
- **RPC Endpoint**: `https://studio.genlayer.com/api`
- **Contract Address**: `0x724D6F91E17c7fb5F6Fd41F1B3225916928beb9a`
- **Studio Explorer**: https://explorer-studio.genlayer.com/address/0x724D6F91E17c7fb5F6Fd41F1B3225916928beb9a
- **Pinned GenVM v0.4 Header**: `# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }`
- **Deploy Transaction**: `0x1e2933c905aacb7e7656730bb099e10d7af04ee4965b730d983da51cfe0e991f`
- **Deployed Source Hash (LF SHA-256)**: `45453c8842cfceb4c1e820469f1341f02fbd2d6328089c3810aa5c99e6c64094` (`34,710 bytes`)
- **Git Release Tag**: `studionet-v3-v04`

## Architecture and Security Guarantees

1. **Two-Phase Operator-Authorized Exit Lock**:
   - `request_node_exit(node_id)` marks `exit_requested = True`, preventing enrollment into any future epoch while keeping staked bond locked.
   - `deregister_depin_node(node_id)` checks `_exit_state(node_id)` (shared with view `get_node_exit_eligibility`) and strictly reverts while any obligated epoch (`OPEN`) or unresolved challenge (`OPEN`) exists.
   - Once obligations settle (`FINALIZED` or `REFUNDED`), the operator reclaims exact remaining bond (`staked_bond_wei`) once and withdraws via `claim_refundable_balance()`.
2. **Strict Window Boundaries and Anti-Staleness Consensus**:
   - Covered epochs enforce objective boundaries `[start_time_ts, end_time_ts]` and `(end_time_ts, verification_deadline_epoch]` derived from `gl.message.raw.get("datetime")`, with no privileged clock backdoors.
   - Late nodes (`registered_at_ts > end_time_ts`) are rejected (`NODE_REGISTERED_AFTER_EPOCH_WINDOW`).
   - `_evaluate_telemetry_nondet` runs strictly at module scope without touching `self.*`, sanitizes untrusted inputs, binds telemetry timestamps strictly to `[start_time_ts, end_time_ts]`, fails closed on missing/short/stale data (`0` reward, `0` slash), quantizes valid uptime onto a 250-bps grid, and enforces `slash == 0` when `observed_uptime_bps >= target_uptime_bps`.
3. **Dual-Domain Custody Separation & Soft-Fail Refunds**:
   - Domain A (`domain_a_vault_balance == domain_a_unallocated_pools + domain_a_reserved_rewards`) isolates sponsor epoch pools from Domain B (`domain_b_custody_balance == active_node_bonds + active_challenge_bonds + total_refundable_balances`).
   - Payable validation errors credit 100% of `gl.message.value` into `refunds[sender]` without trapping user funds.
   - `IEoaRecipient.emit_transfer(value=amount)` executes EOA payouts and restores all balances cleanly on delivery failure.

## Live Multi-Signer Studionet Transactions

- **Sponsor EOA**: `0x154a452b0755EE812014C1405B15D905BA06f9c7`
- **Operator EOA**: `0x4D40676Aeb9498aB178272E20D149114e9FfE96F`

| Step | Method | Sender | Tx Hash | Result |
| :--- | :--- | :--- | :--- | :--- |
| 0 | Deploy (`min_node_bond_wei=1000`) | Sponsor | `0x1e2933c905aacb7e7656730bb099e10d7af04ee4965b730d983da51cfe0e991f` | `FINALIZED` / `MAJORITY_AGREE` |
| 1 | `register_depin_node_payable` | Operator | `0x63e37f24a64b3c0a2cb9c35d79e989e32547044386aed69de52add0d62c23a80` | `FINALIZED` / `MAJORITY_AGREE` |
| 2 | `fund_epoch_reward_pool_payable` | Sponsor | `0x9eedd90e78cd90394113660b38279cb75b519eca64e0160ac4ff6ef710b59026` | `FINALIZED` / `MAJORITY_AGREE` |
| 3 | `enroll_node_in_epoch` | Operator | `0x55da42df25de4a4553e93891849447135ff9d3f01aefbf48fb1f11593bb5c3c0` | `FINALIZED` / `MAJORITY_AGREE` |
| 4 | `request_node_exit` | Operator | `0xf9b7b028c86a4b08b614213cc89e671bcfff99d616291261061720cf012f869a` | `FINALIZED` / `MAJORITY_AGREE` |
| 5 | `deregister_depin_node` (premature block) | Operator | `0xf4c73e8c0a88b24119d601268e0614394be6c59f53bad3fa2b89a9e6df8ae8d1` | `FINALIZED` / `ERROR` (bond kept locked) |
| 6 | `verify_node_telemetry_epoch` | Sponsor | `0xd9dffc51d056a21dbdc7c154acd6deb9c0b1075b722222e95fb3778f5be84ee2` | `FINALIZED` / `MAJORITY_AGREE` |
| 7 | `finalize_epoch` | Sponsor | `0xcec658a77aa4f1c2aca5fb2c0634be751c2fb2e87d449c8e026af5c6dd7e279d` | `FINALIZED` / `MAJORITY_AGREE` |
| 8 | `deregister_depin_node` (post-settle) | Operator | `0x80e00a54ab8decf5436eb6c533d0bd2780894c0dd76c2d44704da5b9127ab3d6` | `FINALIZED` / `MAJORITY_AGREE` |
| 9 | `claim_refundable_balance` (`26000` wei) | Operator | `0xb0b115ed804755a1810333e1a10c9ebcf26a7f86c5a6835e074ef74cc45b2db4` | `FINALIZED` / `MAJORITY_AGREE` |
| 10 | `fund_epoch_reward_pool_payable` (soft-fail) | Sponsor | `0xd3213e0e4600eae4d4d6372f0ea58b635b3d81c39cdae3173f2c5474c97305f9` | `FINALIZED` / `MAJORITY_AGREE` |
| 11 | `claim_refundable_balance` (`45000` wei) | Sponsor | `0x7303d9310bb1867113704dd26371a9d5fd65876c442d8b7fd38fbff280b3fa43` | `FINALIZED` / `MAJORITY_AGREE` |

Final readback from `get_custody_accounting_summary()` verified `native_custody_balance == 0`, `domain_a_residue_wei == 0`, `domain_b_residue_wei == 0`, `residue_wei == 0`, and `invariant_holds == True`. Full evidence: [deployment.md](docs/deployment.md) and [adversarial-review.md](docs/adversarial-review.md).

## Verification Gates

- **GenVM Linter**: `genvm-lint check contracts/depin_coverage_verifier.py` (`Validation passed`, `Methods: 23 (10 view, 13 write)`).
- **Direct Mode Test Suite**: `90` tests in `tests/test_depin_coverage_verifier_direct.py` (`90 passed`).
