# Adversarial Security Review: DePIN Coverage Verifier (GenVM v0.4)

## 1. Scope and Remediation Summary

This review audits `DePINCoverageVerifier` (`contracts/depin_coverage_verifier.py`) deployed on GenLayer Studionet (`0xa138E8cd750D7C6EC809082eA15Bbc4dAf5a4244`) under the GenVM v0.4 SDK (`py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`).

All Steward defect categories are remediated with deterministic custody conservation:
1. **Strict Missing-Field Fail-Closed Evidence Parsing**: `_evaluate_telemetry_nondet` requires explicit presence and valid types for every required field (`timestamp` / `telemetry_timestamp_epoch` as non-bool int, `node_hardware_id` and `region_code` as non-empty strings after sanitization, and `uptime_bps` as explicit non-bool int in `[0, 10000]`). Omitting `uptime_bps`, passing `null`, `""`, booleans, floats, strings, or out-of-range values fails closed as `EVIDENCE_UNAVAILABLE_FAIL_CLOSED` before `_compute_node_state` executes (`0` reward, `0` slash, `0` bond deduction). Explicit numeric `"uptime_bps": 0` evaluates normally as verified `0` bps. `_safe_verdict` additionally rejects any consensus verdict dictionary missing a required field or containing `None`.
2. **Two-Phase Operator-Authorized Exit Lock**: `request_node_exit` prevents enrollment into future epochs while locking `bond_wei` until every obligated epoch and open challenge reaches a terminal state; `deregister_depin_node` shares `_exit_state` with `get_node_exit_eligibility` and releases remaining bond once.
3. **Strict Window Boundaries and Late-Node Rejection**: Epoch `[start_ts, end_ts]` and verification `(end_ts, dl_ts]` boundaries derive strictly from `gl.message.raw.get("datetime")` with no `advance_clock` or `_deterministic` backdoors; late nodes (`registered_at_ts > end_ts` or `now_ts > end_ts`) revert with `NODE_REGISTERED_AFTER_EPOCH_WINDOW`.
4. **Domain A / Domain B Custody Separation and Soft-Fail Refunds**: Coverage reward vault balances (`domain_a_vault_balance`) and native GEN collateral/refundable balances (`domain_b_custody_balance`) obey exact zero-residue equations; payable rejections credit 100% of `gl.message.value` to `refunds[sender]`; `IEoaRecipient.emit_transfer` failure restores balances cleanly.

## 2. State Machine Table

| Entity / Current State | Permitted Caller | Method | Next State | Custody and Obligation Effect |
| :--- | :--- | :--- | :--- | :--- |
| Any | Any Sponsor | `fund_epoch_reward_pool_payable` | Epoch `OPEN` (or soft-fail credit) | Valid value enters Domain A (`pool_a_wei`); invalid/duplicate credited 100% to `refunds[sender]` in Domain B. |
| Any | Node Operator | `register_depin_node_payable` | Node `ACTIVE` (or soft-fail credit) | `min_bond` locked in `node_bonds_wei`; excess or invalid input credited 100% to `refunds[sender]`. |
| Node `ACTIVE`, Epoch `OPEN` (`now <= end_ts`, `reg_ts <= end_ts`) | Node Operator (`not exit_req`) | `enroll_node_in_epoch` | Node enrolled and obligated | Appends epoch obligation; blocks `deregister_depin_node` until epoch leaves `OPEN`. |
| Node enrolled, Epoch `OPEN` (`end_ts < now <= dl_ts`) | Any Caller | `verify_node_telemetry_epoch` | Verification record stored | Fails closed (`0` reward, `0` slash) if fetch fails, timestamp stale, or `uptime_bps`/`hardware_id`/`region` missing/invalid; otherwise reserves reward or slashes into `pool_a_wei`. |
| Record exists, Epoch `OPEN` (`now <= dl_ts`) | Any Challenger | `challenge_verification_payable` | Challenge `OPEN` (or soft-fail credit) | Locks `min_ch_bond` in `chall_bonds_wei`; increments `open_challenge_count`. |
| Challenge `OPEN` | Any Caller | `resolve_challenge` | Challenge `UPHELD` or `REJECTED` | Upheld claws back `pending_reward` to pool and refunds challenger; rejected forfeits challenger bond to `pool_a_wei`. |
| Epoch `OPEN` (all settled or `now > dl_ts`, no pending challenge lock) | Any Caller | `finalize_epoch` | Epoch `FINALIZED` (terminal) | Releases reserved rewards and refunds unallocated pool; expires overdue challenges back to challengers; unlocks operator exit. |
| Epoch `OPEN` (`now > dl_ts`, no pending challenge lock) | Original Sponsor | `claim_expired_epoch_refund` | Epoch `REFUNDED` (terminal) | Settles/clears obligations, moves remaining `pool_wei` to `refunds[sponsor]`, unlocks operator exit, permanently blocks future verify/slash. |
| Node `ACTIVE` | Node Operator | `request_node_exit` | `exit_req = True` | Blocks enrollment in new epochs while keeping `bond_wei` locked until obligations clear. |
| Node `ACTIVE`, 0 open obligated epochs, 0 open challenges | Node Operator | `deregister_depin_node` | Node `EXITED` (terminal) | Moves exact remaining `bond_wei` to `refunds[operator]`; subsequent exit reverts. |
| `refunds[caller] > 0` | Entitled Account | `claim_refundable_balance` / `withdraw_refund` / `withdraw_refundable_balance` | `refunds[caller] = 0` | Transfers native GEN via `IEoaRecipient.emit_transfer(value=amt)`; restores all Domain B balances on failure. |

