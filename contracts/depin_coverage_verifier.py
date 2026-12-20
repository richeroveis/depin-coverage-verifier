# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }

import genlayer as gl
from genlayer.types import *
from dataclasses import dataclass
from datetime import datetime
import json


@gl.evm.contract_interface
class IEoaRecipient:
    class View:
        pass

    class Write:
        pass


B_OPT = "OPTIMAL_RELAY_BONUS"
B_STD = "STANDARD_UPTIME_PASS"
B_DEG = "DEGRADED_THROTTLE_PENALTY"
B_SLSH = "OFFLINE_SPOOF_SLASH"
B_FAIL = "EVIDENCE_UNAVAILABLE_FAIL_CLOSED"
B_STALE = "STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED"

EV_OK = "VERIFIED"
EV_UNAV = "EVIDENCE_UNAVAILABLE_FAIL_CLOSED"
EV_STALE = "STALE_OR_OUT_OF_WINDOW_FAIL_CLOSED"
EV_SPOOF = "IDENTITY_MISMATCH_SPOOF"

S_ACT, S_VER, S_DEG, S_SLSH, S_UNV, S_EXIT = "ACTIVE", "VERIFIED", "DEGRADED", "SLASHED", "UNVERIFIED", "EXITED"
EP_OPEN, EP_FIN, EP_REF = "OPEN", "FINALIZED", "REFUNDED"
CH_OPEN, CH_UP, CH_REJ, CH_EXP = "OPEN", "UPHELD", "REJECTED", "EXPIRED_REFUNDED"

MIN_DUR, MAX_DUR = 60, 2592000
MIN_VW, MAX_VW = 600, 604800
CH_GRACE, MAX_DRIFT = 300, 300
MIN_BODY, MAX_TXT = 32, 6000
STEP_BPS, MIN_BPS, MAX_BPS = 250, 250, 10000

RULE = (
    "Validators must have 100 percent exact agreement on source_fetch_ok, "
    "telemetry_timestamp_epoch, telemetry_in_epoch_window, "
    "evidence_verification_status, quantized_uptime_bps, verdict_band, "
    "payout_eligible, slash_triggered, reward_wei, and slash_wei."
)


def _sanitize_untrusted_text(raw: str, max_len: int = MAX_TXT) -> str:
    """Strip control chars, angle brackets, braces, defuse closing tags, and cap length."""
    if not isinstance(raw, str):
        raw = str(raw)
    s = raw.replace("</", " ").replace("<", "").replace(">", "").replace("{", "").replace("}", "")
    return "".join(c for c in s if ord(c) >= 32 or c in "\n\t").strip()[:max_len]


