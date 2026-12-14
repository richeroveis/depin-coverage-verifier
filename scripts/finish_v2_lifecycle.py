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

CONTRACT_ADDRESS = "0x812d8E549418401d64DBab70Bb1ae110D6CFf235"
DEPLOY_TX = "0x0da1289d82563c18e1c74710d8962dca4887283a553e22718168691b6efef484"


def retry_rpc(fn, *args, retries=40, delay=6, **kwargs):
    last_exc = None
    for i in range(retries):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if any(
                k in msg
                for k in (
                    "503",
                    "-32002",
                    "-32006",
                    "temporarily unavailable",
                    "Connection",
                    "Timeout",
                    "502",
                    "504",
                    "SSLError",
                    "UNEXPECTED_EOF",
                    "Fee policy estimation",
                    "Server busy",
                    "Max retries exceeded",
                )
            ):
                print(f"  [retry {i+1}/{retries}] {msg[:110]}")
                time.sleep(delay)
                continue
            raise
    raise last_exc


def wait_finalized(client, tx_hash):
    for i in range(120):
        try:
            return client.wait_for_transaction_receipt(
                tx_hash, wait_until="finalized", retries=15, interval=3000, full_transaction=True
            )
        except Exception as exc:
            msg = str(exc)
            if any(
                k in msg
                for k in (
                    "503",
                    "-32002",
                    "temporarily unavailable",
                    "Connection",
                    "Timeout",
                    "502",
                    "504",
                    "SSLError",
                    "UNEXPECTED_EOF",
                )
            ):
                print(f"  [wait retry] {msg[:120]}")
                time.sleep(5)
                continue
            raise
    raise RuntimeError(f"Timeout waiting for {tx_hash}")


