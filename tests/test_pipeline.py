import importlib.util, json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "pipeline_changes"))
from fixwitness import pipeline
from pipeline_cases import CASES, P, m

HAS_SQLGLOT = importlib.util.find_spec("sqlglot") is not None


@unittest.skipUnless(HAS_SQLGLOT, "needs sqlglot")
class PipelineTests(unittest.TestCase):
    def test_every_benchmark_case_gets_its_label(self):
        for c in CASES:
            rep = pipeline.analyze(c["old"], c["new"])
            kinds = {f.kind for f in rep.findings}
            self.assertEqual(rep.verdict, c["expect"], c["id"])
            self.assertTrue(c.get("kinds", set()) <= kinds, c["id"])
            self.assertFalse(c.get("absent", set()) & kinds, c["id"])

    def test_reach_and_not_compared(self):
        old = P(m("a"), m("b", deps=["a"]), m("c", deps=["b"]))
        new = P(m("a", "select id from raw"), m("b", deps=["a"]), m("c", deps=["b"]))
        rep = pipeline.analyze(old, new, compared=["c"])
        self.assertEqual(rep.affected["a"], ["b", "c"])
        self.assertEqual(rep.not_compared, ["a", "b"])
        self.assertIn("a", rep.to_dict()["affected"])

    def test_reader_that_stopped_using_the_column_is_not_flagged(self):
        old = P(m("a", "select id, amt from raw"), m("b", "select id from a", ["a"]))
        new = P(m("a", "select id from raw"), m("b", "select id from a", ["a"]))
        kinds = {f.kind for f in pipeline.analyze(old, new).findings}
        self.assertIn("column_removed", kinds)
        self.assertNotIn("reads_removed_column", kinds)

    def test_cli_and_render(self):
        from fixwitness import cli
        c = CASES[0]
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.json", Path(d) / "b.json"
            a.write_text(json.dumps(c["old"])); b.write_text(json.dumps(c["new"]))
            self.assertEqual(cli.main(["pipeline-diff", str(a), str(b)]), 1)
        self.assertIn("not checked", pipeline.render(pipeline.analyze(c["old"], c["new"])))

    def test_markdown_empty_when_nothing_changed(self):
        rep = pipeline.analyze(P(m("a")), P(m("a")))
        self.assertEqual(pipeline.markdown(rep.to_dict()), [])


if __name__ == "__main__":
    unittest.main()
