import base64
import json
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


def retry_rpc(fn, *args, retries=40, delay=5, **kwargs):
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
                    "503", "-32002", "-32006", "temporarily unavailable",
                    "Connection", "Timeout", "502", "504", "SSLError",
                    "UNEXPECTED_EOF", "Fee policy estimation", "Server busy",
                    "Max retries exceeded",
                )
            ):
                print(f"  [retry {i+1}/{retries}] {msg[:100]}")
                time.sleep(delay)
                continue
            raise
    raise last_exc


def wait_finalized(client, tx_hash):
    for _ in range(120):
        try:
            return client.wait_for_transaction_receipt(
                tx_hash, wait_until="finalized", retries=15, interval=3000, full_transaction=True
            )
        except Exception as exc:
            msg = str(exc)
            if any(
                k in msg
                for k in (
                    "503", "-32002", "-32006", "temporarily unavailable",
                    "Connection", "Timeout", "502", "504", "SSLError",
                    "UNEXPECTED_EOF",
                )
            ):
                time.sleep(5)
                continue
            raise
    raise RuntimeError(f"Timeout waiting for {tx_hash}")


def push_telemetry_file(token: str, file_path: str) -> None:
    auth = base64.b64encode(f"richeroveis:{token}".encode()).decode()
    subprocess.run(["git", "add", file_path], check=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: add v2 live telemetry fixture for epoch 4"],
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
    txs = []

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
            print(f"[{step_name}] simulation fallback ({str(exc)[:90]})")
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

    write_and_wait("1. Fund Epoch 4 (300s window)", sponsor_account, "fund_epoch_reward_pool_payable", [4, 300, 300], value=50000)
    ep4 = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_epoch", args=[4], account=sponsor_account)
    print("Epoch 4:", ep4)

    tel_ts = int(ep4["start_time_ts"]) + 30
    tel_path = "telemetry/node_v2_004.json"
    with open(tel_path, "w") as f:
        json.dump(
            {
                "node_hardware_id": "HW-DEPIN-004",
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
    tel_url = "https://raw.githubusercontent.com/richeroveis/depin-coverage-verifier/main/telemetry/node_v2_004.json"

    write_and_wait("2. Register node-v2-004", operator_account, "register_depin_node_payable", ["node-v2-004", "HW-DEPIN-004", "US-WEST", 9500, tel_url], value=1000)
    write_and_wait("3. Enroll node-v2-004 in Epoch 4", operator_account, "enroll_node_in_epoch", ["node-v2-004", 4])

    wait_s = max(0, int(ep4["end_time_ts"]) - int(time.time()) + 8)
    if wait_s > 0:
        print(f"\nWaiting {wait_s}s for Epoch 4 window to close...")
        time.sleep(wait_s)

    write_and_wait("4. Verify node-v2-004 Epoch 4", operator_account, "verify_node_telemetry_epoch", ["node-v2-004", 4])
    write_and_wait("5. Finalize Epoch 4", sponsor_account, "finalize_epoch", [4])
    write_and_wait("6. Operator Exit node-v2-004", operator_account, "deregister_depin_node", ["node-v2-004"])
    write_and_wait("7. Sponsor Withdraw", sponsor_account, "withdraw_refundable_balance", [])
    write_and_wait("8. Operator Withdraw", operator_account, "withdraw_refundable_balance", [])

    vr = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_verification_record", args=["node-v2-004:4"], account=sponsor_account)
    acct = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_contract_accounting", args=[], account=sponsor_account)
    ep4_final = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_epoch", args=[4], account=sponsor_account)
    n4_final = retry_rpc(client.read_contract, address=CONTRACT_ADDRESS, function_name="get_node", args=["node-v2-004"], account=sponsor_account)

    print("\n=== EPOCH 4 VERIFICATION RECORD ===")
    print(json.dumps(vr, indent=2))
    print("=== FINAL ACCOUNTING ===")
    print(json.dumps(acct, indent=2))

    assert vr["exists"] is True
    assert vr["telemetry_verified"] is True
    assert vr["telemetry_in_epoch_window"] is True
    assert vr["reward_awarded_wei"] == 25000
    assert vr["slash_applied_wei"] == 0
    assert acct["invariant_holds"] is True
    assert acct["residue_wei"] == 0
    assert acct["native_custody_balance"] == 0

    with open("docs/live_lifecycle_v2_evidence.json") as f:
        ev = json.load(f)
    ev["epoch4_transactions"] = txs
    ev["final_state"]["verified_record"] = vr
    ev["final_state"]["epoch_4"] = ep4_final
    ev["final_state"]["node_4"] = n4_final
    ev["final_state"]["accounting"] = acct
    with open("docs/live_lifecycle_v2_evidence.json", "w") as f:
        json.dump(ev, f, indent=2, default=str)
    print("\nUpdated docs/live_lifecycle_v2_evidence.json")


if __name__ == "__main__":
    main()
