# Adversarial Security Review: DePIN Coverage Verifier (GenVM v0.4)

## 1. Scope and Remediation Summary

This review audits `DePINCoverageVerifier` (`contracts/depin_coverage_verifier.py`) deployed on GenLayer Studionet (`0x724D6F91E17c7fb5F6Fd41F1B3225916928beb9a`) under the GenVM v0.4 SDK (`py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`).

All four Steward defect categories are remediated with deterministic custody conservation:
1. **Two-Phase Operator-Authorized Exit Lock**: `request_node_exit` prevents enrollment into future epochs while locking `bond_wei` until every obligated epoch and open challenge reaches a terminal state; `deregister_depin_node` shares `_exit_state` with `get_node_exit_eligibility` and releases remaining bond once.
2. **Strict Window Boundaries and Late-Node Rejection**: Epoch `[start_ts, end_ts]` and verification `(end_ts, dl_ts]` boundaries derive strictly from `gl.message.raw.get("datetime")` with no `advance_clock` or `_deterministic` backdoors; late nodes (`registered_at_ts > end_ts` or `now_ts > end_ts`) revert with `NODE_REGISTERED_AFTER_EPOCH_WINDOW`.
3. **Domain A / Domain B Custody Separation and Soft-Fail Refunds**: Coverage reward vault balances (`domain_a_vault_balance`) and native GEN collateral/refundable balances (`domain_b_custody_balance`) obey exact zero-residue equations; payable rejections credit 100% of `gl.message.value` to `refunds[sender]`; `IEoaRecipient.emit_transfer` failure restores balances cleanly.
4. **Consensus-Bound Fail-Closed Telemetry Evaluation**: `_evaluate_telemetry_nondet` runs strictly at module scope with zero `self.*` reads inside `gl.nondet`, sanitizes untrusted text, fails closed (`EVIDENCE_UNAVAILABLE_FAIL_CLOSED` or `STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED`) without slashing or paying rewards when evidence is missing/short/stale, quantizes onto a 250-bps discrete grid, and preserves zero slash whenever `observed_uptime_bps >= target_uptime_bps`.

## 2. State Machine Table

| Entity / Current State | Permitted Caller | Method | Next State | Custody and Obligation Effect |
| :--- | :--- | :--- | :--- | :--- |
| Any | Any Sponsor | `fund_epoch_reward_pool_payable` | Epoch `OPEN` (or soft-fail credit) | Valid value enters Domain A (`pool_a_wei`); invalid/duplicate credited 100% to `refunds[sender]` in Domain B. |
| Any | Node Operator | `register_depin_node_payable` | Node `ACTIVE` (or soft-fail credit) | `min_bond` locked in `node_bonds_wei`; excess or invalid input credited 100% to `refunds[sender]`. |
| Node `ACTIVE`, Epoch `OPEN` (`now <= end_ts`, `reg_ts <= end_ts`) | Node Operator (`not exit_req`) | `enroll_node_in_epoch` | Node enrolled and obligated | Appends epoch obligation; blocks `deregister_depin_node` until epoch leaves `OPEN`. |
| Node enrolled, Epoch `OPEN` (`end_ts < now <= dl_ts`) | Any Caller | `verify_node_telemetry_epoch` | Verification record stored | Moves earned reward from `pool_a_wei` to `res_a_wei`, or slashes non-compliant bond into `pool_a_wei`; 0 slash on fail-closed/stale/compliant. |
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
- **Refundable Balances (Domain B)**: Withdrawable at any time via `claim_refundable_balance()` with full rollback if the external `emit_transfer` reverts.

## 4. Accounting Invariants

Both domains and total contract custody satisfy:
- `domain_a_vault_balance == domain_a_unallocated_pools + domain_a_reserved_rewards` (`domain_a_residue_wei == 0`)
- `domain_b_custody_balance == active_node_bonds + active_challenge_bonds + total_refundable_balances` (`domain_b_residue_wei == 0`)
- `native_custody_balance == domain_a_vault_balance + domain_b_custody_balance` (`residue_wei == 0`)

No native GEN transfer bypasses custody updates, and no balance is ever cleared without an equal debit/credit transfer or verified `IEoaRecipient.emit_transfer`.

