# Adversarial Security Review: DePIN Coverage Verifier (v2)

## 1. State Machine Table

The contract manages epoch reward pools, staked DePIN hardware node lifecycles, and verification settlement records across three non-overlapping epoch phases: Coverage Window `[start_time_ts, end_time_ts]`, Defined Verification Period `(end_time_ts, verification_deadline_ts]`, and Sponsor Refund Window `(verification_deadline_ts, +inf)`.

| Status / Entity | Permitted Caller | Method | Next Status | Financial Impact |
| :--- | :--- | :--- | :--- | :--- |
| Any | Any Sponsor / Funder | `fund_epoch_reward_pool_payable` | Epoch `OPEN` (or soft-fail credit) | Pool credited by `msg.value` if valid; duplicate or out-of-bounds duration/window credited 100% to `refundable_balances[caller]`. |
| Any | Node Operator | `register_depin_node_payable` | Node `ACTIVE` (or soft-fail credit) | Node bond locked (`min_node_bond_wei`); excess or invalid parameters credited to `refundable_balances[caller]`. |
| Epoch `OPEN` (`now <= end_time_ts`) | Node Operator | `enroll_node_in_epoch` | Node locked to `epoch_id` | Prevents node exit until epoch obligation settles, finalizes, or refunds. Rejects nodes registered after `end_time_ts`. |
| Epoch `OPEN` (`end_time_ts <= now <= verification_deadline_ts`) | Any Caller (Keeper/Sponsor/Operator) | `verify_node_telemetry_epoch` | Record settled; node unlocked | Rejects late nodes (`NODE_REGISTERED_AFTER_EPOCH_WINDOW`), rejects stale/out-of-window telemetry (`STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED`), settles reward or slash with 0-wei drift. |
| Epoch `OPEN` (all enrolled settled or `now > verification_deadline_ts`) | Any Caller | `finalize_epoch` | Epoch `FINALIZED` (terminal) | Unallocated pool credited to `refundable_balances[sponsor]`; locks out all future verification/slashing. |
| Epoch `OPEN` (`now > verification_deadline_ts`) | Original Sponsor | `claim_expired_epoch_refund` | Epoch `REFUNDED` (terminal) | 100% remaining unallocated pool credited to `refundable_balances[sponsor]`; locks out all future verification/slashing. |
| Node `ACTIVE` (no `OPEN` unsettled obligation) | Node Operator | `deregister_depin_node` | Node `EXITED` (terminal) | Exact-once release of remaining `staked_bond_wei` into `refundable_balances[operator]`; accumulates via `+=`. |
| Any with balance > 0 | Entitled Account | `withdraw_refundable_balance` | Balance = 0 | Native GEN sent via `IEoaRecipient.emit_transfer`; balance restored intact if external call fails. |

## 2. Liveness and Stuck Fund Analysis

For every state in which native GEN is held in contract custody, deterministic unlock pathways exist:

1. **Sponsor Reward Pools**:
   - During `[end_time_ts, verification_deadline_ts]`, keepers/operators verify telemetry and settle rewards.
   - Once all enrolled nodes are settled or `now > verification_deadline_ts`, `finalize_epoch(epoch_id)` returns any unallocated remainder to `refundable_balances[sponsor]`.
   - Strictly after `verification_deadline_ts` (`now > verification_deadline_ts`), `claim_expired_epoch_refund(epoch_id)` returns 100% of remaining pool funds to `refundable_balances[sponsor]` and marks the epoch `REFUNDED`.
2. **Operator Staked Bonds**:
   - Nodes enrolled in an `OPEN` epoch cannot exit until their verification obligation settles or the epoch transitions to `FINALIZED` or `REFUNDED`.
   - Once obligations clear, the operator calls `deregister_depin_node(node_id)` to release 100% of remaining `staked_bond_wei` (after any settled slashes) into `refundable_balances[operator]`.
   - Exiting an already-exited node strictly reverts, guaranteeing exact-once bond release.
3. **Refundable Balances**:
   - Entitled accounts withdraw via `withdraw_refundable_balance()` using `@gl.evm.contract_interface` `IEoaRecipient.emit_transfer`.
   - If the external transfer fails, `refundable_balances[sender]`, `total_refundable_balances`, and `native_custody_balance` are restored atomically.

