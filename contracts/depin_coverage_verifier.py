# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

from genlayer import *
from dataclasses import dataclass
from datetime import datetime
import json

@gl.evm.contract_interface
class IEoaRecipient:
    class View:
        pass
    class Write:
        pass

# Coverage band string constants
BAND_OPTIMAL: str = "OPTIMAL_RELAY_BONUS"
BAND_STANDARD: str = "STANDARD_UPTIME_PASS"
BAND_DEGRADED: str = "DEGRADED_THROTTLE_PENALTY"
BAND_OFFLINE_SLASH: str = "OFFLINE_SPOOF_SLASH"
BAND_FAIL_CLOSED: str = "TELEMETRY_UNAVAILABLE_FAIL_CLOSED"
BAND_STALE_FAIL_CLOSED: str = "STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED"

# Node operational status
STATUS_ACTIVE: str = "ACTIVE"
STATUS_VERIFIED: str = "VERIFIED"
STATUS_DEGRADED: str = "DEGRADED"
STATUS_SLASHED: str = "SLASHED"
STATUS_UNVERIFIED: str = "UNVERIFIED"
STATUS_EXITED: str = "EXITED"

# Epoch lifecycle status
EPOCH_OPEN: str = "OPEN"
EPOCH_FINALIZED: str = "FINALIZED"
EPOCH_REFUNDED: str = "REFUNDED"

# Window validation bounds (in seconds)
MIN_EPOCH_DURATION: int = 60          # 1 minute floor
MAX_EPOCH_DURATION: int = 2592000     # 30 days ceiling
MIN_VERIFICATION_WINDOW: int = 60     # 1 minute floor
MAX_VERIFICATION_WINDOW: int = 2592000
DEFAULT_VERIFICATION_WINDOW: int = 600
MAX_FUTURE_DRIFT_SECONDS: int = 300

# Grid step
GRID_STEP_BPS: int = 250
MIN_TARGET_BPS: int = 250
MAX_TARGET_BPS: int = 10000

@allow_storage
@dataclass
class DePINNode:
    operator: Address
    hardware_id: str
    region_code: str
    target_uptime_bps: u256
    telemetry_endpoint_url: str
    staked_bond_wei: u256
    registered_at_ts: u256
    status: str
    active: bool
    locked_epoch_id: u256
    last_verified_epoch: u256
    lifetime_rewards_wei: u256
    lifetime_slashed_wei: u256

@allow_storage
@dataclass
class EpochRewardPool:
    epoch_id: u256
    sponsor: Address
    reward_pool_wei: u256
    initial_pool_wei: u256
    start_time_ts: u256
    end_time_ts: u256
    verification_deadline_ts: u256
    status: str
    settled: bool
    enrolled_node_count: u256
    settled_node_count: u256

@allow_storage
@dataclass
class EpochVerificationRecord:
    node_id: str
    epoch_id: u256
    observed_uptime_bps: u256
    coverage_band: str
    telemetry_verified: bool
    telemetry_timestamp_epoch: u256
    telemetry_in_epoch_window: bool
    reward_awarded_wei: u256
    slash_applied_wei: u256
    settled_at_ts: u256

