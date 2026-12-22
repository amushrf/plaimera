"""How this case reads its ACI command logs for the CPU2 replay model (A8).

A stimulus is an ACI command from the application (with its arguments), a peer
event (connect, CCCD write, disconnect) or a template command. Each handle a
successful add command returned is bound to the UUID it was created for, so a
later update or CCCD write is keyed by UUID, not by number. The state is
(advertising, connected). Database building is keyed by its arguments, so a
partly migrated binding that has created only the service still replays.

The reference traces come from the probe application on the host model
(source/host/probe_wb.c), which shares no code with the reference binding. They
say nothing about the real CPU2 firmware, the controller or RF behavior.
"""
from __future__ import annotations

import json
from typing import Optional

from plaimera.stages.migrate.verify.a08_replay import ReplayRules


class AciRules(ReplayRules):
    initial = {"adv": False, "connected": False}
    effects = {
        "aci_gap_set_discoverable": {"adv": True},
        "template:Adv_Request": {"adv": True},
        "aci_gap_set_non_discoverable": {"adv": False},
        "peer:connect": {"adv": False, "connected": True},
        "peer:disconnect": {"adv": False, "connected": False},
    }

    def normalize(self, session, rec: dict) -> Optional[tuple]:
        """Stimulus key of one log record; None for response records."""
        if "response" in rec:
            return None
        if "peer" in rec:
            if rec["peer"] == "cccd":
                return ("peer:cccd", session.handles.get(rec["args"]["char"], f"h{rec['args']['char']}"),
                        rec["args"]["value"])
            return (f"peer:{rec['peer']}",)
        name, a = rec["cmd"], rec.get("args", {})
        if name in ("aci_gatt_add_service", "aci_gatt_add_serv"):
            return (name, a["uuid"], a["records"], a["uuid_type"], a["type"])
        if name == "aci_gatt_add_char":
            return (name, session.handles.get(a["service"], f"h{a['service']}"), a["uuid"], a["len"],
                    a["props"], a["perm"], a["evt_mask"], a["key"], a["variable"])
        if name == "aci_gatt_update_char_value":
            return (name, session.handles.get(a["char"], f"h{a['char']}"), a["offset"],
                    len(a["value"]) // 2)
        if name == "aci_gap_set_discoverable":
            return (name, a["type"], a["name"], a["uuids"], a["own_addr"], a["filter"],
                    a["imin"], a["imax"])
        return (name,) + tuple(sorted((k, json.dumps(v)) for k, v in a.items()))

    def note_response(self, session, rec: dict, last_key: Optional[tuple]) -> None:
        if last_key is None:
            return
        h = rec["args"]["handle"]
        if last_key[0] in ("aci_gatt_add_service", "aci_gatt_add_serv"):
            session.handles[h] = "svc:" + last_key[1]
        elif last_key[0] == "aci_gatt_add_char":
            session.handles[h] = "chr:" + last_key[2]
