# GenLayer Studionet v3 Deployment Proof (GenVM v0.4)

## Contract Overview
- **Contract Name**: DePINCoverageVerifier (`contracts/depin_coverage_verifier.py`)
- **Contract Address**: `0x724D6F91E17c7fb5F6Fd41F1B3225916928beb9a`
- **Studio Explorer**: https://explorer-studio.genlayer.com/address/0x724D6F91E17c7fb5F6Fd41F1B3225916928beb9a
- **Network**: GenLayer Studionet
- **RPC Endpoint**: `https://studio.genlayer.com/api`
- **Chain ID**: 61999
- **Pinned GenVM v0.4 Runner**: `# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }`
- **Deployed Source Size & Hash (LF SHA-256)**: `34,710 bytes` | `45453c8842cfceb4c1e820469f1341f02fbd2d6328089c3810aa5c99e6c64094`

## Participating Multi-Signer Accounts
- **Sponsor / Deployer EOA**: `0x154a452b0755EE812014C1405B15D905BA06f9c7` (Account: `tidex22`)
- **Operator EOA**: `0x4D40676Aeb9498aB178272E20D149114e9FfE96F`

## Live Multi-Signer Lifecycle Transactions

All transactions finalized on GenLayer Studionet (`FINALIZED`, `MAJORITY_AGREE`).

| Lifecycle Stage | Sender Role | Transaction Hash | Status | Consensus | Exec Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **0. Deploy Contract (GenVM v0.4)** | Sponsor | `0x1e2933c905aacb7e7656730bb099e10d7af04ee4965b730d983da51cfe0e991f` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **1. Register DePIN Node (`node-v3-001`, bond 1000)** | Operator | `0x63e37f24a64b3c0a2cb9c35d79e989e32547044386aed69de52add0d62c23a80` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **2. Fund Epoch 1 Pool (50000 wei, 150s/600s)** | Sponsor | `0x9eedd90e78cd90394113660b38279cb75b519eca64e0160ac4ff6ef710b59026` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **3. Enroll Node in Epoch 1** | Operator | `0x55da42df25de4a4553e93891849447135ff9d3f01aefbf48fb1f11593bb5c3c0` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **4. Request Node Exit (Phase 1 while OPEN)** | Operator | `0xf9b7b028c86a4b08b614213cc89e671bcfff99d616291261061720cf012f869a` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **5. Premature `deregister_depin_node` Blocked** | Operator | `0xf4c73e8c0a88b24119d601268e0614394be6c59f53bad3fa2b89a9e6df8ae8d1` | `FINALIZED` | `MAJORITY_AGREE` | `ERROR` (rollback; bond locked) |
| **6. Live Consensus Telemetry Verification** | Sponsor | `0xd9dffc51d056a21dbdc7c154acd6deb9c0b1075b722222e95fb3778f5be84ee2` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **7. Finalize Epoch 1** | Sponsor | `0xcec658a77aa4f1c2aca5fb2c0634be751c2fb2e87d449c8e026af5c6dd7e279d` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **8. Post-Settlement `deregister_depin_node`** | Operator | `0x80e00a54ab8decf5436eb6c533d0bd2780894c0dd76c2d44704da5b9127ab3d6` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **9. Operator Claim Reward + Bond (26000 wei)** | Operator | `0xb0b115ed804755a1810333e1a10c9ebcf26a7f86c5a6835e074ef74cc45b2db4` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **10. Soft-Fail Duplicate Epoch Funding (20000 wei)** | Sponsor | `0xd3213e0e4600eae4d4d6372f0ea58b635b3d81c39cdae3173f2c5474c97305f9` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` (credited) |
| **11. Sponsor Claim Remainder + Refund (45000 wei)** | Sponsor | `0x7303d9310bb1867113704dd26371a9d5fd65876c442d8b7fd38fbff280b3fa43` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |

## On-Chain Readback Verification (`0x724D6F91E17c7fb5F6Fd41F1B3225916928beb9a`)

### 1. Telemetry Consensus Result (`node-v3-001:1`)
- **Telemetry Source**: `https://raw.githubusercontent.com/richeroveis/depin-coverage-verifier/main/telemetry/live_v3_epoch1.json`
- **Telemetry Timestamp**: `1797620426` (strictly inside `[1797620381, 1797620531]`)
- **Observed Uptime (250-bps Grid)**: `9750 bps` (from `9850 bps` input)
- **Coverage Band**: `OPTIMAL_RELAY_BONUS`
- **Evidence Verification Status**: `VERIFIED`
- **Reward Reserved & Released**: `25000 wei`
- **Slash Applied**: `0 wei`

### 2. Exit Lock and Settlement Proof
- While Epoch 1 was `OPEN`, calling `request_node_exit("node-v3-001")` marked `exit_requested = True` and reported `eligible = False` (`active_obligated_epochs = 1`).
- Calling `deregister_depin_node("node-v3-001")` prematurely rolled back (`exec = ERROR`) and preserved `staked_bond_wei = 1000`.
- After `finalize_epoch(1)` cleared obligations (`status = FINALIZED`), `deregister_depin_node("node-v3-001")` succeeded (`released_bond_wei = 1000`), and `claim_refundable_balance()` withdrew `26000 wei` (`25000` reward + `1000` bond) via `IEoaRecipient.emit_transfer`.

### 3. Final Custody Accounting Summary
```json
{
  "active_challenge_bonds": 0,
  "active_node_bonds": 0,
  "domain_a_reserved_rewards": 0,
  "domain_a_residue_wei": 0,
  "domain_a_unallocated_pools": 0,
  "domain_a_vault_balance": 0,
  "domain_b_custody_balance": 0,
  "domain_b_residue_wei": 0,
  "invariant_holds": true,
  "native_custody_balance": 0,
  "residue_wei": 0,
  "sponsor_reward_pool": 0,
  "total_refundable_balances": 0
}
```
Raw transaction and state evidence is archived in [live_lifecycle_evidence_v3.json](live_lifecycle_evidence_v3.json).
