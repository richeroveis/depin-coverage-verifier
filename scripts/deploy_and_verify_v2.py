import base64
import json
import os
import subprocess
import time
import dotenv
from eth_account import Account
import genlayer_py
from genlayer_py.contracts.actions import (
    estimate_transaction_fees,
    estimate_transaction_fees_for_write,
)


def push_telemetry_file(token: str, file_path: str) -> None:
    auth = base64.b64encode(f"richeroveis:{token}".encode()).decode()
    subprocess.run(["git", "add", file_path], check=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: add v2 live telemetry fixture with epoch-bound timestamp"],
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "credential.helper=",
            "-c",
            f"http.https://github.com/.extraheader=AUTHORIZATION: basic {auth}",
            "push",
            "origin",
            "main",
        ],
        check=True,
    )


def retry_rpc(fn, *args, retries=12, delay=5, **kwargs):
    last_exc = None
    for i in range(retries):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if any(k in msg for k in ("503", "-32002", "temporarily unavailable", "Connection", "Timeout", "502", "504")):
                print(f"  [retry {i+1}/{retries}] transient RPC error: {msg[:120]}")
                time.sleep(delay)
                continue
            raise
    raise last_exc


def wait_finalized(client, tx_hash):
    for i in range(120):
        try:
            rec = client.wait_for_transaction_receipt(
                tx_hash, wait_until="finalized", retries=15, interval=3000, full_transaction=True
            )
            return rec
        except Exception as exc:
            msg = str(exc)
            if any(k in msg for k in ("503", "-32002", "temporarily unavailable", "Connection", "Timeout", "502", "504")):
                print(f"  [wait retry] transient RPC error: {msg[:120]}")
                time.sleep(5)
                continue
            raise
    raise RuntimeError(f"Timeout waiting for {tx_hash}")