## 3. Race Conditions Between Competing Transitions

1. **Verification vs Sponsor Refund Boundary**:
   - `verify_node_telemetry_epoch`: Permitted only when `epoch.status == "OPEN"` and `end_time_ts <= now <= verification_deadline_ts`.
   - `claim_expired_epoch_refund`: Permitted only when `epoch.status == "OPEN"` and `now > verification_deadline_ts`.
   - The defined verification period creates a strictly non-overlapping window before refunds open.
   - Once `claim_expired_epoch_refund` or `finalize_epoch` executes, `epoch.status` becomes terminal (`REFUNDED` or `FINALIZED`), causing any subsequent verification or slashing attempt to revert cleanly.
2. **Late-Node Registration vs Epoch Verification**:
   - `register_depin_node_payable` records `registered_at_ts = now_ts`.
   - Both `enroll_node_in_epoch` and `verify_node_telemetry_epoch` strictly revert with `NODE_REGISTERED_AFTER_EPOCH_WINDOW` if `node.registered_at_ts > epoch.end_time_ts`.
3. **Epoch-Bound Telemetry & Anti-Staleness**:
   - Inside `gl.nondet`, validators extract `telemetry_timestamp_epoch` (`telemetry_timestamp_epoch` or `timestamp`) directly from the fetched payload without defaulting missing timestamps.
   - Any missing, unparseable, stale (`< start_time_ts`), out-of-window (`> end_time_ts`), or future-forged (`> now_ts + 300`) timestamp fails closed as `STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED` with 0 reward and 0 slash.

## 4. Accounting Invariants

The contract enforces the exact native GEN conservation invariant:
```
native_custody_balance == active_node_bonds + sponsor_reward_pool + total_refundable_balances
```
- `residue_wei == 0` holds across every transition (funding, registration, surplus refund, verification reward, bond slash, epoch finalization, epoch refund, operator exit, and EOA withdrawal).

## 5. Review Findings

| ID | Category | Description | Status | Verification Reference |
| :--- | :--- | :--- | :--- | :--- |
| SEC-01 | Accounting | Custody invariant and 0-wei residue hold across all transitions | FIXED | `test_accounting_invariant_all_flows`, `test_zero_wei_stranded_residue` |
| SEC-02 | Liveness | Operator-authorized exit releases remaining bond once obligations clear | FIXED | `test_exit_after_settlement_with_partial_slash_recovers_remaining_bond`, `test_exit_after_epoch_refunded_recovers_100_percent_bond` |
| SEC-03 | Race Condition | Non-overlapping verification window before sponsor refunds; terminal lock blocks post-refund slashing | FIXED | `test_verification_vs_refund_boundary_strict_separation`, `test_post_refund_prohibits_verification_and_slashing` |
| SEC-04 | Temporal Guard | Nodes registered after covered epoch window strictly rejected | FIXED | `test_late_node_registered_after_epoch_end_rejected_from_enroll_and_verify` |
| SEC-05 | Consensus | Telemetry bound to covered epoch window; stale/missing/out-of-window fails closed with 0 slash | FIXED | `test_telemetry_stale_before_epoch_start_fails_closed`, `test_telemetry_after_epoch_end_out_of_window_fails_closed`, `test_telemetry_missing_timestamp_fails_closed` |
| SEC-06 | Consensus | Discrete 250-bps grid eliminates validator float divergence | FIXED | `test_quantization_discrete_increments` |
| SEC-07 | Safety | Zero-slash invariant when observed >= target | FIXED | `test_zero_slash_when_observed_equals_target`, `test_zero_slash_at_100_percent_uptime` |
| SEC-08 | Reentrancy | Pull-payment with failed transfer recovery | FIXED | `test_withdraw_failure_restores_refundable_balance` |
| SEC-09 | Soft-Fail | Non-trapping payable methods credit caller refunds | FIXED | `test_fund_epoch_duplicate_soft_fail`, `test_register_node_insufficient_bond_soft_fail` |
