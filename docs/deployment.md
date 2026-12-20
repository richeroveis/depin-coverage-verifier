# GenLayer Studionet v4 Deployment Proof (GenVM v0.4)

## Contract Overview
- **Contract Name**: DePINCoverageVerifier (`contracts/depin_coverage_verifier.py`)
- **Contract Address**: `0xa138E8cd750D7C6EC809082eA15Bbc4dAf5a4244`
- **Studio Explorer**: https://explorer-studio.genlayer.com/address/0xa138E8cd750D7C6EC809082eA15Bbc4dAf5a4244
- **Network**: GenLayer Studionet
- **RPC Endpoint**: `https://studio.genlayer.com/api`
- **Chain ID**: 61999
- **Pinned GenVM v0.4 Runner**: `# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }`
- **Deployed Source Size & Hash (LF SHA-256)**: `36,533 bytes` | `873f0dd3c141d725bf19601519881872328d1a6ed49625acb760128ec8ba900b`

## Participating Multi-Signer Accounts
- **Sponsor / Deployer EOA**: `0x154a452b0755EE812014C1405B15D905BA06f9c7` (Account: `tidex22`)
- **Operator EOA**: `0x0d63C18A3269148402381c2B57E929907BdE418A`

## Live Multi-Signer Lifecycle Transactions

All transactions finalized on GenLayer Studionet (`FINALIZED`, `MAJORITY_AGREE`).

| Lifecycle Stage | Sender Role | Transaction Hash | Status | Consensus | Exec Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **0. Deploy Contract (GenVM v0.4)** | Sponsor | `0x5ca421ed731db575746e368c2567158bdf1f46a2cb6c53ad392e8e23d84fe2a7` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **1. Register DePIN Node (`node-v4-001`, bond 1000)** | Operator | `0xfa9bad4cfe9e2b9816a7a9307b59255e07257b256ae685360216e3af103f5427` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **2. Fund Epoch 1 Pool (50000 wei, 150s/600s)** | Sponsor | `0xf989d7788bc20eb10cad2504018a35fecefa74829c772b9b52a2e4aa8e2b4465` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **3. Enroll Node in Epoch 1** | Operator | `0xce983fd5f0c8d65ab88a95f01517b9561970cc935bcd035c9370ee006007d45c` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **4. Request Node Exit (Phase 1 while OPEN)** | Operator | `0x0e0bb34fa3aed9c093cce86b820dc60ff5feefbaa984c82407c2bc476d4bed25` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **5. Premature `deregister_depin_node` Blocked** | Operator | `0xcbf2c6f4b9f0c3dc4206b0e8810b2fc3a240ba38521f186553caf4a218d031a7` | `FINALIZED` | `MAJORITY_AGREE` | `ERROR` (rollback; bond locked) |
| **6. Live Consensus Telemetry Verification** | Sponsor | `0x649bf35827186381322daad495d651050d17db0f00e34b14a161a45454a6108d` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **7. Finalize Epoch 1** | Sponsor | `0x5ce759d535c911e8a8afed3cb1fe7ece5df047d4d854361cbaf1ab55b56f6a2c` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **8. Post-Settlement `deregister_depin_node`** | Operator | `0x5c14518a15573e1a838d956fe8cc36fb4578cf0c3f7366ba68ae56c095734523` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **9. Operator Claim Reward + Bond (26000 wei)** | Operator | `0x729a09d27990edb685d4f160e1ed668754541eef243ed296d5ffcb87d10d3dcb` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |
| **10. Soft-Fail Duplicate Epoch Funding (20000 wei)** | Sponsor | `0xff5907e55a5857989a5f32f2d52e2489cc733bd462c05e2e93d4220ae5ee0af1` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` (credited) |
| **11. Sponsor Claim Remainder + Refund (45000 wei)** | Sponsor | `0xcd8a8d0af0473604b9d7e954ab9b3b19f85919421bc933d736e92dcee1183017` | `FINALIZED` | `MAJORITY_AGREE` | `SUCCESS` |

## On-Chain Readback Verification (`0xa138E8cd750D7C6EC809082eA15Bbc4dAf5a4244`)

### 1. Telemetry Consensus Result (`node-v4-001:1`)
- **Telemetry Source**: `https://raw.githubusercontent.com/richeroveis/depin-coverage-verifier/main/telemetry/live_v4_epoch1.json`
- **Telemetry Timestamp**: `1797791801` (strictly inside `[1797791756, 1797791906]`)
- **Observed Uptime (250-bps Grid)**: `9750 bps` (from `9850 bps` input)
- **Coverage Band**: `OPTIMAL_RELAY_BONUS`
- **Evidence Verification Status**: `VERIFIED`
- **Reward Reserved & Released**: `25000 wei`
- **Slash Applied**: `0 wei`

### 2. Exit Lock and Settlement Proof
- While Epoch 1 was `OPEN`, calling `request_node_exit("node-v4-001")` marked `exit_requested = True` and reported `eligible = False` (`active_obligated_epochs = 1`).
- Calling `deregister_depin_node("node-v4-001")` prematurely rolled back (`exec = ERROR`) and preserved `staked_bond_wei = 1000`.
- After `finalize_epoch(1)` cleared obligations (`status = FINALIZED`), `deregister_depin_node("node-v4-001")` succeeded (`released_bond_wei = 1000`), and `claim_refundable_balance()` withdrew `26000 wei` (`25000` reward + `1000` bond) via `IEoaRecipient.emit_transfer`.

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
Raw transaction and state evidence is archived in [live_lifecycle_evidence_v4.json](live_lifecycle_evidence_v4.json).
