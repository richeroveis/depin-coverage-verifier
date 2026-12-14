# GenLayer Studionet Deployment Proof (v2)

## Contract Overview
- **Contract Name**: DePINCoverageVerifier (`contracts/depin_coverage_verifier.py`)
- **Contract Address**: `0x812d8E549418401d64DBab70Bb1ae110D6CFf235`
- **Deploy Transaction**: `0x0da1289d82563c18e1c74710d8962dca4887283a553e22718168691b6efef484`
- **Network**: GenLayer Studionet
- **RPC Endpoint**: `https://studio.genlayer.com/api`
- **Chain ID**: 61999
- **Deployed Source Hash (LF SHA-256)**: `9bc56ea0c9c402155988baabb2691a78040c9d7c7f1c9024bfe295760834bca5`
- **Pinned Runner**: `py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6`

## Participating Multi-Signer Accounts
- **Sponsor / Funder EOA**: `0x154a452b0755EE812014C1405B15D905BA06f9c7` (Account: `tidex22`)
- **Operator EOA**: `0x90F8bf6A479f320ead074411a4B0e7944Ea8c9C1`

---

## Live Lifecycle Transactions (Studionet v2)

All transactions finalized on GenLayer Studionet with validator consensus (`MAJORITY_AGREE`).

| Lifecycle Stage | Transaction Hash | Result |
| :--- | :--- | :--- |
| **0. Deploy Contract v2** | `0x0da1289d82563c18e1c74710d8962dca4887283a553e22718168691b6efef484` | `MAJORITY_AGREE` |
| **1. Fund Epoch 1 Pool** | `0x7d22fb8eb9f8c85c761297ffbc737b297e517a2ee92938fdf4f2ad7b3f1a1af6` | `MAJORITY_AGREE` |
| **2. Register `node-v2-001` (with surplus)** | `0xbde3cd1af9371565a9153edfdddb1f6c8735d4dced94f4c5e6cfe9f8060a8d2c` | `MAJORITY_AGREE` |
| **3. Enroll `node-v2-001` in Epoch 1** | `0xc153a463ec2aeb9ecb973879ca0f8d8fc513692f46e05fbf84d33853487666da` | `MAJORITY_AGREE` |
| **4. Operator Withdraw Surplus** | `0x155ff4311d7fd74901d003d6dc57f1e6fbcdc7adbd31d50bf5927d041a6deeb0` | `MAJORITY_AGREE` |
| **5. Fund Epoch 2 (Expiry Refund Test)** | `0xb9e7600d4ea0c5526223d03da7c038619d61043604e8f6bf75b44e245ef27311` | `MAJORITY_AGREE` |
| **6. Register `node-v2-002`** | `0x09fd8e4f626352646f280ec575b837da64deb9fa33a58b28e362fd17d88c6209` | `MAJORITY_AGREE` |
| **7. Sponsor Refund Expired Epoch 2 (`REFUNDED`)** | `0x35ceb18468fd2314affd35b52f114a4f2d4c0a784f33fc12b06bb1bb1c5b3cb0` | `MAJORITY_AGREE` |
| **8. Operator Exit `node-v2-002` (post-`REFUNDED`)** | `0x90526c286ff92cbc7c09cd668177ba0e4fe19027d49e81001cc4ee12d013ca8d` | `MAJORITY_AGREE` |
| **9. Fund Epoch 4 (300s Window)** | `0x7dcfe3411879e211399a52767148f3fc6f389ec1b6ca056219a2a397a1a9851c` | `MAJORITY_AGREE` |
| **10. Register `node-v2-004`** | `0x924d055c339a7fdb982351fb8fbf83957501f6092032e08a8419631e5d83bb3a` | `MAJORITY_AGREE` |
| **11. Enroll `node-v2-004` in Epoch 4** | `0x86d4e55ac6bec01c5179fbfe1c31e9555ef19c7d8369da190dcea90d2769035f` | `MAJORITY_AGREE` |
| **12. Live Telemetry Verification (`node-v2-004:4`)** | `0x1c8e0aa96d022f4125e8c779c1d53a76121d86630d0c1557d078bbbb81d37171` | `MAJORITY_AGREE` |
| **13. Finalize Epoch 4 (`FINALIZED`)** | `0xdad2822181d85d20dc0c0c069851be50c22ed3346596f367ed7d41c5ef236275` | `MAJORITY_AGREE` |
| **14. Operator Exit `node-v2-004` (`EXITED`)** | `0xe0dd7c09ec88c72b62f1c640086cbfdae639ffe92e29eb380ffb5243ae3131d8` | `MAJORITY_AGREE` |
| **15. Sponsor EOA Withdrawal** | `0x27fe4b29de8a9ee8d19782f24051f08e76e4233f04da841e951680ff1b626326` | `MAJORITY_AGREE` |
| **16. Operator EOA Withdrawal** | `0x409cd6f2082316500c991c611e542c77ee1d92030141332f9c93362fbda25aea` | `MAJORITY_AGREE` |

---

## Final On-Chain State Verification

Read directly from contract view methods at address `0x812d8E549418401d64DBab70Bb1ae110D6CFf235`:

### 1. Contract Accounting
```json
{
  "active_node_bonds": 0,
  "invariant_holds": true,
  "native_custody_balance": 0,
  "residue_wei": 0,
  "sponsor_reward_pool": 0,
  "total_refundable_balances": 0
}
```
`residue_wei == 0` (Exact 0-wei drift verified on chain).

### 2. Verification Record (`node-v2-004:4`)
```json
{
  "coverage_band": "OPTIMAL_RELAY_BONUS",
  "epoch_id": 4,
  "exists": true,
  "node_id": "node-v2-004",
  "observed_uptime_bps": 9750,
  "reward_awarded_wei": 25000,
  "settled_at_ts": 1797250337,
  "slash_applied_wei": 0,
  "telemetry_in_epoch_window": true,
  "telemetry_timestamp_epoch": 1797250054,
  "telemetry_verified": true
}
```