def main():
    env = dotenv.dotenv_values(".env")
    sponsor_key = env["GENLAYER_PRIVATE_KEY"]
    github_token = env["GITHUB_TOKEN"]

    sponsor_account = genlayer_py.create_account(sponsor_key)
    operator_account = Account.from_key(
        "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
    )

    client = genlayer_py.create_client(chain=genlayer_py.studionet, account=sponsor_account)

    print(f"Sponsor EOA:  {sponsor_account.address}")
    print(f"Operator EOA: {operator_account.address}")

    existing_deploy_tx = os.environ.get("EXISTING_DEPLOY_TX")
    if existing_deploy_tx:
        deploy_tx = existing_deploy_tx
        print(f"Checking existing Deploy TX: {deploy_tx}")
        deploy_receipt = wait_finalized(client, deploy_tx)
    else:
        with open("contracts/depin_coverage_verifier.py", "rb") as f:
            code_bytes = f.read().replace(b"\r\n", b"\n")
        code_str = code_bytes.decode("utf-8")
        deploy_fees = retry_rpc(estimate_transaction_fees, client)
        print(f"Deploying DePINCoverageVerifier ({len(code_bytes)} LF bytes) to Studionet...")
        deploy_tx = retry_rpc(client.deploy_contract, code=code_str, args=[1000], account=sponsor_account, fees=deploy_fees)
        print(f"Deploy TX: {deploy_tx}")
        deploy_receipt = wait_finalized(client, deploy_tx)

    contract_address = deploy_receipt.get("data", {}).get("contract_address") or deploy_receipt.get("to_address")
    dep_status = deploy_receipt.get("status_name") or deploy_receipt.get("status")
    dep_result = deploy_receipt.get("result_name") or deploy_receipt.get("result")
    print(f"Deployed Contract Address: {contract_address}")
    print(f"Deploy status={dep_status} result={dep_result}")

    evidence = {
        "contract_address": contract_address,
        "deploy_tx_hash": deploy_tx,
        "sponsor": sponsor_account.address,
        "operator": operator_account.address,
        "transactions": [
            {
                "step": "0. Deploy v2",
                "tx_hash": deploy_tx,
                "status": str(dep_status),
                "result": str(dep_result),
            }
        ],
    }

    def write_and_wait(step_name, account, fn, args, value=0):
        print(f"\n[{step_name}] {fn}({args}) value={value}")
        try:
            fees = retry_rpc(
                estimate_transaction_fees_for_write,
                client,
                address=contract_address,
                function_name=fn,
                account=account,
                args=args,
                value=value,
            )
        except Exception as exc:
            print(f"[{step_name}] simulation fee estimate fallback ({exc})")
            fees = retry_rpc(estimate_transaction_fees, client)
        txh = retry_rpc(
            client.write_contract,
            address=contract_address,
            function_name=fn,
            args=args,
            value=value,
            account=account,
            fees=fees,
        )
        rec = wait_finalized(client, txh)
        st = rec.get("status_name") or rec.get("status")
        res = rec.get("result_name") or rec.get("result")
        print(f"[{step_name}] tx={txh} status={st} result={res}")
        evidence["transactions"].append(
            {
                "step": step_name,
                "tx_hash": txh,
                "status": str(st),
                "result": str(res),
            }
        )
        assert str(res) == "MAJORITY_AGREE", f"{step_name} failed consensus: {res}"
        return rec

    # 1. Fund Epoch 1 (150s duration, 300s verification window)
    write_and_wait("1. Fund Epoch 1", sponsor_account, "fund_epoch_reward_pool_payable", [1, 150, 300], value=50000)
    ep1 = retry_rpc(client.read_contract, address=contract_address, function_name="get_epoch", args=[1], account=sponsor_account)
    print("Epoch 1:", ep1)

    # 2. Create & push telemetry/node_v2_001.json with timestamp inside Epoch 1 [start, end]
    tel_ts = int(ep1["start_time_ts"]) + 30
    tel_path = "telemetry/node_v2_001.json"
    with open(tel_path, "w") as f:
        json.dump(
            {
                "node_hardware_id": "HW-DEPIN-001",
                "region_code": "US-WEST",
                "uptime_bps": 9850,
                "heartbeats_received": 1440,
                "heartbeats_expected": 1440,
                "timestamp": tel_ts,
            },
            f,
            indent=2,
        )
        f.write("\n")
    push_telemetry_file(github_token, tel_path)
    tel_url = "https://raw.githubusercontent.com/richeroveis/depin-coverage-verifier/main/telemetry/node_v2_001.json"

    # 3. Operator registers node-v2-001 with 1500 wei (1000 bond + 500 surplus)
    write_and_wait(
        "2. Register node-v2-001 (with surplus)",
        operator_account,
        "register_depin_node_payable",
        ["node-v2-001", "HW-DEPIN-001", "US-WEST", 9500, tel_url],
        value=1500,
    )
    write_and_wait("3. Enroll node-v2-001 in Epoch 1", operator_account, "enroll_node_in_epoch", ["node-v2-001", 1])
    write_and_wait("4. Operator withdraw surplus", operator_account, "withdraw_refundable_balance", [])

    # 4. Fund Epoch 2 (60s duration, 60s verification window) and enroll node-v2-002
    write_and_wait("5. Fund Epoch 2 (for expiry refund test)", sponsor_account, "fund_epoch_reward_pool_payable", [2, 60, 60], value=20000)
    ep2 = retry_rpc(client.read_contract, address=contract_address, function_name="get_epoch", args=[2], account=sponsor_account)
    write_and_wait(
        "6. Register node-v2-002",
        operator_account,
        "register_depin_node_payable",
        ["node-v2-002", "HW-DEPIN-002", "EU-CENTRAL", 9500, tel_url],
        value=1000,
    )
    write_and_wait("7. Enroll node-v2-002 in Epoch 2", operator_account, "enroll_node_in_epoch", ["node-v2-002", 2])

    # 5. Wait for Epoch 1 end_time_ts
    wait_ep1 = max(0, int(ep1["end_time_ts"]) - int(time.time()) + 8)
    if wait_ep1 > 0:
        print(f"\nWaiting {wait_ep1}s for Epoch 1 window to close...")
        time.sleep(wait_ep1)

    # 6. Verify node-v2-001 during Epoch 1 verification window
    write_and_wait("8. Verify node-v2-001 Epoch 1", operator_account, "verify_node_telemetry_epoch", ["node-v2-001", 1])

    # 7. Finalize Epoch 1 & Operator Exit + Withdraw
    write_and_wait("9. Finalize Epoch 1", sponsor_account, "finalize_epoch", [1])
    write_and_wait("10. Operator Exit node-v2-001", operator_account, "deregister_depin_node", ["node-v2-001"])
    write_and_wait("11. Operator Withdraw Reward+Bond", operator_account, "withdraw_refundable_balance", [])

    # 8. Wait for Epoch 2 verification_deadline_ts
    wait_ep2 = max(0, int(ep2["verification_deadline_ts"]) - int(time.time()) + 8)
    if wait_ep2 > 0:
        print(f"\nWaiting {wait_ep2}s for Epoch 2 verification deadline to pass...")
        time.sleep(wait_ep2)

    # 9. Sponsor claim Epoch 2 refund -> REFUNDED, then Operator Exit node-v2-002 -> 100% bond
    write_and_wait("12. Sponsor Claim Expired Epoch 2 Refund", sponsor_account, "claim_expired_epoch_refund", [2])
    write_and_wait("13. Sponsor Withdraw Refunds", sponsor_account, "withdraw_refundable_balance", [])
    write_and_wait("14. Operator Exit node-v2-002 (post-REFUNDED)", operator_account, "deregister_depin_node", ["node-v2-002"])
    write_and_wait("15. Operator Withdraw node-v2-002 Bond", operator_account, "withdraw_refundable_balance", [])

    # 10. Final On-Chain State Verification
    acct = retry_rpc(client.read_contract, address=contract_address, function_name="get_contract_accounting", args=[], account=sponsor_account)
    n1 = retry_rpc(client.read_contract, address=contract_address, function_name="get_node", args=["node-v2-001"], account=sponsor_account)
    n2 = retry_rpc(client.read_contract, address=contract_address, function_name="get_node", args=["node-v2-002"], account=sponsor_account)
    e1 = retry_rpc(client.read_contract, address=contract_address, function_name="get_epoch", args=[1], account=sponsor_account)
    e2 = retry_rpc(client.read_contract, address=contract_address, function_name="get_epoch", args=[2], account=sponsor_account)
    vr1 = retry_rpc(client.read_contract, address=contract_address, function_name="get_verification_record", args=["node-v2-001:1"], account=sponsor_account)

    print("\n=== FINAL ON-CHAIN ACCOUNTING ===")
    print(json.dumps(acct, indent=2))
    assert acct["invariant_holds"] is True
    assert acct["residue_wei"] == 0
    assert acct["native_custody_balance"] == 0

    evidence["final_state"] = {
        "accounting": acct,
        "node_1": n1,
        "node_2": n2,
        "epoch_1": e1,
        "epoch_2": e2,
        "verification_record_1": vr1,
    }
    with open("docs/live_lifecycle_v2_evidence.json", "w") as f:
        json.dump(evidence, f, indent=2, default=str)
    print("\nSaved docs/live_lifecycle_v2_evidence.json")


if __name__ == "__main__":
    main()
