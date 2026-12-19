"""dbt render helpers: do extension, flags.WHICH, modules.re, tojson/fromjson, dbt.escape_single_quotes, dbt.replace, return() inside a loop.

Drafted by Gemini (19 Dec 2026, no code run), converted to unittest and run locally.
"""
import unittest

try:
    import jinja2  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

from fixwitness import dbtrender


def _render(sql: str, macros: dict[str, str] | None = None) -> str:
    project = dbtrender.Project()
    if macros:
        project.macros.update(macros)
    env = dbtrender._make_env(project)
    return env.from_string(sql).render()


@unittest.skipUnless(HAVE, "jinja2 not installed")
class DbtRenderExtras(unittest.TestCase):

    def test_do_extension(self):
        macro = "{% macro build() %}{% set out = [] %}{% do out.append('a') %}{% do out.extend(['b']) %}{{ out | join(',') }}{% endmacro %}"
        self.assertEqual(_render("{{ build() }}", {"build": macro}), "a,b")

    def test_flags_which_compile_only(self):
        self.assertEqual(_render("{{ flags.WHICH }}"), "compile")
        with self.assertRaises(dbtrender.RenderError):
            _render("{{ flags.FULL_REFRESH }}")

    def test_modules_re_only(self):
        macro = "{% macro match(p) %}{% set re = modules.re %}{{ 'yes' if re.search('^models/.*\\\\.sql$', p, re.IGNORECASE) else 'no' }}{% endmacro %}"
        self.assertEqual(_render("{{ match('models/FCT_A.sql') }}", {"match": macro}), "yes")
        with self.assertRaises(dbtrender.RenderError):
            _render("{{ modules.os }}")

    def test_json_and_dbt_string_helpers(self):
        self.assertEqual(_render("{{ tojson({'k': 1}) }}"), '{"k": 1}')
        self.assertEqual(_render("{{ fromjson('{\"k\": 2}')['k'] }}"), "2")
        self.assertEqual(_render("{{ dbt.escape_single_quotes(\"o'brien\") }}"), "o''brien")
        self.assertEqual(_render("{{ dbt.replace('col', \"'a'\", \"'b'\") }}"), "replace(col, 'a', 'b')")
        with self.assertRaises(dbtrender.RenderError):
            _render("{{ tojson(flags) }}")
        with self.assertRaises(dbtrender.RenderError):
            _render("{{ fromjson('{bad') }}")

    def test_return_inside_for_loop(self):
        macro = (
            "{% macro is_posix(paths) %}"
            "{% for p in paths %}{{ return('\\\\' not in p) }}{% endfor %}"
            "{{ return(true) }}"
            "{% endmacro %}"
        )
        self.assertEqual(_render("{{ is_posix(['a\\\\b.sql', 'c/d.sql']) }}", {"is_posix": macro}), "False")
        self.assertEqual(_render("{{ is_posix(['a/b.sql', 'c/d.sql']) }}", {"is_posix": macro}), "True")
        self.assertEqual(_render("{{ is_posix([]) }}", {"is_posix": macro}), "True")


if __name__ == "__main__":
    unittest.main()