class DePINCoverageVerifier(gl.Contract):
    # Invariant: native_custody_balance == active_node_bonds + sponsor_reward_pool + total_refundable_balances
    native_custody_balance: u256
    active_node_bonds: u256
    sponsor_reward_pool: u256
    total_refundable_balances: u256

    min_node_bond_wei: u256

    nodes: TreeMap[str, DePINNode]
    node_ids: DynArray[str]
    epochs: TreeMap[u256, EpochRewardPool]
    epoch_ids: DynArray[u256]
    enrollments: TreeMap[str, bool]
    verification_records: TreeMap[str, EpochVerificationRecord]
    refundable_balances: TreeMap[Address, u256]

    def __init__(self, min_node_bond_wei: u256):
        if min_node_bond_wei == 0:
            raise gl.vm.UserError("min_node_bond_wei must be positive")
        self.min_node_bond_wei = min_node_bond_wei
        self.native_custody_balance = u256(0)
        self.active_node_bonds = u256(0)
        self.sponsor_reward_pool = u256(0)
        self.total_refundable_balances = u256(0)

    # -------------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------------
    def _get_consensus_time(self) -> int:
        try:
            raw_dt = gl.message_raw.get("datetime")
            if isinstance(raw_dt, (int, float)):
                return int(raw_dt)
            if isinstance(raw_dt, str):
                s = raw_dt.replace("Z", "+00:00")
                return int(datetime.fromisoformat(s).timestamp())
        except Exception:
            pass
        return 0

    def _credit_refundable(self, account: Address, amount: u256) -> None:
        if amount == 0:
            return
        if not isinstance(account, Address):
            account = Address(account)
        if account in self.refundable_balances:
            self.refundable_balances[account] = self.refundable_balances[account] + amount
        else:
            self.refundable_balances[account] = amount
        self.total_refundable_balances += amount

    def _quantize_uptime_bps(self, raw_bps: int) -> int:
        if raw_bps <= 0:
            return 0
        if raw_bps >= 10000:
            return 10000
        return (raw_bps // GRID_STEP_BPS) * GRID_STEP_BPS

    def _compute_node_state(
        self,
        observed_bps: int,
        target_bps: int,
        telemetry_verified: bool,
        bond_wei: int,
        pool_share_wei: int,
        fail_band: str = BAND_FAIL_CLOSED,
    ) -> tuple[str, str, int, int]:
        """
        Shared node evaluation helper.
        Enforces zero slash whenever observed_bps >= target_bps or fail-closed.
        Returns: (coverage_band, status, reward_wei, slash_wei)
        """
        if not telemetry_verified:
            return (fail_band, STATUS_UNVERIFIED, 0, 0)

        if observed_bps >= target_bps:
            if observed_bps >= 9750:
                return (BAND_OPTIMAL, STATUS_VERIFIED, pool_share_wei, 0)
            return (BAND_STANDARD, STATUS_VERIFIED, (pool_share_wei * 80) // 100, 0)

        half_target = target_bps // 2
        if observed_bps >= half_target:
            return (BAND_DEGRADED, STATUS_DEGRADED, (pool_share_wei * 25) // 100, 0)

        slash = min(bond_wei, (bond_wei * 20) // 100)
        return (BAND_OFFLINE_SLASH, STATUS_SLASHED, 0, slash)

    # -------------------------------------------------------------------------
    # Public views
    # -------------------------------------------------------------------------
    @gl.public.view
    def get_contract_accounting(self) -> dict:
        custody = int(self.native_custody_balance)
        bonds = int(self.active_node_bonds)
        pool = int(self.sponsor_reward_pool)
        refundable = int(self.total_refundable_balances)
        balanced = (custody == (bonds + pool + refundable))
        return {
            "native_custody_balance": custody,
            "active_node_bonds": bonds,
            "sponsor_reward_pool": pool,
            "total_refundable_balances": refundable,
            "invariant_holds": balanced,
            "residue_wei": custody - (bonds + pool + refundable),
        }

    @gl.public.view
    def get_node(self, node_id: str) -> dict:
        if node_id not in self.nodes:
            return {"exists": False}
        n = self.nodes[node_id]
        return {
            "exists": True,
            "operator": n.operator.as_hex,
            "hardware_id": n.hardware_id,
            "region_code": n.region_code,
            "target_uptime_bps": int(n.target_uptime_bps),
            "telemetry_endpoint_url": n.telemetry_endpoint_url,
            "staked_bond_wei": int(n.staked_bond_wei),
            "registered_at_ts": int(n.registered_at_ts),
            "status": n.status,
            "active": n.active,
            "locked_epoch_id": int(n.locked_epoch_id),
            "last_verified_epoch": int(n.last_verified_epoch),
            "lifetime_rewards_wei": int(n.lifetime_rewards_wei),
            "lifetime_slashed_wei": int(n.lifetime_slashed_wei),
        }

    @gl.public.view
    def get_epoch(self, epoch_id: u256) -> dict:
        if epoch_id not in self.epochs:
            return {"exists": False}
        ep = self.epochs[epoch_id]
        return {
            "exists": True,
            "epoch_id": int(ep.epoch_id),
            "sponsor": ep.sponsor.as_hex,
            "reward_pool_wei": int(ep.reward_pool_wei),
            "initial_pool_wei": int(ep.initial_pool_wei),
            "start_time_ts": int(ep.start_time_ts),
            "end_time_ts": int(ep.end_time_ts),
            "verification_deadline_ts": int(ep.verification_deadline_ts),
            "status": ep.status,
            "settled": ep.settled,
            "enrolled_node_count": int(ep.enrolled_node_count),
            "settled_node_count": int(ep.settled_node_count),
        }

    @gl.public.view
    def get_verification_record(self, record_key: str) -> dict:
        if record_key not in self.verification_records:
            return {"exists": False}
        vr = self.verification_records[record_key]
        return {
            "exists": True,
            "node_id": vr.node_id,
            "epoch_id": int(vr.epoch_id),
            "observed_uptime_bps": int(vr.observed_uptime_bps),
            "coverage_band": vr.coverage_band,
            "telemetry_verified": vr.telemetry_verified,
            "telemetry_timestamp_epoch": int(vr.telemetry_timestamp_epoch),
            "telemetry_in_epoch_window": vr.telemetry_in_epoch_window,
            "reward_awarded_wei": int(vr.reward_awarded_wei),
            "slash_applied_wei": int(vr.slash_applied_wei),
            "settled_at_ts": int(vr.settled_at_ts),
        }

    @gl.public.view
    def get_refundable_balance(self, account: Address) -> u256:
        if not isinstance(account, Address):
            account = Address(account)
        if account not in self.refundable_balances:
            return u256(0)
        return self.refundable_balances[account]

    # -------------------------------------------------------------------------
    # Public write methods
    # -------------------------------------------------------------------------
    @gl.public.write.payable
    def fund_epoch_reward_pool_payable(
        self,
        epoch_id: u256,
        duration_seconds: u256,
        verification_window_seconds: u256 = u256(DEFAULT_VERIFICATION_WINDOW),
    ) -> dict:
        """
        Fund epoch reward pool with native GEN and define non-overlapping
        coverage window [start, end] and verification period (end, deadline].
        """
        sender = gl.message.sender_address
        sent_value = gl.message.value
        self.native_custody_balance += sent_value

        if sent_value == 0:
            return {"success": False, "reason": "Zero funding value", "refunded_wei": 0}

        if epoch_id in self.epochs:
            self._credit_refundable(sender, sent_value)
            return {
                "success": False,
                "reason": "Epoch already exists",
                "refunded_wei": int(sent_value),
            }

        dur = int(duration_seconds)
        if dur < MIN_EPOCH_DURATION or dur > MAX_EPOCH_DURATION:
            self._credit_refundable(sender, sent_value)
            return {
                "success": False,
                "reason": "Epoch duration outside bounds",
                "refunded_wei": int(sent_value),
            }

        ver_win = int(verification_window_seconds)
        if ver_win < MIN_VERIFICATION_WINDOW or ver_win > MAX_VERIFICATION_WINDOW:
            self._credit_refundable(sender, sent_value)
            return {
                "success": False,
                "reason": "Verification window outside bounds",
                "refunded_wei": int(sent_value),
            }

        now_ts = self._get_consensus_time()
        start_ts = now_ts
        end_ts = now_ts + dur
        deadline_ts = end_ts + ver_win

        self.epochs[epoch_id] = EpochRewardPool(
            epoch_id=epoch_id,
            sponsor=sender,
            reward_pool_wei=sent_value,
            initial_pool_wei=sent_value,
            start_time_ts=u256(start_ts),
            end_time_ts=u256(end_ts),
            verification_deadline_ts=u256(deadline_ts),
            status=EPOCH_OPEN,
            settled=False,
            enrolled_node_count=u256(0),
            settled_node_count=u256(0),
        )
        self.epoch_ids.append(epoch_id)
        self.sponsor_reward_pool += sent_value

        return {
            "success": True,
            "epoch_id": int(epoch_id),
            "funded_wei": int(sent_value),
            "start_time_ts": start_ts,
            "end_time_ts": end_ts,
            "verification_deadline_ts": deadline_ts,
        }

    @gl.public.write.payable
    def register_depin_node_payable(
        self,
        node_id: str,
        hardware_id: str,
        region_code: str,
        target_uptime_bps: u256,
        telemetry_endpoint_url: str,
    ) -> dict:
        """
        Register hardware node staking native GEN bond.
        Non-trapping soft-fail: credits 100 percent of value + surplus to refundable_balances.
        """
        sender = gl.message.sender_address
        sent_value = gl.message.value
        self.native_custody_balance += sent_value

        if not node_id or len(node_id) > 64:
            self._credit_refundable(sender, sent_value)
            return {"success": False, "reason": "Invalid node_id", "refunded_wei": int(sent_value)}

        if node_id in self.nodes:
            self._credit_refundable(sender, sent_value)
            return {"success": False, "reason": "Node ID already registered", "refunded_wei": int(sent_value)}

        if not hardware_id or len(hardware_id) > 64 or not region_code or len(region_code) > 16:
            self._credit_refundable(sender, sent_value)
            return {"success": False, "reason": "Invalid hardware_id or region_code", "refunded_wei": int(sent_value)}

        if not telemetry_endpoint_url.startswith("https://"):
            self._credit_refundable(sender, sent_value)
            return {"success": False, "reason": "URL must start with https://", "refunded_wei": int(sent_value)}

        tgt_bps = int(target_uptime_bps)
        if tgt_bps < MIN_TARGET_BPS or tgt_bps > MAX_TARGET_BPS or (tgt_bps % GRID_STEP_BPS != 0):
            self._credit_refundable(sender, sent_value)
            return {"success": False, "reason": "target_uptime_bps must be multiple of 250 in [250, 10000]", "refunded_wei": int(sent_value)}

        if sent_value < self.min_node_bond_wei:
            self._credit_refundable(sender, sent_value)
            return {"success": False, "reason": "Insufficient bond amount", "refunded_wei": int(sent_value)}

        bond_amount = self.min_node_bond_wei
        surplus = sent_value - bond_amount

        self.active_node_bonds += bond_amount
        if surplus > 0:
            self._credit_refundable(sender, surplus)

        now_ts = self._get_consensus_time()
        self.nodes[node_id] = DePINNode(
            operator=sender,
            hardware_id=hardware_id,
            region_code=region_code,
            target_uptime_bps=target_uptime_bps,
            telemetry_endpoint_url=telemetry_endpoint_url,
            staked_bond_wei=bond_amount,
            registered_at_ts=u256(now_ts),
            status=STATUS_ACTIVE,
            active=True,
            locked_epoch_id=u256(0),
            last_verified_epoch=u256(0),
            lifetime_rewards_wei=u256(0),
            lifetime_slashed_wei=u256(0),
        )
        self.node_ids.append(node_id)

        return {
            "success": True,
            "node_id": node_id,
            "staked_bond_wei": int(bond_amount),
            "surplus_refunded_wei": int(surplus),
            "registered_at_ts": now_ts,
        }

    @gl.public.write
    def enroll_node_in_epoch(self, node_id: str, epoch_id: u256) -> dict:
        """
        Operator-authorized enrollment of an active node into an OPEN epoch
        before its covered window ends. Locks node exit until epoch obligation settles.
        """
        if node_id not in self.nodes:
            raise gl.vm.UserError("Node not found")
        if epoch_id not in self.epochs:
            raise gl.vm.UserError("Epoch not found")

        node = self.nodes[node_id]
        epoch = self.epochs[epoch_id]

        if gl.message.sender_address != node.operator:
            raise gl.vm.UserError("Only node operator can enroll")
        if not node.active or node.status == STATUS_EXITED:
            raise gl.vm.UserError("Node is not active")
        if epoch.status != EPOCH_OPEN:
            raise gl.vm.UserError("Epoch is not open")

        if node.locked_epoch_id != u256(0):
            prev_ep = self.epochs[node.locked_epoch_id]
            if prev_ep.status == EPOCH_OPEN:
                raise gl.vm.UserError("Node has active unsettled epoch obligation")

        now_ts = self._get_consensus_time()
        if now_ts > int(epoch.end_time_ts) or int(node.registered_at_ts) > int(epoch.end_time_ts):
            raise gl.vm.UserError("NODE_REGISTERED_AFTER_EPOCH_WINDOW")

        enroll_key = f"{node_id}:{int(epoch_id)}"
        if enroll_key in self.enrollments:
            raise gl.vm.UserError("Node already enrolled in epoch")

        self.enrollments[enroll_key] = True
        node.locked_epoch_id = epoch_id
        epoch.enrolled_node_count += u256(1)

        return {
            "success": True,
            "node_id": node_id,
            "epoch_id": int(epoch_id),
        }

    @gl.public.write
    def verify_node_telemetry_epoch(self, node_id: str, epoch_id: u256) -> dict:
        """
        Verify telemetry during the defined verification period [end_time_ts, verification_deadline_ts].
        Enforces epoch-window node registration, epoch-bound telemetry timestamping, and 250-bps consensus.
        """
        if node_id not in self.nodes:
            raise gl.vm.UserError("Node not found")
        if epoch_id not in self.epochs:
            raise gl.vm.UserError("Epoch not found")

        node = self.nodes[node_id]
        epoch = self.epochs[epoch_id]

        if not node.active or node.status == STATUS_EXITED:
            raise gl.vm.UserError("Node has exited")
        if epoch.status != EPOCH_OPEN:
            raise gl.vm.UserError("Epoch is not open for verification")

        if int(node.registered_at_ts) > int(epoch.end_time_ts):
            raise gl.vm.UserError("NODE_REGISTERED_AFTER_EPOCH_WINDOW")

        now_ts = self._get_consensus_time()
        if now_ts < int(epoch.end_time_ts):
            raise gl.vm.UserError("Epoch window still active")
        if now_ts > int(epoch.verification_deadline_ts):
            raise gl.vm.UserError("Verification window expired")

        record_key = f"{node_id}:{int(epoch_id)}"
        if record_key in self.verification_records:
            raise gl.vm.UserError("Node already verified for this epoch")

        # Snapshot storage into plain locals before gl.nondet
        epoch_start_local = int(epoch.start_time_ts)
        epoch_end_local = int(epoch.end_time_ts)
        now_ts_local = now_ts
        target_bps_local = int(node.target_uptime_bps)
        bond_local = int(node.staked_bond_wei)
        node_hw_local = str(node.hardware_id)
        node_reg_local = str(node.region_code)
        url_local = str(node.telemetry_endpoint_url)
        avail_pool_local = int(epoch.reward_pool_wei)

        base_share_wei = min(avail_pool_local, max(1, avail_pool_local // 2))

        def nondet_eval() -> dict:
            raw_rendered = None
            try:
                raw_rendered = gl.nondet.web.render(url_local)
            except Exception:
                raw_rendered = None

            if not raw_rendered or len(raw_rendered) < 32:
                return {
                    "source_fetch_ok": False,
                    "telemetry_timestamp_epoch": 0,
                    "telemetry_in_epoch_window": False,
                    "observed_uptime_bps": 0,
                    "coverage_band": BAND_FAIL_CLOSED,
                    "reward_wei": 0,
                    "slash_wei": 0,
                }

            try:
                first_brace = raw_rendered.find("{")
                last_brace = raw_rendered.rfind("}")
                if first_brace == -1 or last_brace == -1:
                    return {
                        "source_fetch_ok": False,
                        "telemetry_timestamp_epoch": 0,
                        "telemetry_in_epoch_window": False,
                        "observed_uptime_bps": 0,
                        "coverage_band": BAND_FAIL_CLOSED,
                        "reward_wei": 0,
                        "slash_wei": 0,
                    }

                parsed = json.loads(raw_rendered[first_brace : last_brace + 1])
                raw_ts = parsed.get("telemetry_timestamp_epoch")
                if raw_ts is None:
                    raw_ts = parsed.get("timestamp")

                if raw_ts is None or isinstance(raw_ts, bool):
                    return {
                        "source_fetch_ok": True,
                        "telemetry_timestamp_epoch": 0,
                        "telemetry_in_epoch_window": False,
                        "observed_uptime_bps": 0,
                        "coverage_band": BAND_STALE_FAIL_CLOSED,
                        "reward_wei": 0,
                        "slash_wei": 0,
                    }

                telemetry_ts = int(raw_ts)
                in_window = (
                    telemetry_ts > 0
                    and telemetry_ts >= epoch_start_local
                    and telemetry_ts <= epoch_end_local
                    and telemetry_ts <= now_ts_local + MAX_FUTURE_DRIFT_SECONDS
                )
                if not in_window:
                    return {
                        "source_fetch_ok": True,
                        "telemetry_timestamp_epoch": telemetry_ts,
                        "telemetry_in_epoch_window": False,
                        "observed_uptime_bps": 0,
                        "coverage_band": BAND_STALE_FAIL_CLOSED,
                        "reward_wei": 0,
                        "slash_wei": 0,
                    }

                parsed_hw = str(parsed.get("node_hardware_id", ""))
                parsed_reg = str(parsed.get("region_code", ""))
                raw_uptime = int(parsed.get("uptime_bps", 0))

                if parsed_hw != node_hw_local or parsed_reg != node_reg_local:
                    return {
                        "source_fetch_ok": True,
                        "telemetry_timestamp_epoch": telemetry_ts,
                        "telemetry_in_epoch_window": True,
                        "observed_uptime_bps": 0,
                        "coverage_band": BAND_OFFLINE_SLASH,
                        "reward_wei": 0,
                        "slash_wei": min(bond_local, (bond_local * 20) // 100),
                    }

                quantized_bps = self._quantize_uptime_bps(raw_uptime)
                band, st, rew, slsh = self._compute_node_state(
                    observed_bps=quantized_bps,
                    target_bps=target_bps_local,
                    telemetry_verified=True,
                    bond_wei=bond_local,
                    pool_share_wei=base_share_wei,
                )
                return {
                    "source_fetch_ok": True,
                    "telemetry_timestamp_epoch": telemetry_ts,
                    "telemetry_in_epoch_window": True,
                    "observed_uptime_bps": quantized_bps,
                    "coverage_band": band,
                    "reward_wei": rew,
                    "slash_wei": slsh,
                }
            except Exception:
                return {
                    "source_fetch_ok": False,
                    "telemetry_timestamp_epoch": 0,
                    "telemetry_in_epoch_window": False,
                    "observed_uptime_bps": 0,
                    "coverage_band": BAND_STALE_FAIL_CLOSED,
                    "reward_wei": 0,
                    "slash_wei": 0,
                }

        verdict = gl.eq_principle.prompt_comparative(
            nondet_eval,
            "Validators must agree exactly on source_fetch_ok, telemetry_timestamp_epoch, telemetry_in_epoch_window, observed_uptime_bps quantized on 250-bps grid, coverage_band, reward_wei, and slash_wei.",
        )

        source_fetch_ok = bool(verdict["source_fetch_ok"])
        telemetry_ts_epoch = int(verdict["telemetry_timestamp_epoch"])
        telemetry_in_window = bool(verdict["telemetry_in_epoch_window"])
        observed_uptime_bps = int(verdict["observed_uptime_bps"])
        coverage_band = str(verdict["coverage_band"])
        reward_wei = int(verdict["reward_wei"])
        slash_wei = int(verdict["slash_wei"])

        if not source_fetch_ok or not telemetry_in_window or coverage_band in (BAND_FAIL_CLOSED, BAND_STALE_FAIL_CLOSED):
            telemetry_verified = False
            reward_wei = 0
            slash_wei = 0
        else:
            telemetry_verified = True

        if observed_uptime_bps >= target_bps_local:
            slash_wei = 0

        actual_reward = 0
        if reward_wei > 0:
            actual_reward = min(reward_wei, int(epoch.reward_pool_wei))
            epoch.reward_pool_wei -= u256(actual_reward)
            self.sponsor_reward_pool -= u256(actual_reward)
            self._credit_refundable(node.operator, u256(actual_reward))
            node.lifetime_rewards_wei += u256(actual_reward)

        actual_slash = 0
        if slash_wei > 0:
            actual_slash = min(slash_wei, int(node.staked_bond_wei))
            node.staked_bond_wei -= u256(actual_slash)
            self.active_node_bonds -= u256(actual_slash)
            self.sponsor_reward_pool += u256(actual_slash)
            epoch.reward_pool_wei += u256(actual_slash)
            node.lifetime_slashed_wei += u256(actual_slash)

        node.last_verified_epoch = epoch_id
        if node.locked_epoch_id == epoch_id:
            node.locked_epoch_id = u256(0)

        if coverage_band in (BAND_OPTIMAL, BAND_STANDARD):
            node.status = STATUS_VERIFIED
        elif coverage_band == BAND_DEGRADED:
            node.status = STATUS_DEGRADED
        elif coverage_band == BAND_OFFLINE_SLASH:
            node.status = STATUS_SLASHED
        else:
            node.status = STATUS_UNVERIFIED

        epoch.settled_node_count += u256(1)

        self.verification_records[record_key] = EpochVerificationRecord(
            node_id=node_id,
            epoch_id=epoch_id,
            observed_uptime_bps=u256(observed_uptime_bps),
            coverage_band=coverage_band,
            telemetry_verified=telemetry_verified,
            telemetry_timestamp_epoch=u256(max(0, telemetry_ts_epoch)),
            telemetry_in_epoch_window=telemetry_in_window,
            reward_awarded_wei=u256(actual_reward),
            slash_applied_wei=u256(actual_slash),
            settled_at_ts=u256(now_ts),
        )

        return {
            "node_id": node_id,
            "epoch_id": int(epoch_id),
            "telemetry_verified": telemetry_verified,
            "telemetry_timestamp_epoch": telemetry_ts_epoch,
            "telemetry_in_epoch_window": telemetry_in_window,
            "observed_uptime_bps": observed_uptime_bps,
            "coverage_band": coverage_band,
            "reward_awarded_wei": actual_reward,
            "slash_applied_wei": actual_slash,
        }

    @gl.public.write
    def deregister_depin_node(self, node_id: str) -> dict:
        """
        Operator-authorized exit releasing remaining staked bond after settlement obligations clear.
        """
        if node_id not in self.nodes:
            raise gl.vm.UserError("Node not found")

        node = self.nodes[node_id]
        if gl.message.sender_address != node.operator:
            raise gl.vm.UserError("Only node operator can exit")
        if not node.active or node.status == STATUS_EXITED:
            raise gl.vm.UserError("Node already exited")

        if node.locked_epoch_id != u256(0):
            ep = self.epochs[node.locked_epoch_id]
            if ep.status == EPOCH_OPEN:
                raise gl.vm.UserError("Active epoch obligation unsettled")

        remaining_bond = node.staked_bond_wei
        node.staked_bond_wei = u256(0)
        node.status = STATUS_EXITED
        node.active = False
        node.locked_epoch_id = u256(0)

        self.active_node_bonds -= remaining_bond
        self._credit_refundable(node.operator, remaining_bond)

        return {
            "success": True,
            "node_id": node_id,
            "released_bond_wei": int(remaining_bond),
        }

    @gl.public.write
    def finalize_epoch(self, epoch_id: u256) -> dict:
        """
        Finalize an OPEN epoch after verification completes or deadline passes,
        returning any unallocated sponsor remainder and locking out further verification/slashing.
        """
        if epoch_id not in self.epochs:
            raise gl.vm.UserError("Epoch not found")

        epoch = self.epochs[epoch_id]
        if epoch.status != EPOCH_OPEN:
            raise gl.vm.UserError("Epoch already finalized or refunded")

        now_ts = self._get_consensus_time()
        if now_ts < int(epoch.end_time_ts):
            raise gl.vm.UserError("Epoch window still active")

        if now_ts <= int(epoch.verification_deadline_ts):
            all_settled = (
                int(epoch.enrolled_node_count) > 0
                and int(epoch.settled_node_count) >= int(epoch.enrolled_node_count)
            )
            if not all_settled:
                raise gl.vm.UserError("Verification period still active")

        remaining = epoch.reward_pool_wei
        epoch.reward_pool_wei = u256(0)
        epoch.status = EPOCH_FINALIZED
        epoch.settled = True

        if remaining > 0:
            self.sponsor_reward_pool -= remaining
            self._credit_refundable(epoch.sponsor, remaining)

        return {
            "success": True,
            "epoch_id": int(epoch_id),
            "returned_wei": int(remaining),
            "status": EPOCH_FINALIZED,
        }

    @gl.public.write
    def claim_expired_epoch_refund(self, epoch_id: u256) -> dict:
        """
        Refund 100 percent of remaining reward pool to sponsor strictly after verification_deadline_ts.
        Marks epoch REFUNDED (terminal), prohibiting any subsequent verification or slashing.
        """
        if epoch_id not in self.epochs:
            raise gl.vm.UserError("Epoch not found")

        epoch = self.epochs[epoch_id]
        if epoch.status != EPOCH_OPEN:
            raise gl.vm.UserError("Epoch already finalized or refunded")

        sender = gl.message.sender_address
        if sender != epoch.sponsor:
            raise gl.vm.UserError("Only epoch sponsor can claim refund")

        now_ts = self._get_consensus_time()
        if now_ts <= int(epoch.verification_deadline_ts):
            raise gl.vm.UserError("Verification period still active")

        remaining = epoch.reward_pool_wei
        epoch.reward_pool_wei = u256(0)
        epoch.status = EPOCH_REFUNDED
        epoch.settled = True

        if remaining > 0:
            self.sponsor_reward_pool -= remaining
            self._credit_refundable(sender, remaining)

        return {
            "success": True,
            "epoch_id": int(epoch_id),
            "refunded_wei": int(remaining),
            "status": EPOCH_REFUNDED,
        }

    @gl.public.write
    def withdraw_refundable_balance(self) -> dict:
        """
        Withdraw credited refundable balance via IEoaRecipient.emit_transfer.
        Preserves balance intact if external transfer fails.
        """
        sender = gl.message.sender_address
        if sender not in self.refundable_balances:
            return {"success": False, "reason": "No refundable balance", "amount": 0}

        amount = self.refundable_balances[sender]
        if amount == 0:
            return {"success": False, "reason": "Zero balance", "amount": 0}

        self.refundable_balances[sender] = u256(0)
        self.total_refundable_balances -= amount
        self.native_custody_balance -= amount

        try:
            recipient = IEoaRecipient(sender)
            recipient.emit_transfer(value=amount)
        except Exception:
            self.refundable_balances[sender] = amount
            self.total_refundable_balances += amount
            self.native_custody_balance += amount
            return {"success": False, "reason": "Transfer failed", "amount": 0}

        return {
            "success": True,
            "recipient": sender.as_hex,
            "amount": int(amount),
        }
