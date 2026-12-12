"""The GitHub Action metadata (action.yml) stays valid for the Marketplace and consistent with its steps."""
import re
import unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parent.parent / "action.yml"
# The colors GitHub accepts in `branding.color` (Actions metadata syntax reference)
COLORS = {"white", "black", "yellow", "blue", "green", "orange", "red", "purple", "gray-dark"}

try:
    import yaml
except ImportError:  # the core package has no dependencies; the text checks below still run
    yaml = None


def _text() -> str:
    return ACTION.read_text(encoding="utf-8")


def _declared_inputs(text: str) -> set[str]:
    block = re.search(r"^inputs:\n(.*?)^\S", text, re.S | re.M).group(1)
    return set(re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", block, re.M))


class ActionMetadataTest(unittest.TestCase):
    def test_every_input_used_is_declared(self):
        text = _text()
        declared = _declared_inputs(text)
        used = set(re.findall(r"inputs\.([A-Za-z0-9_-]+)", text))
        self.assertTrue(used, "no inputs.* references found")
        self.assertEqual(used - declared, set(), "inputs used in runs but not declared")
        self.assertEqual(declared - used, set(), "inputs declared but never used")

    def test_every_step_output_used_is_written(self):
        text = _text()
        for name in re.findall(r"steps\.run\.outputs\.([A-Za-z0-9_-]+)", text):
            self.assertRegex(text, rf'"{re.escape(name)}="', f"output {name} is never written to GITHUB_OUTPUT")

    def test_marketplace_description_and_branding(self):
        text = _text()
        desc = re.search(r'^description:\s*"(.*)"\s*$', text, re.M).group(1)
        self.assertLessEqual(len(desc), 125, "the Marketplace rejects descriptions over 125 characters")
        self.assertIn("migration or upgrade", desc)
        self.assertNotRegex(desc.lower(), r"self-healing|ai fix")
        self.assertRegex(text, r'(?m)^name:\s*"fixwitness"\s*$')
        color = re.search(r'^  color:\s*"(.*)"', text, re.M).group(1)
        self.assertIn(color, COLORS)

    def test_verdict_output_lists_every_verdict(self):
        text = _text()
        desc = re.search(r"^  verdict:\n    description:\s*\"(.*)\"", text, re.M).group(1)
        for verdict in ("PASS", "REVIEW", "FAIL", "INCONCLUSIVE"):
            self.assertIn(verdict, desc)

    def test_fixwitness_is_installed_from_the_action_checkout(self):
        text = _text()
        self.assertIn('pkgs=("$ACTION_PATH")', text)
        self.assertNotRegex(text, r"pip install[^\n]*\bfixwitness\b")

    def test_actions_are_pinned_to_a_major_version(self):
        for ref in re.findall(r"uses:\s*(\S+)", _text()):
            self.assertRegex(ref, r"^actions/[a-z-]+@v\d+$")

    @unittest.skipIf(yaml is None, "PyYAML is not installed")
    def test_yaml_structure(self):
        data = yaml.safe_load(_text())
        self.assertEqual(data["runs"]["using"], "composite")
        self.assertEqual(set(data["inputs"]), _declared_inputs(_text()))
        for step in data["runs"]["steps"]:
            self.assertTrue("uses" in step or "run" in step, step)
            if "run" in step:
                self.assertEqual(step.get("shell"), "bash", step.get("name"))
        for name, spec in data["inputs"].items():
            self.assertTrue(spec.get("description"), name)
            self.assertIsInstance(spec.get("default"), str, name)
        self.assertEqual(set(data["branding"]), {"icon", "color"})


    def test_offline_input_skips_network_steps(self):
        text = _text()
        self.assertIn("offline", _declared_inputs(text))
        self.assertIn("FP_OFFLINE", text)
        self.assertIn("--no-network", text)
        self.assertIn("inputs.offline != 'true'", text)  # the PR comment step is skipped offline
        self.assertIn("FIXWITNESS_ENTRY: action", text)  # proofs written by the Action say tool=action


if __name__ == "__main__":
    unittest.main()
