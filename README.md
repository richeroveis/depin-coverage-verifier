# DePIN Coverage Verifier Intelligent Contract

Production-grade GenLayer Intelligent Contract (`GenVM v0.4`) for staked DePIN hardware node uptime verification, geographic telemetry settlement, challenge resolution, and dual-domain native GEN custody conservation.

## GenLayer Studionet v4 Deployment (GenVM v0.4)

- **Network**: GenLayer Studionet (Chain ID: `61999`)
- **RPC Endpoint**: `https://studio.genlayer.com/api`
- **Contract Address**: `0xa138E8cd750D7C6EC809082eA15Bbc4dAf5a4244`
- **Studio Explorer**: https://explorer-studio.genlayer.com/address/0xa138E8cd750D7C6EC809082eA15Bbc4dAf5a4244
- **Pinned GenVM v0.4 Header**: `# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }`
- **Deploy Transaction**: `0x5ca421ed731db575746e368c2567158bdf1f46a2cb6c53ad392e8e23d84fe2a7`
- **Deployed Source Hash (LF SHA-256)**: `873f0dd3c141d725bf19601519881872328d1a6ed49625acb760128ec8ba900b` (`36,533 bytes`)
- **Git Release Tag**: `studionet-v4-v04`

## Architecture and Security Guarantees

1. **Fail-Closed Field Completeness (`uptime_bps`, Identity, Timestamps)**:
   - `_evaluate_telemetry_nondet` verifies that `telemetry_timestamp_epoch` / `timestamp`, `node_hardware_id`, `region_code`, and `uptime_bps` are explicitly present and strictly typed.
   - Omitted, `null`, empty string, boolean, float, non-integer, or out-of-range (`< 0` or `> 10000`) `uptime_bps` values fail closed as `EVIDENCE_UNAVAILABLE_FAIL_CLOSED` before any verdict or slash is computed (`0` reward, `0` slash, bond and epoch pool unchanged).
   - Explicitly provided numeric `"uptime_bps": 0` evaluates normally on the 250-bps discrete grid.
2. **Two-Phase Operator-Authorized Exit Lock**:
   - `request_node_exit(node_id)` marks `exit_requested = True`, preventing enrollment into any future epoch while keeping staked bond locked.
   - `deregister_depin_node(node_id)` shares `_exit_state(node_id)` with `get_node_exit_eligibility(node_id)` and strictly reverts while any obligated epoch (`OPEN`) or unresolved challenge (`OPEN`) remains.
   - Once obligations settle (`FINALIZED` or `REFUNDED`), the operator reclaims exact remaining `staked_bond_wei` once via `claim_refundable_balance()`.
3. **Strict Window Boundaries & Zero-Backdoor Determinism**:
   - Epoch `[start_time_ts, end_time_ts]` and verification `(end_time_ts, verification_deadline_epoch]` windows derive from `gl.message.raw.get("datetime")`, with late nodes rejected via `NODE_REGISTERED_AFTER_EPOCH_WINDOW`.
   - Zero `advance_clock` or `_deterministic` bypasses; compliant nodes (`observed_uptime_bps >= target_uptime_bps`) always incur `0` wei slash.
4. **Dual-Domain Custody Separation & Soft-Fail Refunds**:
   - Domain A (`domain_a_vault_balance == domain_a_unallocated_pools + domain_a_reserved_rewards`) isolates sponsor epoch pools from Domain B (`domain_b_custody_balance == active_node_bonds + active_challenge_bonds + total_refundable_balances`).
   - Payable validation errors credit 100% of `gl.message.value` into `refunds[sender]` without trapping user funds.
   - `IEoaRecipient.emit_transfer(value=amount)` executes EOA payouts and restores all balances cleanly on delivery failure.

## Live Multi-Signer Studionet Transactions

- **Sponsor EOA**: `0x154a452b0755EE812014C1405B15D905BA06f9c7`
- **Operator EOA**: `0x0d63C18A3269148402381c2B57E929907BdE418A`

