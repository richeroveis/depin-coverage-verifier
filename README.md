# DePIN Coverage Verifier Intelligent Contract

Production-grade GenLayer Intelligent Contract implementing staked DePIN hardware node uptime and geographic telemetry verification with multi-validator consensus settlement on GenLayer Studionet.

---

## Architecture and Core Design

The contract manages the lifecycle of decentralized physical infrastructure network (DePIN) nodes, epoch-based reward pools, and epoch-bound telemetry validation across three strictly non-overlapping time phases:
1. **Covered Epoch Window** `[start_time_ts, end_time_ts]`: Nodes register and enroll up to `end_time_ts`.
2. **Defined Verification Period** `(end_time_ts, verification_deadline_ts]`: Keepers/operators submit telemetry verifications; sponsor refunds are blocked.
3. **Sponsor Refund Window** `(verification_deadline_ts, +inf)`: Unallocated sponsor funds can be reclaimed (`REFUNDED`), permanently locking out further verification or slashing.

### 1. Discrete 250-bps Grid Consensus
- Raw observed telemetry uptimes are mapped onto a discrete 250-bps grid (41 discrete states between 0 and 10,000 bps).
- Payout amounts, slashing penalties, and coverage bands are deterministically derived from the quantized grid state.
- Live validator consensus in `gl.eq_principle.prompt_comparative` enforces exact agreement on `source_fetch_ok`, `telemetry_timestamp_epoch`, `telemetry_in_epoch_window`, `observed_uptime_bps`, `coverage_band`, `reward_wei`, and `slash_wei`.

### 2. Epoch-Bound Telemetry and Fail-Closed Processing
- Validators retrieve public HTTPS telemetry endpoints via `gl.nondet.web.render`.
- Telemetry records must provide an explicit `telemetry_timestamp_epoch` (or `timestamp`) inside `[start_time_ts, end_time_ts]` and within `now_ts + 300s`.
- Missing, unparseable, stale, or out-of-window telemetry fails closed as `STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED` (0 reward, 0 slash).
- Nodes registered after `epoch.end_time_ts` are strictly rejected (`NODE_REGISTERED_AFTER_EPOCH_WINDOW`).

### 3. Operator-Authorized Exit and Bond Recovery
- Operators exit via `deregister_depin_node(node_id)` once active `OPEN` epoch obligations have settled, finalized, or refunded.
- Remaining `staked_bond_wei` (net of any settled slashes) is released exact-once into `refundable_balances[operator]` (accumulating via `+=`) and withdrawn to the operator EOA via `withdraw_refundable_balance()`.

### 4. Strict Native GEN Custody Conservation
- Native GEN custody balance strictly equals:
  `native_custody_balance == active_node_bonds + sponsor_reward_pool + total_refundable_balances`
- 0-wei stranded residue is maintained across all contract transitions.

---

## On-Chain Deployment Proof (Studionet v2)

- **Network**: GenLayer Studionet (Chain ID: `61999`)
- **RPC URL**: `https://studio.genlayer.com/api`
- **Contract Address**: `0x812d8E549418401d64DBab70Bb1ae110D6CFf235`
- **Deploy Transaction**: `0x0da1289d82563c18e1c74710d8962dca4887283a553e22718168691b6efef484`
- **Source Code Hash (LF SHA-256)**: `9bc56ea0c9c402155988baabb2691a78040c9d7c7f1c9024bfe295760834bca5`
- **Git Release Tag**: `studionet-v2`

### Multi-Signer Accounts
- **Sponsor / Deployer EOA**: `0x154a452b0755EE812014C1405B15D905BA06f9c7`
- **Operator EOA**: `0x90F8bf6A479f320ead074411a4B0e7944Ea8c9C1`

### Live Finalized Transactions (v2)