def _quantize_uptime_bps(raw_bps: int) -> int:
    if raw_bps <= 0:
        return 0
    if raw_bps >= 10000:
        return 10000
    return (raw_bps // STEP_BPS) * STEP_BPS


def _compute_node_state(
    obs_bps: int, tgt_bps: int, verified: bool, in_win: bool, bond_wei: int, share_wei: int
) -> tuple[str, str, int, int]:
    """Pure payout/slash engine; 0 slash on fail-closed/stale or observed >= target."""
    if not in_win:
        return (B_STALE, S_UNV, 0, 0)
    if not verified:
        return (B_FAIL, S_UNV, 0, 0)
    if obs_bps >= tgt_bps:
        if obs_bps >= 9750:
            return (B_OPT, S_VER, share_wei, 0)
        return (B_STD, S_VER, (share_wei * 80) // 100, 0)
    if obs_bps >= (tgt_bps // 2):
        return (B_DEG, S_DEG, (share_wei * 25) // 100, 0)
    return (B_SLSH, S_SLSH, 0, min(bond_wei, (bond_wei * 20) // 100))


def _fail_verdict(f_ok: bool, ts: int, in_w: bool, ev: str, bnd_s: str) -> dict:
    return {
        "source_fetch_ok": f_ok, "telemetry_timestamp_epoch": ts, "telemetry_in_epoch_window": in_w,
        "evidence_verification_status": ev, "verified": False, "quantized_uptime_bps": 0,
        "verdict_band": bnd_s, "payout_eligible": False, "slash_triggered": False, "reward_wei": 0, "slash_wei": 0,
    }


_VERDICT_KEYS = (
    "source_fetch_ok", "telemetry_timestamp_epoch", "telemetry_in_epoch_window",
    "evidence_verification_status", "verified", "quantized_uptime_bps",
    "verdict_band", "payout_eligible", "slash_triggered", "reward_wei", "slash_wei",
)


def _safe_verdict(v) -> dict:
    if not isinstance(v, dict) or any(k not in v or v[k] is None for k in _VERDICT_KEYS):
        return _fail_verdict(False, 0, False, EV_UNAV, B_FAIL)
    return v


def _evaluate_telemetry_nondet(
    url: str, ep_id: int, ep_s: int, ep_e: int, now_l: int, tgt: int, bnd: int, hw: str, reg: str, share: int
) -> dict:
    """Pure module-level nondet evaluation with zero self.* access."""
    def _v(ok: bool, ts: int, in_w: bool, ev: str, ver: bool, bps: int, bnd_s: str, rew: int, sl: int) -> dict:
        return {
            "source_fetch_ok": ok, "telemetry_timestamp_epoch": ts, "telemetry_in_epoch_window": in_w,
            "evidence_verification_status": ev, "verified": ver, "quantized_uptime_bps": bps,
            "verdict_band": bnd_s, "payout_eligible": (rew > 0), "slash_triggered": (sl > 0),
            "reward_wei": rew, "slash_wei": sl,
        }

    raw = None
    try:
        raw = gl.nondet.web.render(url, mode="text")
    except Exception:
        raw = None
    if not raw or len(raw) < MIN_BODY:
        return _fail_verdict(False, 0, False, EV_UNAV, B_FAIL)
    bounded = raw[:MAX_TXT]
    try:
        i0, i1 = bounded.find("{"), bounded.rfind("}")
        if i0 == -1 or i1 == -1:
            return _fail_verdict(False, 0, False, EV_UNAV, B_FAIL)
        p = json.loads(bounded[i0 : i1 + 1])
        if not isinstance(p, dict):
            return _fail_verdict(False, 0, False, EV_UNAV, B_FAIL)

        if "telemetry_timestamp_epoch" in p:
            ts_raw = p["telemetry_timestamp_epoch"]
        elif "timestamp" in p:
            ts_raw = p["timestamp"]
        else:
            ts_raw = None
        if not isinstance(ts_raw, int) or isinstance(ts_raw, bool):
            return _fail_verdict(True, 0, False, EV_STALE, B_STALE)
        t_ts = ts_raw
        ep_r = p.get("epoch_id")
        if ep_r is not None and (isinstance(ep_r, bool) or not isinstance(ep_r, int)):
            return _fail_verdict(False, 0, False, EV_UNAV, B_FAIL)
        ep_ok = ep_r is None or ep_r == ep_id
        if not (ep_ok and ep_s <= t_ts <= ep_e and t_ts <= (now_l + MAX_DRIFT)):
            return _fail_verdict(True, t_ts, False, EV_STALE, B_STALE)

        hw_raw, reg_raw = p.get("node_hardware_id"), p.get("region_code")
        if not isinstance(hw_raw, str) or not isinstance(reg_raw, str):
            return _fail_verdict(True, t_ts, True, EV_UNAV, B_FAIL)
        p_hw = _sanitize_untrusted_text(hw_raw, 128)
        p_reg = _sanitize_untrusted_text(reg_raw, 64)
        if not p_hw or not p_reg:
            return _fail_verdict(True, t_ts, True, EV_UNAV, B_FAIL)

        if "uptime_bps" not in p:
            return _fail_verdict(True, t_ts, True, EV_UNAV, B_FAIL)
        u_raw = p["uptime_bps"]
        if not isinstance(u_raw, int) or isinstance(u_raw, bool) or u_raw < 0 or u_raw > MAX_BPS:
            return _fail_verdict(True, t_ts, True, EV_UNAV, B_FAIL)

        if p_hw != hw or p_reg != reg:
            b, _, r, s = _compute_node_state(0, tgt, True, True, bnd, share)
            return _v(True, t_ts, True, EV_SPOOF, True, 0, b, r, s)
        q = _quantize_uptime_bps(u_raw)
        b, _, r, s = _compute_node_state(q, tgt, True, True, bnd, share)
        return _v(True, t_ts, True, EV_OK, True, q, b, r, s)
    except Exception:
        return _fail_verdict(False, 0, False, EV_UNAV, B_FAIL)


@gl.storage.allow
@dataclass
class DePINNode:
    operator: Address
    hw_id: str
    reg: str
    tgt_bps: u256
    url: str
    bond_wei: u256
    reg_ts: u256
    status: str
    active: bool
    exit_req: bool
    lock_ep: u256
    last_ep: u256
    rew_wei: u256
    slsh_wei: u256


@gl.storage.allow
@dataclass
class EpochRewardPool:
    ep_id: u256
    sponsor: Address
    pool_wei: u256
    res_wei: u256
    init_wei: u256
    start_ts: u256
    end_ts: u256
    vw_sec: u256
    dl_ts: u256
    ch_dl_ts: u256
    status: str
    settled: bool
    enr_cnt: u256
    set_cnt: u256
    ch_cnt: u256


@gl.storage.allow
@dataclass
class EpochVerificationRecord:
    nid: str
    ep_id: u256
    obs_bps: u256
    band: str
    ev_st: str
    ver: bool
    f_ok: bool
    ts_ep: u256
    in_win: bool
    pay_el: bool
    sl_trig: bool
    pend_rew: u256
    awd_rew: u256
    sl_app: u256
    set_ts: u256
    rel: bool


@gl.storage.allow
@dataclass
class VerificationChallenge:
    rkey: str
    nid: str
    ep_id: u256
    challenger: Address
    bond_wei: u256
    reason: str
    cr_ts: u256
    status: str


class DePINCoverageVerifier(gl.contract.Contract):
    # Domain A (Coverage Reward Vault) and Domain B (Native GEN Bonds & Refundables)
    custody_wei: u256
    vault_a_wei: u256
    pool_a_wei: u256
    res_a_wei: u256
    custody_b_wei: u256
    node_bonds_wei: u256
    chall_bonds_wei: u256
    refund_wei: u256

    min_bond: u256
    min_ch_bond: u256

    nodes: gl.storage.TreeMap[str, DePINNode]
    node_ids: gl.storage.DynArray[str]
    node_eps: gl.storage.TreeMap[str, gl.storage.DynArray[u256]]
    epochs: gl.storage.TreeMap[u256, EpochRewardPool]
    epoch_ids: gl.storage.DynArray[u256]
    ep_nodes: gl.storage.TreeMap[u256, gl.storage.DynArray[str]]
    enrollments: gl.storage.TreeMap[str, bool]
    v_recs: gl.storage.TreeMap[str, EpochVerificationRecord]
    challenges: gl.storage.TreeMap[str, VerificationChallenge]
    refunds: gl.storage.TreeMap[Address, u256]
    last_rej: gl.storage.TreeMap[Address, str]

    def __init__(self, min_node_bond_wei: u256):
        if min_node_bond_wei == 0:
            raise gl.vm.UserError("min_node_bond_wei must be positive")
        self.min_bond = min_node_bond_wei
        self.min_ch_bond = u256(max(1, int(min_node_bond_wei) // 2))
        self.custody_wei = u256(0)
        self.vault_a_wei = u256(0)
        self.pool_a_wei = u256(0)
        self.res_a_wei = u256(0)
        self.custody_b_wei = u256(0)
        self.node_bonds_wei = u256(0)
        self.chall_bonds_wei = u256(0)
        self.refund_wei = u256(0)

    def _addr(self, a: Address) -> Address:
        return a if isinstance(a, Address) else Address(a)

    def _now(self) -> int:
        try:
            raw = gl.message.raw.get("datetime")
            if isinstance(raw, (int, float)):
                return int(raw)
            if isinstance(raw, str):
                return int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp())
        except Exception:
            pass
        return 0

    def _node(self, nid: str) -> DePINNode:
        if nid not in self.nodes:
            raise gl.vm.UserError("Node not found")
        return self.nodes[nid]

    def _epoch(self, eid: u256) -> EpochRewardPool:
        if eid not in self.epochs:
            raise gl.vm.UserError("Epoch not found")
        return self.epochs[eid]

    def _accept_b(self) -> tuple[Address, u256]:
        s, v = gl.message.sender_address, gl.message.value
        self.custody_wei += v
        self.custody_b_wei += v
        return s, v

    def _credit_b(self, acc: Address, amt: u256) -> None:
        if amt == 0:
            return
        acc = self._addr(acc)
        prev = self.refunds[acc] if acc in self.refunds else u256(0)
        self.refunds[acc] = prev + amt
        self.refund_wei += amt

    def _move_a_to_b(self, acc: Address, amt: u256, reserved: bool) -> None:
        if amt == 0:
            return
        if reserved:
            self.res_a_wei -= amt
        else:
            self.pool_a_wei -= amt
        self.vault_a_wei -= amt
        self.custody_b_wei += amt
        self._credit_b(acc, amt)

    def _soft_fail(self, s: Address, v: u256, reason: str) -> dict:
        s = self._addr(s)
        if v > 0:
            self._credit_b(s, v)
        self.last_rej[s] = reason
        return {"success": False, "reason": reason, "refunded_wei": int(v)}

    def _slash(self, n: DePINNode, ep: EpochRewardPool, slsh: int) -> int:
        act = min(slsh, int(n.bond_wei))
        if act <= 0:
            return 0
        amt = u256(act)
        n.bond_wei -= amt
        self.node_bonds_wei -= amt
        self.custody_b_wei -= amt
        self.vault_a_wei += amt
        self.pool_a_wei += amt
        ep.pool_wei += amt
        n.slsh_wei += amt
        return act

    def _eval(self, n: DePINNode, ep: EpochRewardPool, eid: u256, now_ts: int, avail: int) -> dict:
        ep_id, ep_s, ep_e, now_l = int(eid), int(ep.start_ts), int(ep.end_ts), int(now_ts)
        tgt, bnd = int(n.tgt_bps), int(n.bond_wei)
        hw, reg, url = str(n.hw_id), str(n.reg), str(n.url)
        share = avail // 2 if avail >= 2 else avail
        return gl.eq_principle.prompt_comparative(
            lambda: _evaluate_telemetry_nondet(url, ep_id, ep_s, ep_e, now_l, tgt, bnd, hw, reg, share),
            RULE,
        )

    def _exit_state(self, nid: str) -> dict:
        """Shared exit eligibility check backing both view and write exit paths."""
        if nid not in self.nodes:
            return {"exists": False, "eligible": False, "reason": "Node not found"}
        n = self.nodes[nid]
        if not n.active or n.status == S_EXIT:
            return {
                "exists": True, "node_id": nid, "operator": n.operator.as_hex, "active": False,
                "exit_requested": n.exit_req, "eligible": False, "active_obligated_epochs": 0,
                "pending_challenges": 0, "releasable_bond_wei": 0, "locked_bond_wei": 0, "reason": "Node already exited",
            }
        act_ep, pend_ch = 0, 0
        if nid in self.node_eps:
            for eid in self.node_eps[nid]:
                if eid in self.epochs and self.epochs[eid].status == EP_OPEN:
                    act_ep += 1
                rk = f"{nid}:{int(eid)}"
                if rk in self.challenges and self.challenges[rk].status == CH_OPEN:
                    pend_ch += 1
        elig = (act_ep == 0) and (pend_ch == 0)
        reason = "Active epoch settlement obligation unsettled" if act_ep > 0 else (
            "Pending challenge liability unsettled" if pend_ch > 0 else "ELIGIBLE"
        )
        return {
            "exists": True, "node_id": nid, "operator": n.operator.as_hex, "active": n.active,
            "exit_requested": n.exit_req, "eligible": elig, "active_obligated_epochs": act_ep,
            "pending_challenges": pend_ch, "releasable_bond_wei": int(n.bond_wei) if elig else 0,
            "locked_bond_wei": int(n.bond_wei), "reason": reason,
        }

    def _acct(self) -> dict:
        c, da, dau, dar = int(self.custody_wei), int(self.vault_a_wei), int(self.pool_a_wei), int(self.res_a_wei)
        db, b, cb, r = int(self.custody_b_wei), int(self.node_bonds_wei), int(self.chall_bonds_wei), int(self.refund_wei)
        ra, rb, rt = da - (dau + dar), db - (b + cb + r), c - (da + db)
        return {
            "native_custody_balance": c, "domain_a_vault_balance": da, "domain_a_unallocated_pools": dau,
            "domain_a_reserved_rewards": dar, "domain_a_residue_wei": ra, "domain_b_custody_balance": db,
            "active_node_bonds": b, "active_challenge_bonds": cb, "sponsor_reward_pool": da,
            "total_refundable_balances": r, "domain_b_residue_wei": rb,
            "invariant_holds": (ra == 0 and rb == 0 and rt == 0), "residue_wei": rt,
        }

    def _settle_ep(self, eid: u256, ep: EpochRewardPool) -> None:
        if eid not in self.ep_nodes:
            return
        for nid in self.ep_nodes[eid]:
            rk = f"{nid}:{int(eid)}"
            if int(ep.ch_cnt) > 0 and rk in self.challenges:
                ch = self.challenges[rk]
                if ch.status == CH_OPEN:
                    cb = ch.bond_wei
                    ch.bond_wei, ch.status = u256(0), CH_EXP
                    self.chall_bonds_wei -= cb
                    self._credit_b(ch.challenger, cb)
                    ep.ch_cnt -= u256(1)
            if rk in self.v_recs:
                vr = self.v_recs[rk]
                if not vr.rel:
                    vr.rel = True
                    rew = vr.pend_rew
                    if int(rew) > 0:
                        vr.pend_rew, vr.awd_rew = u256(0), rew
                        ep.res_wei -= rew
                        n = self.nodes[nid]
                        n.rew_wei += rew
                        self._move_a_to_b(n.operator, rew, reserved=True)

    def _withdraw(self) -> dict:
        s = gl.message.sender_address
        if s not in self.refunds or self.refunds[s] == 0:
            return {"success": False, "reason": "Zero refundable balance", "amount": 0}
        amt = self.refunds[s]
        self.refunds[s] = u256(0)
        self.refund_wei -= amt
        self.custody_b_wei -= amt
        self.custody_wei -= amt
        try:
            IEoaRecipient(s).emit_transfer(value=amt)
        except Exception:
            self.refunds[s] = amt
            self.refund_wei += amt
            self.custody_b_wei += amt
            self.custody_wei += amt
            return {"success": False, "reason": "Transfer failed", "amount": 0}
        return {"success": True, "recipient": s.as_hex, "amount": int(amt)}

    @gl.public.view
    def get_custody_accounting_summary(self) -> dict:
        return self._acct()

    @gl.public.view
    def get_contract_accounting(self) -> dict:
        return self._acct()

    @gl.public.view
    def get_node_exit_eligibility(self, node_id: str) -> dict:
        return self._exit_state(node_id)

    @gl.public.view
    def get_node(self, node_id: str) -> dict:
        if node_id not in self.nodes:
            return {"exists": False}
        n, ex = self.nodes[node_id], self._exit_state(node_id)
        return {
            "exists": True, "operator": n.operator.as_hex, "hardware_id": n.hw_id, "region_code": n.reg,
            "target_uptime_bps": int(n.tgt_bps), "telemetry_endpoint_url": n.url, "staked_bond_wei": int(n.bond_wei),
            "registered_at_ts": int(n.reg_ts), "status": n.status, "active": n.active,
            "exit_requested": n.exit_req, "active_obligated_epochs": ex.get("active_obligated_epochs", 0),
            "locked_epoch_id": int(n.lock_ep), "last_verified_epoch": int(n.last_ep),
            "lifetime_rewards_wei": int(n.rew_wei), "lifetime_slashed_wei": int(n.slsh_wei),
        }

    @gl.public.view
    def get_epoch(self, epoch_id: u256) -> dict:
        if epoch_id not in self.epochs:
            return {"exists": False}
        ep = self.epochs[epoch_id]
        return {
            "exists": True, "epoch_id": int(ep.ep_id), "sponsor": ep.sponsor.as_hex,
            "reward_pool_wei": int(ep.pool_wei), "reserved_rewards_wei": int(ep.res_wei),
            "initial_pool_wei": int(ep.init_wei), "start_time_ts": int(ep.start_ts),
            "end_time_ts": int(ep.end_ts), "verification_window_seconds": int(ep.vw_sec),
            "verification_deadline_epoch": int(ep.dl_ts), "challenge_deadline_ts": int(ep.ch_dl_ts),
            "status": ep.status, "settled": ep.settled, "enrolled_node_count": int(ep.enr_cnt),
            "settled_node_count": int(ep.set_cnt), "open_challenge_count": int(ep.ch_cnt),
        }

    @gl.public.view
    def get_verification_record(self, record_key: str) -> dict:
        if record_key not in self.v_recs:
            return {"exists": False}
        vr = self.v_recs[record_key]
        return {
            "exists": True, "node_id": vr.nid, "epoch_id": int(vr.ep_id),
            "observed_uptime_bps": int(vr.obs_bps), "coverage_band": vr.band,
            "evidence_verification_status": vr.ev_st, "telemetry_verified": vr.ver,
            "source_fetch_ok": vr.f_ok, "telemetry_timestamp_epoch": int(vr.ts_ep),
            "telemetry_in_epoch_window": vr.in_win, "payout_eligible": vr.pay_el,
            "slash_triggered": vr.sl_trig, "pending_reward_wei": int(vr.pend_rew),
            "reward_awarded_wei": int(vr.awd_rew), "slash_applied_wei": int(vr.sl_app),
            "settled_at_ts": int(vr.set_ts), "rewards_released": vr.rel,
        }

    @gl.public.view
    def get_challenge(self, record_key: str) -> dict:
        if record_key not in self.challenges:
            return {"exists": False}
        ch = self.challenges[record_key]
        return {
            "exists": True, "record_key": ch.rkey, "node_id": ch.nid, "epoch_id": int(ch.ep_id),
            "challenger": ch.challenger.as_hex, "bond_wei": int(ch.bond_wei), "reason": ch.reason,
            "created_at_ts": int(ch.cr_ts), "status": ch.status,
        }

    @gl.public.view
    def is_node_enrolled(self, node_id: str, epoch_id: u256) -> bool:
        return f"{node_id}:{int(epoch_id)}" in self.enrollments

    @gl.public.view
    def get_refundable_balance(self, account: Address) -> u256:
        acc = self._addr(account)
        return self.refunds[acc] if acc in self.refunds else u256(0)

    @gl.public.view
    def get_last_payable_rejection(self, account: Address) -> str:
        acc = self._addr(account)
        return self.last_rej[acc] if acc in self.last_rej else ""

    @gl.public.write.payable
    def fund_epoch_reward_pool_payable(self, epoch_id: u256, duration_seconds: u256, verification_window_seconds: u256) -> dict:
        """Fund epoch reward pool into Domain A vault; non-trapping soft-fail on bad params."""
        s, v = self._accept_b()
        if v == 0:
            self.last_rej[s] = "Zero funding value"
            return {"success": False, "reason": "Zero funding value", "refunded_wei": 0}
        if int(epoch_id) == 0:
            return self._soft_fail(s, v, "Invalid epoch_id")
        if epoch_id in self.epochs:
            return self._soft_fail(s, v, "Epoch already exists")
        dur, vw = int(duration_seconds), int(verification_window_seconds)
        if dur < MIN_DUR or dur > MAX_DUR:
            return self._soft_fail(s, v, "Epoch duration outside bounds")
        if vw < MIN_VW or vw > MAX_VW:
            return self._soft_fail(s, v, "Verification window outside bounds")
        now_ts = self._now()
        end_ts, dl_ts = now_ts + dur, now_ts + dur + vw
        self.custody_b_wei -= v
        self.vault_a_wei += v
        self.pool_a_wei += v
        self.epochs[epoch_id] = EpochRewardPool(
            ep_id=epoch_id, sponsor=s, pool_wei=v, res_wei=u256(0), init_wei=v, start_ts=u256(now_ts),
            end_ts=u256(end_ts), vw_sec=u256(vw), dl_ts=u256(dl_ts), ch_dl_ts=u256(dl_ts + CH_GRACE),
            status=EP_OPEN, settled=False, enr_cnt=u256(0), set_cnt=u256(0), ch_cnt=u256(0),
        )
        self.epoch_ids.append(epoch_id)
        return {
            "success": True, "epoch_id": int(epoch_id), "funded_wei": int(v),
            "epoch_start_epoch": now_ts, "epoch_end_epoch": end_ts, "verification_deadline_epoch": dl_ts,
        }

    @gl.public.write.payable
    def register_depin_node_payable(
        self, node_id: str, hardware_id: str, region_code: str, target_uptime_bps: u256, telemetry_endpoint_url: str
    ) -> dict:
        """Register hardware node staking native GEN bond in Domain B; soft-fail credits 100 percent."""
        s, v = self._accept_b()
        if not node_id or len(node_id) > 64:
            return self._soft_fail(s, v, "Invalid node_id")
        if node_id in self.nodes:
            return self._soft_fail(s, v, "Node ID already registered")
        chw, creg = _sanitize_untrusted_text(hardware_id, 64), _sanitize_untrusted_text(region_code, 16)
        if not chw or chw != hardware_id or not creg or creg != region_code:
            return self._soft_fail(s, v, "Invalid hardware_id or region_code")
        if not telemetry_endpoint_url.startswith("https://") or len(telemetry_endpoint_url) > 256:
            return self._soft_fail(s, v, "URL must start with https://")
        tgt = int(target_uptime_bps)
        if tgt < MIN_BPS or tgt > MAX_BPS or (tgt % STEP_BPS != 0):
            return self._soft_fail(s, v, "target_uptime_bps must be multiple of 250 in [250, 10000]")
        if v < self.min_bond:
            return self._soft_fail(s, v, "Insufficient bond amount")
        bond = self.min_bond
        surplus = v - bond
        self.node_bonds_wei += bond
        if surplus > 0:
            self._credit_b(s, surplus)
        now_ts = self._now()
        self.nodes[node_id] = DePINNode(
            operator=s, hw_id=chw, reg=creg, tgt_bps=target_uptime_bps, url=telemetry_endpoint_url,
            bond_wei=bond, reg_ts=u256(now_ts), status=S_ACT, active=True, exit_req=False,
            lock_ep=u256(0), last_ep=u256(0), rew_wei=u256(0), slsh_wei=u256(0),
        )
        self.node_ids.append(node_id)
        return {
            "success": True, "node_id": node_id, "staked_bond_wei": int(bond),
            "surplus_refunded_wei": int(surplus), "registered_at_epoch": now_ts,
        }

    @gl.public.write
    def enroll_node_in_epoch(self, node_id: str, epoch_id: u256) -> dict:
        """Enroll active non-exiting node in OPEN epoch prior to epoch_end_epoch."""
        n, ep = self._node(node_id), self._epoch(epoch_id)
        if gl.message.sender_address != n.operator:
            raise gl.vm.UserError("Only node operator can enroll node")
        if not n.active or n.status == S_EXIT or n.exit_req:
            raise gl.vm.UserError("Node exiting or inactive")
        if int(n.bond_wei) == 0:
            raise gl.vm.UserError("Node has no staked bond")
        if ep.status != EP_OPEN:
            raise gl.vm.UserError("Epoch is not OPEN")
        now_ts = self._now()
        if int(n.reg_ts) > int(ep.end_ts) or now_ts > int(ep.end_ts):
            raise gl.vm.UserError("NODE_REGISTERED_AFTER_EPOCH_WINDOW")
        ek = f"{node_id}:{int(epoch_id)}"
        if ek in self.enrollments:
            raise gl.vm.UserError("Node already enrolled in epoch")
        self.enrollments[ek] = True
        n.lock_ep = epoch_id
        ep.enr_cnt += u256(1)
        self.node_eps.get_or_insert_default(node_id).append(epoch_id)
        self.ep_nodes.get_or_insert_default(epoch_id).append(node_id)
        return {"success": True, "node_id": node_id, "epoch_id": int(epoch_id)}

    @gl.public.write
    def verify_node_telemetry_epoch(self, node_id: str, epoch_id: u256) -> dict:
        """Verify telemetry inside (end_ts, dl_ts]; reserve rewards in Domain A."""
        n, ep = self._node(node_id), self._epoch(epoch_id)
        if not n.active or n.status == S_EXIT:
            raise gl.vm.UserError("Node already exited")
        if ep.status != EP_OPEN:
            raise gl.vm.UserError("Epoch already " + ep.status)
        if int(n.reg_ts) > int(ep.end_ts):
            raise gl.vm.UserError("NODE_REGISTERED_AFTER_EPOCH_WINDOW")
        rk = f"{node_id}:{int(epoch_id)}"
        if rk not in self.enrollments:
            raise gl.vm.UserError("Node not enrolled in epoch")
        if rk in self.v_recs:
            raise gl.vm.UserError("Node already verified for this epoch")
        now_ts = self._now()
        if now_ts <= int(ep.end_ts):
            raise gl.vm.UserError("Epoch covered window still active")
        if now_ts > int(ep.dl_ts):
            raise gl.vm.UserError("Verification period expired")

        v = _safe_verdict(self._eval(n, ep, epoch_id, now_ts, int(ep.pool_wei)))
        f_ok, ts_ep, in_win = bool(v["source_fetch_ok"]), int(v["telemetry_timestamp_epoch"]), bool(v["telemetry_in_epoch_window"])
        ev_st, ver, obs_bps, band = str(v["evidence_verification_status"]), bool(v["verified"]), int(v["quantized_uptime_bps"]), str(v["verdict_band"])
        rew, slsh = int(v["reward_wei"]), int(v["slash_wei"])
        if not f_ok or not in_win or not ver or ev_st in (EV_UNAV, EV_STALE):
            ver, obs_bps, rew, slsh = False, 0, 0, 0
        else:
            if not bool(v["payout_eligible"]):
                rew = 0
            if not bool(v["slash_triggered"]) or obs_bps >= int(n.tgt_bps):
                slsh = 0
        act_rew = min(rew, int(ep.pool_wei)) if rew > 0 else 0
        if act_rew > 0:
            ar = u256(act_rew)
            ep.pool_wei -= ar
            ep.res_wei += ar
            self.pool_a_wei -= ar
            self.res_a_wei += ar
        act_slsh = self._slash(n, ep, slsh) if slsh > 0 else 0
        n.last_ep = epoch_id
        n.status = {B_OPT: S_VER, B_STD: S_VER, B_DEG: S_DEG, B_SLSH: S_SLSH}.get(band, S_UNV)
        ep.set_cnt += u256(1)
        self.v_recs[rk] = EpochVerificationRecord(
            nid=node_id, ep_id=epoch_id, obs_bps=u256(obs_bps), band=band, ev_st=ev_st, ver=ver,
            f_ok=f_ok, ts_ep=u256(max(0, ts_ep)), in_win=in_win, pay_el=(act_rew > 0), sl_trig=(act_slsh > 0),
            pend_rew=u256(act_rew), awd_rew=u256(0), sl_app=u256(act_slsh), set_ts=u256(now_ts), rel=False,
        )
        return {
            "node_id": node_id, "epoch_id": int(epoch_id), "source_fetch_ok": f_ok, "telemetry_timestamp_epoch": ts_ep,
            "telemetry_in_epoch_window": in_win, "evidence_verification_status": ev_st, "telemetry_verified": ver,
            "observed_uptime_bps": obs_bps, "coverage_band": band, "payout_eligible": (act_rew > 0),
            "slash_triggered": (act_slsh > 0), "pending_reward_wei": act_rew,
            "reward_awarded_wei": act_rew, "slash_applied_wei": act_slsh,
        }

    @gl.public.write.payable
    def challenge_verification_payable(self, node_id: str, epoch_id: u256, reason: str) -> dict:
        """Challenge verification inside OPEN verification window using Domain B bond."""
        s, v = self._accept_b()
        if v == 0:
            self.last_rej[s] = "Zero challenge bond"
            return {"success": False, "reason": "Zero challenge bond", "refunded_wei": 0}
        if node_id not in self.nodes or epoch_id not in self.epochs:
            return self._soft_fail(s, v, "Node or epoch not found")
        ep = self.epochs[epoch_id]
        if ep.status != EP_OPEN:
            return self._soft_fail(s, v, "Epoch is not OPEN")
        now_ts = self._now()
        if now_ts > int(ep.dl_ts):
            return self._soft_fail(s, v, "Verification period expired")
        rk = f"{node_id}:{int(epoch_id)}"
        if rk not in self.v_recs:
            return self._soft_fail(s, v, "Verification record not found")
        if rk in self.challenges:
            return self._soft_fail(s, v, "Verification already challenged")
        if v < self.min_ch_bond:
            return self._soft_fail(s, v, "Insufficient challenge bond")
        bond = self.min_ch_bond
        surplus = v - bond
        self.chall_bonds_wei += bond
        if surplus > 0:
            self._credit_b(s, surplus)
        ep.ch_cnt += u256(1)
        self.challenges[rk] = VerificationChallenge(
            rkey=rk, nid=node_id, ep_id=epoch_id, challenger=s, bond_wei=bond,
            reason=_sanitize_untrusted_text(reason, 256), cr_ts=u256(now_ts), status=CH_OPEN,
        )
        return {"success": True, "record_key": rk, "challenge_bond_wei": int(bond), "surplus_refunded_wei": int(surplus)}

    @gl.public.write
    def resolve_challenge(self, node_id: str, epoch_id: u256) -> dict:
        """Resolve OPEN challenge via consensus recheck and route 100 percent of challenge bond."""
        rk = f"{node_id}:{int(epoch_id)}"
        if rk not in self.challenges:
            raise gl.vm.UserError("Challenge not found")
        ch = self.challenges[rk]
        if ch.status != CH_OPEN:
            raise gl.vm.UserError("Challenge already resolved")
        ep, n, vr = self.epochs[epoch_id], self.nodes[node_id], self.v_recs[rk]
        re = _safe_verdict(self._eval(n, ep, epoch_id, self._now(), int(ep.pool_wei) + int(vr.pend_rew)))
        re_b, re_bps = str(re["verdict_band"]), int(re["quantized_uptime_bps"])
        re_ok = bool(re["source_fetch_ok"]) and bool(re["telemetry_in_epoch_window"]) and bool(re["verified"]) and str(re["evidence_verification_status"]) not in (EV_UNAV, EV_STALE)
        re_sl = int(re["slash_wei"]) if re_ok else 0
        upheld = (int(vr.pend_rew) > 0 and not (re_ok and bool(re["payout_eligible"]))) or (re_ok and re_b == B_SLSH and int(vr.sl_app) == 0)
        cb = ch.bond_wei
        ch.bond_wei = u256(0)
        self.chall_bonds_wei -= cb
        ep.ch_cnt -= u256(1)
        if upheld:
            ch.status = CH_UP
            cw = vr.pend_rew
            if int(cw) > 0:
                vr.pend_rew, vr.pay_el = u256(0), False
                ep.res_wei -= cw
                ep.pool_wei += cw
                self.res_a_wei -= cw
                self.pool_a_wei += cw
            if re_b == B_SLSH and re_bps < int(n.tgt_bps) and re_sl > int(vr.sl_app):
                vr.sl_app += u256(self._slash(n, ep, re_sl - int(vr.sl_app)))
                vr.sl_trig = (int(vr.sl_app) > 0)
                n.status = S_SLSH
            vr.obs_bps, vr.band, vr.ev_st = u256(re_bps), re_b, str(re["evidence_verification_status"])
            self._credit_b(ch.challenger, cb)
            return {"success": True, "status": CH_UP, "challenger_bond_refunded": int(cb)}
        ch.status = CH_REJ
        self.custody_b_wei -= cb
        self.vault_a_wei += cb
        self.pool_a_wei += cb
        ep.pool_wei += cb
        return {"success": True, "status": CH_REJ, "forfeited_to_pool_wei": int(cb)}

    @gl.public.write
    def finalize_epoch(self, epoch_id: u256) -> dict:
        """Finalize OPEN epoch, release rewards, refund unallocated pool, unlock node bonds."""
        ep = self._epoch(epoch_id)
        if ep.status != EP_OPEN:
            raise gl.vm.UserError("Epoch already " + ep.status)
        now_ts = self._now()
        if now_ts <= int(ep.end_ts):
            raise gl.vm.UserError("Epoch covered window still active")
        all_set = int(ep.enr_cnt) > 0 and int(ep.set_cnt) >= int(ep.enr_cnt)
        if now_ts <= int(ep.dl_ts) and not all_set:
            raise gl.vm.UserError("Verification period still active with unsettled nodes")
        if int(ep.ch_cnt) > 0 and now_ts <= int(ep.ch_dl_ts):
            raise gl.vm.UserError("Open challenges pending resolution")
        self._settle_ep(epoch_id, ep)
        rem = ep.pool_wei
        if int(rem) > 0:
            ep.pool_wei = u256(0)
            self._move_a_to_b(ep.sponsor, rem, reserved=False)
        ep.status, ep.settled = EP_FIN, True
        return {"success": True, "epoch_id": int(epoch_id), "status": EP_FIN, "sponsor_remainder_wei": int(rem)}

    @gl.public.write
    def claim_expired_epoch_refund(self, epoch_id: u256) -> dict:
        """Refund unallocated pool to sponsor after dl_ts and transition to REFUNDED."""
        ep = self._epoch(epoch_id)
        s = gl.message.sender_address
        if s != ep.sponsor:
            raise gl.vm.UserError("Only epoch sponsor can claim refund")
        if ep.status != EP_OPEN:
            raise gl.vm.UserError("Epoch already " + ep.status)
        now_ts = self._now()
        if now_ts <= int(ep.dl_ts):
            raise gl.vm.UserError("Verification period not yet expired")
        if int(ep.ch_cnt) > 0 and now_ts <= int(ep.ch_dl_ts):
            raise gl.vm.UserError("Open challenges pending resolution")
        self._settle_ep(epoch_id, ep)
        rem = ep.pool_wei
        ep.pool_wei, ep.status, ep.settled = u256(0), EP_REF, True
        if int(rem) > 0:
            self._move_a_to_b(s, rem, reserved=False)
        return {"success": True, "epoch_id": int(epoch_id), "status": EP_REF, "refunded_wei": int(rem)}

    @gl.public.write
    def request_node_exit(self, node_id: str) -> dict:
        """Phase 1 exit: mark exit_requested = True to block future epochs while locking bond until settled."""
        n = self._node(node_id)
        if gl.message.sender_address != n.operator:
            raise gl.vm.UserError("Only node operator can exit")
        if not n.active or n.status == S_EXIT:
            raise gl.vm.UserError("Node already exited")
        n.exit_req = True
        ex = self._exit_state(node_id)
        return {
            "success": True, "node_id": node_id, "exit_requested": True, "eligible": ex["eligible"],
            "active_obligated_epochs": ex["active_obligated_epochs"], "pending_challenges": ex["pending_challenges"],
        }

    @gl.public.write
    def deregister_depin_node(self, node_id: str) -> dict:
        """Phase 2 exit: strictly blocked while obligated epochs or challenges remain open; releases bond once."""
        n = self._node(node_id)
        if gl.message.sender_address != n.operator:
            raise gl.vm.UserError("Only node operator can exit")
        ex = self._exit_state(node_id)
        if not ex["eligible"]:
            raise gl.vm.UserError(ex["reason"])
        rem = n.bond_wei
        n.bond_wei, n.lock_ep = u256(0), u256(0)
        n.exit_req, n.active, n.status = True, False, S_EXIT
        if rem > 0:
            self.node_bonds_wei -= rem
            self._credit_b(n.operator, rem)
        return {"success": True, "node_id": node_id, "operator": n.operator.as_hex, "released_bond_wei": int(rem), "status": S_EXIT}

    @gl.public.write
    def withdraw_refund(self) -> dict:
        return self._withdraw()

    @gl.public.write
    def claim_refundable_balance(self) -> dict:
        return self._withdraw()

    @gl.public.write
    def withdraw_refundable_balance(self) -> dict:
        return self._withdraw()