## 5. Input Validation and Consensus Safety

- **Constructor**: Requires `min_node_bond_wei > 0`.
- **Time Windows**: Epoch duration clamped to `[60, 2592000]` seconds; verification window clamped to `[600, 604800]` seconds; future telemetry timestamp drift capped at `300` seconds.
- **Endpoints & Strings**: Telemetry URL must start with `https://` (`<= 256` chars); `hardware_id` and `region_code` are sanitized (rejecting `<`, `>`, `{`, `}`, `</`, control characters); telemetry text truncated to `6000` characters before parsing.
- **Grid & Consensus**: `target_uptime_bps` must be a multiple of `250` in `[250, 10000]`. `_evaluate_telemetry_nondet` computes `quantized_uptime_bps`, `verdict_band`, `reward_wei`, and `slash_wei` deterministically from quantized telemetry, and `gl.eq_principle.prompt_comparative` enforces exact consensus.

## 6. Review Findings

All items verified via 90 direct-mode `pytest` tests and live Studionet multi-signer transactions. Zero open findings remain.

| ID | Category | Finding / Requirement | Status | Verification Evidence |
| :--- | :--- | :--- | :--- | :--- |
| SEC-01 | Exit Lock | Two-phase operator-authorized exit blocks premature withdrawal while epoch is `OPEN` or challenge is `OPEN` | FIXED | `test_deregister_blocked_while_epoch_open`, `test_deregister_blocked_while_challenge_open`, live tx `0xf4c73e8c0a88b24119d601268e0614394be6c59f53bad3fa2b89a9e6df8ae8d1` |
| SEC-02 | Exit Auth | Non-operator callers (including deployer/sponsor) cannot request or complete exit | FIXED | `test_non_operator_cannot_request_exit`, `test_non_operator_cannot_deregister` |
| SEC-03 | Bond Recovery | Post-settlement / post-refund exit releases exact remaining `bond_wei` once and reverts on repeat exit | FIXED | `test_deregister_after_finalize_releases_exact_remaining_bond`, `test_second_exit_reverts` |
| SEC-04 | Window Guard | Nodes registered or enrolling after `end_time_ts` strictly rejected (`NODE_REGISTERED_AFTER_EPOCH_WINDOW`) | FIXED | `test_late_node_registration_rejected_from_enroll`, `test_late_node_rejected_inside_verify` |
| SEC-05 | Stale Data | Missing, stale (`< start_ts`), future-forged, or mismatched-epoch telemetry fails closed (`0` reward, `0` slash) | FIXED | `test_stale_telemetry_fails_closed`, `test_future_forged_telemetry_fails_closed`, `test_wrong_epoch_id_telemetry_fails_closed` |
| SEC-06 | Refund Boundary | Sponsor refund blocked during `[start_ts, dl_ts]`; verify and slash strictly revert after `FINALIZED` / `REFUNDED` | FIXED | `test_sponsor_refund_blocked_before_deadline`, `test_verify_reverts_after_epoch_refunded`, `test_verify_reverts_after_epoch_finalized` |
| SEC-07 | Domain Split | Strict Domain A vs Domain B accounting separation with `0-wei` residue across all transitions | FIXED | `test_domain_a_domain_b_separation_invariant`, `test_full_zero_residue_settlement_lifecycle`, live `invariant_holds == True` |
| SEC-08 | Payable Soft-Fail | Invalid/insufficient/duplicate payable inputs never trap value; failed `IEoaRecipient` delivery restores claim | FIXED | `test_register_node_soft_fail_credits_full_value`, `test_withdraw_transfer_failure_preserves_balance` |
| SEC-09 | Challenge Routing | Challenge bonds routed 100% (`UPHELD` refund, `REJECTED` forfeited to pool, expiry refunded) | FIXED | `test_challenge_upheld_claws_back_reward_and_refunds_challenger`, `test_challenge_rejected_forfeits_to_pool` |
| SEC-10 | Nondet Safety | Zero `self.*` reads inside `_evaluate_telemetry_nondet`; untrusted text sanitized cleanly | FIXED | `test_no_self_access_inside_nondet_helper`, `test_sanitizer_strips_markup_and_control_chars_and_truncates` |