## 3. Liveness and Stuck Fund Analysis

Every wei held in custody has a bounded unlock path without privileged admin sweeps:
- **Epoch Reward Pools (Domain A)**: If nodes are verified, `finalize_epoch` releases earned rewards to operators and unallocated remainder to the sponsor. If verifications never occur before `dl_ts`, `claim_expired_epoch_refund` lets the sponsor reclaim 100% of remaining funds once `now_ts > dl_ts` (and after `ch_dl_ts` if a challenge was unresolved).
- **Operator Staked Bonds (Domain B)**: Operators cannot become trapped by unverified epochs because after `dl_ts` any caller can invoke `finalize_epoch(epoch_id)` to transition the epoch out of `OPEN` and clear node obligations, enabling `deregister_depin_node(node_id)`.
- **Challenge Bonds (Domain B)**: Resolved challenges either refund challenger bond (`UPHELD`) or transfer it to `pool_a_wei` (`REJECTED`). Unresolved challenges at epoch finalization/expiry are marked `EXPIRED_REFUNDED` and returned 100% to `ch.challenger`.
- **Refundable Balances (Domain B)**: Withdrawable at any time via `claim_refundable_balance()` with full rollback if external transfer reverts.

## 4. Accounting Invariants

Both domains and total contract custody satisfy:
- `domain_a_vault_balance == domain_a_unallocated_pools + domain_a_reserved_rewards` (`domain_a_residue_wei == 0`)
- `domain_b_custody_balance == active_node_bonds + active_challenge_bonds + total_refundable_balances` (`domain_b_residue_wei == 0`)
- `native_custody_balance == domain_a_vault_balance + domain_b_custody_balance` (`residue_wei == 0`)

## 5. Input Validation and Consensus Safety

- **Constructor**: Requires `min_node_bond_wei > 0`.
- **Time Windows**: Epoch duration clamped to `[60, 2592000]` seconds; verification window clamped to `[600, 604800]` seconds; future telemetry timestamp drift capped at `300` seconds.
- **Endpoints & Strings**: Telemetry URL must start with `https://` (`<= 256` chars); `hardware_id` and `region_code` are sanitized (rejecting `<`, `>`, `{`, `}`, `</`, control characters); telemetry text truncated to `6000` characters before parsing.
- **Strict Field Completeness**: Missing/null/`bool`/non-int `uptime_bps` (or `< 0` / `> 10000`) and missing/null/empty `node_hardware_id` or `region_code` fail closed before verdict computation with `EVIDENCE_UNAVAILABLE_FAIL_CLOSED`. Direct-mode tests execute the leader evaluation path; multi-validator agreement is proven separately by live Studionet consensus transactions (`MAJORITY_AGREE`).

## 6. Review Findings

All items verified via `107` passing direct-mode `pytest` tests and live Studionet multi-signer transactions. Zero open findings remain.

| ID | Category | Finding / Requirement | Status | Verification Evidence |
| :--- | :--- | :--- | :--- | :--- |
| SEC-01 | Missing Field Fail-Closed | Omitted, null, empty, bool, string, float, or out-of-range `uptime_bps` fails closed with `EVIDENCE_UNAVAILABLE_FAIL_CLOSED` and 0% slash | FIXED | `test_steward_missing_uptime_bps_fails_closed_no_slash`, `test_steward_null_empty_bool_nonint_uptime_fails_closed` |
| SEC-02 | Explicit Zero Uptime | Explicitly present numeric `"uptime_bps": 0` still evaluates cleanly as verified `0` bps | FIXED | `test_steward_control_explicit_zero_uptime_verifies_and_slashes` |
| SEC-03 | Identity Field Absence | Missing/null/empty `node_hardware_id` or `region_code` fails closed instead of coercing to spoof slash | FIXED | `test_missing_or_null_hardware_or_region_fails_closed_no_spoof_slash` |
| SEC-04 | Verdict Dict Guard | Consensus verdict dictionary missing any required key or holding `None` fails closed via `_safe_verdict` | FIXED | `test_missing_verdict_key_from_consensus_fails_closed` |
| SEC-05 | Exit Lock & Auth | Two-phase operator-authorized exit blocks premature withdrawal while epoch or challenge is `OPEN` and rejects non-operators | FIXED | `test_deregister_blocked_while_epoch_open`, `test_deregister_blocked_while_challenge_open`, live tx `0xcbf2c6f4b9f0c3dc4206b0e8810b2fc3a240ba38521f186553caf4a218d031a7` |
| SEC-06 | Bond Recovery | Post-settlement / post-refund exit releases exact remaining `bond_wei` once and reverts on repeat exit | FIXED | `test_deregister_after_finalize_releases_exact_remaining_bond`, `test_second_exit_reverts` |
| SEC-07 | Window Guard & Refund Boundary | Late nodes rejected; sponsor refund blocked before `verification_deadline_epoch`; verify/slash blocked once terminal | FIXED | `test_late_node_registration_rejected_from_enroll`, `test_sponsor_refund_blocked_before_deadline`, `test_verify_reverts_after_epoch_refunded` |
| SEC-08 | Domain Split & Payable Refunds | Strict Domain A / B 0-wei residue conservation; invalid payables never trap value; transfer failure restores claims | FIXED | `test_domain_a_domain_b_separation_invariant`, `test_register_node_soft_fail_credits_full_value`, `test_withdraw_transfer_failure_preserves_balance`, live `invariant_holds == True` |
