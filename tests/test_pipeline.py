import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from n2r4a.config import ProjectConfig, sync_runtime_template
from n2r4a.audit import audit_project, scan_engine_gaps
from n2r4a.transpiler import emit_story_scripts
from n2r4a.qa import compare_states
from n2r4a.transpiler.commands import choice_text_to_renpy, assignment_to_python
from n2r4a.exporters.events import export_events
from n2r4a.transpiler.script import ScriptEvent, ScriptFlowNode, ParsedScript


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = ProjectConfig("tiny", self.root/"unity", self.root/"qa", self.root/"port", self.root/"sdk")
        sync_runtime_template(self.cfg)

    def put(self, name, commands):
        events = self.cfg.renpy_events_dir
        events.mkdir(exist_ok=True)
        (events/(name+".json")).write_text(json.dumps({
            f"{name}:E{i:04}": dict(cls=cls, params=params, line=i) for i,(cls,params) in enumerate(commands)
        }), "utf8")

    def test_replay_rejects_late_start(self):
        from n2r4a.qa.capture import capture
        self.put("Intro", [("PrintText", {"Text": "Test"})])
        with self.assertRaisesRegex(ValueError, "Replay start"):
            capture(self.cfg, "Intro", "Intro:E0000", self.root/"out", from_line=1)

    def test_replay_cleanup_after_sdk_failure(self):
        from n2r4a.qa.capture import capture
        self.put("Intro", [("Wait", {}), ("PrintText", {"Text": "Test"})])
        def fail(*args, **kwargs):
            script, = self.cfg.renpy_game_dir.glob("n2r4a_check_*.rpy")
            self.assertIn("n2r4a_replay_frame('Intro:E0001', 1)", script.read_text("utf8"))
            script.with_suffix(".rpyc").touch()
            raise RuntimeError("SDK failed")
        with patch("n2r4a.qa.capture.subprocess.run", side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, "SDK failed"):
                capture(self.cfg, "Intro", "Intro:E0001", self.root/"out", from_line=1)
        self.assertFalse(list(self.cfg.renpy_game_dir.glob("n2r4a_check_*")))

    def test_semantic_warnings(self):
        self.put("Intro", [("ModifyCharacter", {"IdAndAppearance":{"name":"Actor"}})])
        (self.cfg.renpy_game_dir / "adapter/stub.rpy").write_text("init python:\n    def ignore(p):\n        return True\n", "utf8")
        report = audit_project(self.cfg)
        self.assertFalse(report["clean"])
        self.assertTrue(any("placeholder handler" in w for w in report["warnings"]))
        self.assertTrue(any("no Visible" in w for w in report["warnings"]))

    def test_empty_project_fails(self):
        self.assertFalse(audit_project(self.cfg)["ok"])
        self.assertFalse(scan_engine_gaps(self.cfg)["ok"])
        self.assertFalse(emit_story_scripts(self.cfg)["ok"])

    def test_profile_independent_flow(self):
        self.put("Intro", [("SetCustomVariable", {"Expression":"points+=1"}),
                           ("Gosub", {"Path":{"name":"Other"}}), ("Stop",{})])
        self.put("Other", [("PrintText", {"Text":"Hello {name}"}), ("Return",{})])
        self.assertTrue(emit_story_scripts(self.cfg)["ok"])
        self.assertTrue(audit_project(self.cfg)["ok"])
        result = (self.cfg.renpy_story_dir/"pk_Intro.rpy").read_text("utf8")
        self.assertIn("call pk_Other__entry", result)
        self.assertIn("$ points += 1", result)
        self.assertFalse(emit_story_scripts(self.cfg, ["Typo"])["ok"])

    def test_typed_label_roundtrip(self):
        scripts = self.root/"scripts"
        scripts.mkdir()
        (scripts/"tiny.bundle").touch()
        script = ParsedScript("tiny.bundle", "Tiny")
        script.events.append(ScriptEvent(0, "Tiny:E0000", 0, "Goto", [], [], [], 0, "Tiny",
                                         params={"Path":{"value":"done"}}))
        script.nodes.extend([ScriptFlowNode("event", 0, event_index=0, cls="Goto"),
                             ScriptFlowNode("label", 9, name="done")])
        with patch("n2r4a.exporters.events.parse_bundle", return_value=script):
            export_events(self.root, self.cfg.renpy_data_dir)
        self.assertTrue(emit_story_scripts(self.cfg)["ok"])
        self.assertIn("jump pk_Tiny__L9", (self.cfg.renpy_story_dir/"pk_Tiny.rpy").read_text("utf8"))

    def test_unresolved(self):
        self.put("Intro", [("Goto", {"Path":{"name":"Missing"}})])
        self.assertFalse(emit_story_scripts(self.cfg)["ok"])

    def test_recursive_audit_and_adapter(self):
        self.put("Intro", [("MyAction", {})])
        adapter = self.cfg.renpy_game_dir / "adapter/game_adapter.rpy"
        adapter.write_text('default bonus = 2\ninit python:\n    nani_register_custom_cmd("MyAction", handler)\n', "utf8")
        sync_runtime_template(self.cfg)
        self.assertTrue(scan_engine_gaps(self.cfg)["ok"])
        emit_story_scripts(self.cfg)
        with (self.cfg.renpy_story_dir/"pk_Intro.rpy").open("a", encoding="utf8") as f:
            f.write('narrator "[bonus]"\n$ x+ = 1\njump missing\n')
        result = audit_project(self.cfg)
        self.assertEqual(result["errors"], 2)

    def test_camera_delta(self):
        result = compare_states({"camera":{"offset":[1,2,0], "zoom":0.1}},
                                {"camera":{"x":2,"y":1, "zoom":0.25}})
        self.assertEqual(result["camera"]["renpy_minus_unity"], dict(x=1,y=-1,zoom=0.15))

    def test_interpolation(self):
        self.assertEqual(choice_text_to_renpy("{name}"), "[name]")
        self.assertEqual(assignment_to_python("points += 1"), ["$ points += 1"])

    def test_unity_readonly(self):
        config = self.root/"config.json"
        config.write_text(json.dumps(dict(unity_game_dir="original", renpy_project_dir="original/port",
                                          renpy_sdk_dir="sdk")), "utf8")
        with self.assertRaises(ValueError):
            ProjectConfig.load(config)


    def test_missing_files_and_transparent_frame(self):
        from PIL import Image
        from n2r4a.qa import compare_images
        self.put("Tiny", [("Stop", {})])
        emit_story_scripts(self.cfg)
        (self.cfg.renpy_data_dir / "unity_audio_index.json").write_text('{"tap":"audio/missing.ogg"}', "utf8")
        self.assertEqual(audit_project(self.cfg)["missing_assets"], ["audio/missing.ogg"])
        blank = self.root / "empty.png"
        Image.new("RGBA", (8, 8)).save(blank)
        with self.assertRaises(ValueError):
            compare_images(blank, blank, self.root)

    def test_slice_boundaries_are_replaced(self):
        self.put("Entry", [("Goto", {"Path":{"name":"Other"}})])
        self.put("Other", [("Stop", {})])
        result = emit_story_scripts(self.cfg, ["Entry"])
        self.assertEqual(result["external"], ["Other"])
        self.assertTrue(audit_project(self.cfg)["ok"])
        self.assertTrue(emit_story_scripts(self.cfg)["ok"])
        self.assertTrue(audit_project(self.cfg)["ok"])
        self.assertNotIn("slice boundary", (self.cfg.renpy_story_dir/"00_n2r4a.rpy").read_text("utf8"))
