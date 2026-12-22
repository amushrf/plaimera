"""BLE peer behavior: canonical events, the physical fixture, GATT content and timing samples.

Canonical identity of an attribute is its service/characteristic UUID path from
the contract, never a handle. Canonicalization removes only the declared
nuisance fields (timestamps, binding and origin labels).

  temp_period    spacing of consecutive TEMP notifications within a session
  start_latency  TEMP subscription to the first TEMP notification
"""
from __future__ import annotations

import json
import pathlib
import statistics
from typing import Iterable, Optional

from plaimera.domain.models import Episode
from plaimera.stages.migrate.verify.a10_behavior import BehaviorComparator

BEHAVIOR_EVENTS = ("adv", "connect", "read", "subscribe", "unsubscribe", "notify", "disconnect")


def gatt_from_log(cmdlog: Optional[pathlib.Path]) -> dict:
    """GATT database and advertising content an application created, from its command log."""
    out = {"services": [], "chars": [], "adv": []}
    if cmdlog is None or not pathlib.Path(cmdlog).exists():
        return out
    for line in pathlib.Path(cmdlog).read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        cmd, a = rec.get("cmd"), rec.get("args", {})
        if rec.get("status") not in (0, None):
            continue
        if cmd in ("aci_gatt_add_service", "aci_gatt_add_serv"):
            out["services"].append({"uuid": a["uuid"], "records": a["records"]})
        elif cmd == "aci_gatt_add_char":
            c = {k: a[k] for k in ("uuid", "len", "props", "perm", "evt_mask", "key", "variable")}
            if c not in out["chars"]:
                out["chars"].append(c)
        elif cmd == "aci_gap_set_discoverable":
            adv = {k: a[k] for k in ("name", "uuids", "own_addr", "imin", "imax", "type")}
            if adv not in out["adv"]:
                out["adv"].append(adv)
    return out


def temp_period(episodes: Iterable[Episode]) -> list:
    out=[]
    for e in episodes:
        last={};samples=[]
        for rec in e.peer_events():
            if rec.get("event")=="notify" and rec.get("char")=="TEMP":
                session=rec.get("session")
                if session in last:
                    delta=(int(rec["t"])-last[session]) & 0xffffffff
                    if delta<10000:samples.append(float(delta))
                last[session]=int(rec["t"])
            elif rec.get("event")=="unsubscribe":last.pop(rec.get("session"),None)
        if samples:out.append(statistics.median(samples))
    return out

def start_latency(episodes: Iterable[Episode]) -> list:
    out=[]
    for e in episodes:
        sub={};samples=[]
        for rec in e.peer_events():
            session=rec.get("session")
            if rec.get("event")=="subscribe" and rec.get("char")=="TEMP":sub[session]=int(rec["t"])
            elif rec.get("event")=="notify" and rec.get("char")=="TEMP" and session in sub:
                samples.append(float((int(rec["t"])-sub.pop(session)) & 0xffffffff))
        if samples:out.append(statistics.median(samples))
    return out


class BleBehavior(BehaviorComparator):
    def __init__(self, contract: dict):
        self.fixture=dict(contract.get("physical_fixture",{}))
        self.paths = {name: f"svc:{contract['service_uuid']}/chr:{c['uuid']}"
                      for name, c in contract["characteristics"].items()}

    def interface(self, episodes: list) -> dict:
        return gatt_from_log(episodes[0].cmdlog) if episodes and episodes[0].cmdlog else {}

    def canonicalize_peer_events(self, episode: Episode, permitted: Iterable[dict] = ()) -> tuple:
        renames = {}
        for d in permitted:
            if d.get("kind") == "behavior":
                renames[(d["event"], str(d["target"]))] = str(d["legacy"])
        out = []
        physical=episode.origin=="hil" and bool(self.fixture)
        emitted={}
        for rec in episode.peer_events():
            ev = rec.get("event")
            if ev not in BEHAVIOR_EVENTS:
                continue
            value = str(rec.get("value", ""))
            session=rec.get("session",0)
            if physical:
                if ev=="subscribe":emitted[session]=0
                if ev=="read" and rec.get("char")=="TEMP":value="<validated fixture temperature>"
                if ev=="notify" and rec.get("char")=="TEMP":
                    emitted[session]=emitted.get(session,0)+1
                    if emitted[session]>int(self.fixture["compare_notifications_per_window"]):continue
                    value="<validated cyclic fixture temperature>"
            value = renames.get((ev, value), value)
            out.append((rec.get("session", 0), ev, self.paths.get(rec.get("char", ""), rec.get("char", "")),
                        value))
        return tuple(out)

    def physical_failures(self,episode):
        if episode.origin!="hil" or not self.fixture:return []
        errors=[];windows={};allowed=self.fixture["payloads"];lo,hi=self.fixture["cadence_ms"];minimum=self.fixture["minimum_per_subscription"]
        def finish(session):
            if session in windows:
                xs=windows.pop(session)
                if len(xs)<minimum:errors.append("fewer than required notifications in subscription window")
        for rec in episode.peer_events():
            ev=rec.get("event");session=rec.get("session",0);value=rec.get("value","")
            if ev=="subscribe":finish(session);windows[session]=[]
            elif ev in ("unsubscribe","disconnect"):finish(session)
            elif ev=="read" and rec.get("char")=="TEMP" and value not in allowed:errors.append("invalid fixture read payload")
            elif ev=="notify" and rec.get("char")=="TEMP":
                if session not in windows:errors.append("notification outside a subscription window");continue
                xs=windows[session]
                if value not in allowed:errors.append("invalid fixture notification payload")
                if xs:
                    last,t=xs[-1]
                    if last in allowed and value in allowed and allowed[(allowed.index(last)+1)%len(allowed)]!=value:errors.append("fixture order/duplicate violation")
                    if not lo<=int(rec["t"])-t<=hi:errors.append("fixture notification cadence violation")
                xs.append((value,int(rec["t"])))
        for session in list(windows):finish(session)
        return errors