def push_telemetry_file(token: str, file_path: str) -> None:
    auth = base64.b64encode(f"richeroveis:{token}".encode()).decode()
    subprocess.run(["git", "add", file_path], check=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: add v2 live telemetry fixture for epoch 3"],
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


def main():
    env = dotenv.dotenv_values(".env")
    sponsor_account = genlayer_py.create_account(env["GENLAYER_PRIVATE_KEY"])
    github_token = env["GITHUB_TOKEN"]
    operator_account = Account.from_key(
        "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
    )
    client = genlayer_py.create_client(chain=genlayer_py.studionet, account=sponsor_account)

    txs = [
        {"step": "0. Deploy v2", "tx_hash": DEPLOY_TX, "result": "MAJORITY_AGREE"},
        {"step": "1. Fund Epoch 1", "tx_hash": "0x7d22fb8eb9f8c85c761297ffbc737b297e517a2ee92938fdf4f2ad7b3f1a1af6", "result": "MAJORITY_AGREE"},
        {"step": "2. Register node-v2-001 (with surplus)", "tx_hash": "0xbde3cd1af9371565a9153edfdddb1f6c8735d4dced94f4c5e6cfe9f8060a8d2c", "result": "MAJORITY_AGREE"},
        {"step": "3. Enroll node-v2-001 in Epoch 1", "tx_hash": "0xc153a463ec2aeb9ecb973879ca0f8d8fc513692f46e05fbf84d33853487666da", "result": "MAJORITY_AGREE"},
        {"step": "4. Operator withdraw surplus", "tx_hash": "0x155ff4311d7fd74901d003d6dc57f1e6fbcdc7adbd31d50bf5927d041a6deeb0", "result": "MAJORITY_AGREE"},
        {"step": "5. Fund Epoch 2", "tx_hash": "0xb9e7600d4ea0c5526223d03da7c038619d61043604e8f6bf75b44e245ef27311", "result": "MAJORITY_AGREE"},
        {"step": "6. Register node-v2-002", "tx_hash": "0x09fd8e4f626352646f280ec575b837da64deb9fa33a58b28e362fd17d88c6209", "result": "MAJORITY_AGREE"},
    ]

    def write_and_wait(step_name, account, fn, args, value=0):
        print(f"\n[{step_name}] {fn}({args}) value={value}")
        try:
            fees = retry_rpc(
                estimate_transaction_fees_for_write,
                client,
                address=CONTRACT_ADDRESS,
                function_name=fn,
                account=account,
                args=args,
                value=value,
                retries=3,
                delay=2,
            )
        except Exception as exc:
            print(f"[{step_name}] simulation fallback ({str(exc)[:100]})")
            fees = retry_rpc(estimate_transaction_fees, client)
        txh = retry_rpc(
            client.write_contract,
            address=CONTRACT_ADDRESS,
            function_name=fn,
            args=args,
            value=value,
            account=account,
            fees=fees,
        )
        rec = wait_finalized(client, txh)
        res = rec.get("result_name") or rec.get("result")
        print(f"[{step_name}] tx={txh} result={res}")
        txs.append({"step": step_name, "tx_hash": txh, "result": str(res)})
        assert str(res) == "MAJORITY_AGREE", f"{step_name} failed consensus: {res}"
        return rec

    ep1 = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_epoch", args=[1], account=sponsor_account)
    ep2 = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_epoch", args=[2], account=sponsor_account)
    now = int(time.time())
    print(f"now={now}, ep1_deadline={ep1['verification_deadline_ts']}, ep2_deadline={ep2['verification_deadline_ts']}")

    verified_epoch_id = 1
    verified_node_id = "node-v2-001"

    if now < int(ep1["verification_deadline_ts"]) - 20:
        write_and_wait("8. Verify node-v2-001 Epoch 1", operator_account, "verify_node_telemetry_epoch", ["node-v2-001", 1])
        write_and_wait("9. Finalize Epoch 1", sponsor_account, "finalize_epoch", [1])
        write_and_wait("10. Operator Exit node-v2-001", operator_account, "deregister_depin_node", ["node-v2-001"])
    else:
        print("Epoch 1 verification window elapsed during RPC outage; running fresh Epoch 3 verification...")
        verified_epoch_id = 3
        verified_node_id = "node-v2-003"
        write_and_wait("8a. Fund Epoch 3", sponsor_account, "fund_epoch_reward_pool_payable", [3, 90, 480], value=50000)
        ep3 = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_epoch", args=[3], account=sponsor_account)
        tel_ts = int(ep3["start_time_ts"]) + 30
        tel_path = "telemetry/node_v2_003.json"
        with open(tel_path, "w") as f:
            json.dump(
                {
                    "node_hardware_id": "HW-DEPIN-003",
                    "region_code": "US-EAST",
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
        tel_url = "https://raw.githubusercontent.com/richeroveis/depin-coverage-verifier/main/telemetry/node_v2_003.json"
        write_and_wait("8b. Register node-v2-003", operator_account, "register_depin_node_payable", ["node-v2-003", "HW-DEPIN-003", "US-EAST", 9500, tel_url], value=1000)
        write_and_wait("8c. Enroll node-v2-003 in Epoch 3", operator_account, "enroll_node_in_epoch", ["node-v2-003", 3])
        wait_ep3 = max(0, int(ep3["end_time_ts"]) - int(time.time()) + 8)
        if wait_ep3 > 0:
            print(f"Waiting {wait_ep3}s for Epoch 3 window to close...")
            time.sleep(wait_ep3)
        write_and_wait("8d. Verify node-v2-003 Epoch 3", operator_account, "verify_node_telemetry_epoch", ["node-v2-003", 3])
        write_and_wait("9. Finalize Epoch 3", sponsor_account, "finalize_epoch", [3])
        write_and_wait("10. Operator Exit node-v2-003", operator_account, "deregister_depin_node", ["node-v2-003"])
        # Also refund Epoch 1 and exit node-v2-001
        write_and_wait("10b. Sponsor Refund Expired Epoch 1", sponsor_account, "claim_expired_epoch_refund", [1])
        write_and_wait("10c. Operator Exit node-v2-001", operator_account, "deregister_depin_node", ["node-v2-001"])

    # Wait for Epoch 2 verification_deadline_ts if needed
    wait_ep2 = max(0, int(ep2["verification_deadline_ts"]) - int(time.time()) + 8)
    if wait_ep2 > 0:
        print(f"Waiting {wait_ep2}s for Epoch 2 verification deadline...")
        time.sleep(wait_ep2)

    write_and_wait("11. Sponsor Refund Expired Epoch 2", sponsor_account, "claim_expired_epoch_refund", [2])
    write_and_wait("12. Operator Exit node-v2-002 (post-REFUNDED)", operator_account, "deregister_depin_node", ["node-v2-002"])
    write_and_wait("13. Sponsor Withdraw All Refunds", sponsor_account, "withdraw_refundable_balance", [])
    write_and_wait("14. Operator Withdraw All Rewards+Bonds", operator_account, "withdraw_refundable_balance", [])

    acct = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_contract_accounting", args=[], account=sponsor_account)
    vr = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_verification_record", args=[f"{verified_node_id}:{verified_epoch_id}"], account=sponsor_account)
    e2 = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_epoch", args=[2], account=sponsor_account)
    n2 = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_node", args=["node-v2-002"], account=sponsor_account)

    print("\n=== FINAL ON-CHAIN ACCOUNTING ===")
    print(json.dumps(acct, indent=2))
    assert acct["invariant_holds"] is True
    assert acct["residue_wei"] == 0
    assert acct["native_custody_balance"] == 0

    evidence = {
        "contract_address": CONTRACT_ADDRESS,
        "deploy_tx_hash": DEPLOY_TX,
        "sponsor": sponsor_account.address,
        "operator": operator_account.address,
        "transactions": txs,
        "final_state": {
            "accounting": acct,
            "verified_record": vr,
            "epoch_2": e2,
            "node_2": n2,
        },
    }
    with open("docs/live_lifecycle_v2_evidence.json", "w") as f:
        json.dump(evidence, f, indent=2, default=str)
    print("\nSaved docs/live_lifecycle_v2_evidence.json")


if __name__ == "__main__":
    main()