| Stage | Transaction Hash | Result |
| :--- | :--- | :--- |
| Deploy v2 | `0x0da1289d82563c18e1c74710d8962dca4887283a553e22718168691b6efef484` | `MAJORITY_AGREE` |
| Fund Epoch 4 (300s window + 300s verification) | `0x7dcfe3411879e211399a52767148f3fc6f389ec1b6ca056219a2a397a1a9851c` | `MAJORITY_AGREE` |
| Register `node-v2-004` | `0x924d055c339a7fdb982351fb8fbf83957501f6092032e08a8419631e5d83bb3a` | `MAJORITY_AGREE` |
| Enroll `node-v2-004` in Epoch 4 | `0x86d4e55ac6bec01c5179fbfe1c31e9555ef19c7d8369da190dcea90d2769035f` | `MAJORITY_AGREE` |
| Live Validator Consensus Verification (`node-v2-004:4`) | `0x1c8e0aa96d022f4125e8c779c1d53a76121d86630d0c1557d078bbbb81d37171` | `MAJORITY_AGREE` |
| Finalize Epoch 4 (`FINALIZED`) | `0xdad2822181d85d20dc0c0c069851be50c22ed3346596f367ed7d41c5ef236275` | `MAJORITY_AGREE` |
| Operator Exit `node-v2-004` (`EXITED`) | `0xe0dd7c09ec88c72b62f1c640086cbfdae639ffe92e29eb380ffb5243ae3131d8` | `MAJORITY_AGREE` |
| Sponsor Refund Expired Epoch 2 (`REFUNDED`) | `0x35ceb18468fd2314affd35b52f114a4f2d4c0a784f33fc12b06bb1bb1c5b3cb0` | `MAJORITY_AGREE` |
| Operator Exit `node-v2-002` (post-`REFUNDED`) | `0x90526c286ff92cbc7c09cd668177ba0e4fe19027d49e81001cc4ee12d013ca8d` | `MAJORITY_AGREE` |
| Sponsor EOA Withdrawal | `0x27fe4b29de8a9ee8d19782f24051f08e76e4233f04da841e951680ff1b626326` | `MAJORITY_AGREE` |
| Operator EOA Withdrawal | `0x409cd6f2082316500c991c611e542c77ee1d92030141332f9c93362fbda25aea` | `MAJORITY_AGREE` |

---

## State Machine Overview

| State | Permitted Caller | Method | Next State | Custody Effect |
| :--- | :--- | :--- | :--- | :--- |
| Any | Any Sponsor | `fund_epoch_reward_pool_payable` | Epoch `OPEN` (or refund) | Value locked in reward pool; invalid/duplicate credited to caller refund. |
| Any | Node Operator | `register_depin_node_payable` | Node `ACTIVE` (or refund) | Node bond locked; excess/invalid credited to caller refund. |
| Epoch `OPEN` (`now <= end`) | Node Operator | `enroll_node_in_epoch` | Node locked | Binds node obligation to epoch; rejects late nodes. |
| Epoch `OPEN` (`end <= now <= deadline`) | Any Caller | `verify_node_telemetry_epoch` | Record settled | Rejects late nodes and stale telemetry; settles reward or slash. |
| Epoch `OPEN` (settled or past deadline) | Any Caller | `finalize_epoch` | Epoch `FINALIZED` | Unallocated pool credited to sponsor; blocks future verification/slashing. |
| Epoch `OPEN` (`now > deadline`) | Original Sponsor | `claim_expired_epoch_refund` | Epoch `REFUNDED` | 100% unallocated pool credited to sponsor; blocks future verification/slashing. |
| Node `ACTIVE` (obligations cleared) | Node Operator | `deregister_depin_node` | Node `EXITED` | Remaining bond credited to operator refund exact-once. |
| Refund > 0 | Entitled Account | `withdraw_refundable_balance` | Balance = 0 | Native GEN sent to caller EOA. |

---

## Testing and Verification

- **Direct Mode Unit Tests**: 81 comprehensive tests in `tests/test_depin_coverage_verifier_direct.py`.
- **Test Results**: 81 passed (100% pass rate on `genlayer-test==0.29.2`).
- **Linter Status**: `genvm-lint check contracts/depin_coverage_verifier.py` passed with 0 errors and 0 warnings.

### Running Tests Locally
```bash
python3 -m pytest tests/ -v
```

### Running Linter
```bash
genvm-lint check contracts/depin_coverage_verifier.py
```
