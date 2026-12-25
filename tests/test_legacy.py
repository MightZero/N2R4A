import json
from pathlib import Path
import struct
import tempfile
import unittest

from n2r4a.config import ProjectConfig, sync_runtime_template
from n2r4a.exporters.legacy import MARKER, _string, records
from n2r4a.audit import audit_project, scan_engine_gaps


def integer(n):
    return struct.pack("<i", n)


def field(raw, assigned=True, expression=""):
    return raw + integer(assigned) + _string("") + bytes(8) + _string(expression) + integer(0)


def command(cls, params=b"", line=0):
    return (bytes(8) + _string(cls) + MARKER + field(integer(0), False)
            + field(_string(""), False) + _string("Intro") + integer(line) + integer(0) + params)


class LegacyTests(unittest.TestCase):
    def test_lists_and_explicit_false(self):
        names = integer(1) + _string("Panel") + integer(1)
        raw = command("HideUI", field(names) + field(integer(0)) + field(struct.pack("<f", .25)))
        raw += command("Stop",line=1)
        events = dict(records(raw, "Intro"))
        self.assertEqual(events["Intro:E0000"]["params"],
                         {"UINames":["Panel"],"AllowToggle":False,"Duration":.25})
        self.assertEqual(events["Intro:E0001"]["line"],1)

    def test_dynamic_and_empty_string_distinguished(self):
        raw = command("PlayMovie",field(_string(""),False,"{clip}") + field(bytes(4),False))
        ev = dict(records(raw,"Intro"))["Intro:E0000"]
        self.assertEqual(ev["params"]["MovieName"]["expr"],"{clip}")
        self.assertNotIn("Duration",ev["params"])

    def test_unknown_truncated_or_wrong_layout_rejected(self):
        for raw in (command("FutureCommand"),command("Stop")[:-1],command("Stop")+b"junk",b""):
            with self.subTest(size=len(raw)),self.assertRaises(ValueError):
                dict(records(raw,"Intro"))

    def test_collect_file_errors_without_losing_valid_neighbours(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = ProjectConfig("Demo",root/"unity",root/"qa",root/"port",root/"sdk")
            sync_runtime_template(cfg)
            cfg.renpy_events_dir.mkdir(exist_ok=True)
            for name,content in {
                "Empty":"[]","Broken":"{","Duplicate":'{"a":1,"a":2}',
                "Bad":'{"a":null,"b":{"cls":"ShowUI","params":{"UINames":42}}}',
                "Valid":json.dumps({"Valid:E0000":{"cls":"Stop","line":0}}),
            }.items():
                (cfg.renpy_events_dir/(name+".json")).write_text(content,"utf8")
            gaps = scan_engine_gaps(cfg)
            self.assertFalse(gaps["ok"])
            self.assertEqual(gaps["total_events"],1)
            audit = audit_project(cfg)
            self.assertFalse(audit["clean"])
            for token in ("Empty.json","Broken.json","duplicate JSON key","invalid event","invalid UINames"):
                self.assertIn(token, "\n".join(audit["problems"]))

    def test_export_failure_and_raw_fallback_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = ProjectConfig("Demo",root/"unity",root/"qa",root/"port",root/"sdk")
            sync_runtime_template(cfg)
            cfg.renpy_events_dir.mkdir(exist_ok=True)
            (cfg.renpy_data_dir/"export_diagnostics.json").write_text(
                '{"ok":false,"errors":["bad resource"],"warnings":["fallback"]}',"utf8")
            (cfg.renpy_events_dir/"Intro.json").write_text(
                '{"Intro:E0000":{"cls":"Skip","params":{"_raw":["1"]}}}',"utf8")
            audit = audit_project(cfg)
            self.assertIn("Export: bad resource",audit["problems"])
            self.assertIn("Export: fallback",audit["warnings"])
            self.assertIn("raw arguments","\n".join(audit["warnings"]))
            self.assertEqual(audit["coverage"]["Skip"]["status"],"placeholder")

