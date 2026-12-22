import json
import pathlib
import tempfile
import unittest

from tests import ble_checks

from plaimera.stages.migrate.verify.a08_replay import ReplayModel, replay_log
from plaimera.domain.models import Blocked, sha256_file

SCOPE = {"binding": "stm32wb", "contract": "TDM-1"}


def cmd(command, status=0, **args):
    return {"cmd": command, "status": status, "args": args}


TRACE = [
    cmd("aci_gatt_add_service", uuid="aa", records=7, uuid_type=2, type=1),
    {"response": "aci_gatt_add_service", "args": {"handle": 12}},
    cmd("aci_gatt_add_char", service=12, uuid="bb", len=2, props=18, perm=0, evt_mask=1, key=16, variable=0),
    {"response": "aci_gatt_add_char", "args": {"handle": 13}},
    cmd("aci_gatt_update_char_value", service=12, char=13, offset=0, value="0000"),
    cmd("aci_gap_set_discoverable", 0x0c, type=0, name="N", uuids="07aa", own_addr=0, filter=0,
        imin=128, imax=160),
    cmd("aci_gap_set_discoverable", type=0, name="N", uuids="07aa", own_addr=0, filter=0,
        imin=128, imax=160),
    {"peer": "connect", "args": {}},
    {"peer": "cccd", "args": {"char": 13, "value": 1}},
    cmd("aci_gatt_update_char_value", service=12, char=13, offset=0, value="0100"),
]


def write(path, recs):
    path.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    return path


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        ref = write(self.tmp / "ref.jsonl", TRACE)
        self.model = ReplayModel.build_replay([{"path": ref, "sha256": sha256_file(ref),
                                                "origin": "host_model", "scope": SCOPE}], ble_checks("replay").AciRules())

    def test_reference_replays(self):
        self.assertEqual(replay_log(self.tmp / "ref.jsonl", self.model, SCOPE)["status"], "PASS")

    def test_handles_are_remapped_by_uuid(self):
        recs = [dict(r) for r in TRACE]
        recs[1] = {"response": "aci_gatt_add_service", "args": {"handle": 40}}
        recs[2] = cmd("aci_gatt_add_char", service=40, uuid="bb", len=2, props=18, perm=0,
                      evt_mask=1, key=16, variable=0)
        recs[3] = {"response": "aci_gatt_add_char", "args": {"handle": 41}}
        recs[4] = cmd("aci_gatt_update_char_value", service=40, char=41, offset=0, value="0000")
        recs = recs[:5]
        self.assertEqual(replay_log(write(self.tmp / "h.jsonl", recs), self.model, SCOPE)["status"], "PASS")

    def test_unrecorded_arguments_block(self):
        recs = [dict(r) for r in TRACE[:2]] + [cmd("aci_gatt_add_char", service=12, uuid="bb", len=2,
                                                   props=2, perm=0, evt_mask=1, key=16, variable=0)]
        r = replay_log(write(self.tmp / "u.jsonl", recs), self.model, SCOPE)
        self.assertEqual(r["status"], "BLOCKED")

    def test_refused_request_leaves_state(self):
        # a refused set_discoverable keeps adv=False, so connecting next is not in the model
        recs = TRACE[:6] + [{"peer": "connect", "args": {}}]
        r = replay_log(write(self.tmp / "s.jsonl", recs), self.model, SCOPE)
        self.assertEqual(r["status"], "BLOCKED")

    def test_unrecorded_status_blocks(self):
        recs = TRACE[:4] + [cmd("aci_gatt_update_char_value", 0x64, service=12, char=13, offset=0,
                                value="0000")]
        self.assertEqual(replay_log(write(self.tmp / "st.jsonl", recs), self.model, SCOPE)["status"],
                         "BLOCKED")

    def test_changed_trace_is_refused(self):
        ref = self.tmp / "ref.jsonl"
        digest = sha256_file(ref)
        ref.write_text(ref.read_text() + "\n")
        with self.assertRaises(Blocked):
            ReplayModel.build_replay([{"path": ref, "sha256": digest, "origin": "host_model",
                                       "scope": SCOPE}], ble_checks("replay").AciRules())


if __name__ == "__main__":
    unittest.main()