| Step | Method | Sender | Tx Hash | Result |
| :--- | :--- | :--- | :--- | :--- |
| 0 | Deploy (`min_node_bond_wei=1000`) | Sponsor | `0x5ca421ed731db575746e368c2567158bdf1f46a2cb6c53ad392e8e23d84fe2a7` | `FINALIZED` / `MAJORITY_AGREE` |
| 1 | `register_depin_node_payable` | Operator | `0xfa9bad4cfe9e2b9816a7a9307b59255e07257b256ae685360216e3af103f5427` | `FINALIZED` / `MAJORITY_AGREE` |
| 2 | `fund_epoch_reward_pool_payable` | Sponsor | `0xf989d7788bc20eb10cad2504018a35fecefa74829c772b9b52a2e4aa8e2b4465` | `FINALIZED` / `MAJORITY_AGREE` |
| 3 | `enroll_node_in_epoch` | Operator | `0xce983fd5f0c8d65ab88a95f01517b9561970cc935bcd035c9370ee006007d45c` | `FINALIZED` / `MAJORITY_AGREE` |
| 4 | `request_node_exit` | Operator | `0x0e0bb34fa3aed9c093cce86b820dc60ff5feefbaa984c82407c2bc476d4bed25` | `FINALIZED` / `MAJORITY_AGREE` |
| 5 | `deregister_depin_node` (premature block) | Operator | `0xcbf2c6f4b9f0c3dc4206b0e8810b2fc3a240ba38521f186553caf4a218d031a7` | `FINALIZED` / `ERROR` (bond kept locked) |
| 6 | `verify_node_telemetry_epoch` | Sponsor | `0x649bf35827186381322daad495d651050d17db0f00e34b14a161a45454a6108d` | `FINALIZED` / `MAJORITY_AGREE` |
| 7 | `finalize_epoch` | Sponsor | `0x5ce759d535c911e8a8afed3cb1fe7ece5df047d4d854361cbaf1ab55b56f6a2c` | `FINALIZED` / `MAJORITY_AGREE` |
| 8 | `deregister_depin_node` (post-settle) | Operator | `0x5c14518a15573e1a838d956fe8cc36fb4578cf0c3f7366ba68ae56c095734523` | `FINALIZED` / `MAJORITY_AGREE` |
| 9 | `claim_refundable_balance` (`26000` wei) | Operator | `0x729a09d27990edb685d4f160e1ed668754541eef243ed296d5ffcb87d10d3dcb` | `FINALIZED` / `MAJORITY_AGREE` |
| 10 | `fund_epoch_reward_pool_payable` (soft-fail) | Sponsor | `0xff5907e55a5857989a5f32f2d52e2489cc733bd462c05e2e93d4220ae5ee0af1` | `FINALIZED` / `MAJORITY_AGREE` |
| 11 | `claim_refundable_balance` (`45000` wei) | Sponsor | `0xcd8a8d0af0473604b9d7e954ab9b3b19f85919421bc933d736e92dcee1183017` | `FINALIZED` / `MAJORITY_AGREE` |

Final readback from `get_custody_accounting_summary()` verified `native_custody_balance == 0`, `domain_a_residue_wei == 0`, `domain_b_residue_wei == 0`, `residue_wei == 0`, and `invariant_holds == True`. Full evidence: [deployment.md](docs/deployment.md) and [adversarial-review.md](docs/adversarial-review.md).

## Verification Gates

- **GenVM Linter**: `genvm-lint check contracts/depin_coverage_verifier.py` (`Validation passed`, `Methods: 23 (10 view, 13 write)`).
- **Direct Mode Test Suite**: `107` test executions in `tests/test_depin_coverage_verifier_direct.py` (`107 passed` across unit & parametrized direct-mode suites; live validator agreement verified via Studionet transactions).
