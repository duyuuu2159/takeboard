import csv
from html.parser import HTMLParser
from importlib.resources import files
from io import StringIO
import json
from pathlib import Path
import unittest

from takeboard import Cue, Show, SpecError, load_show, plan
from takeboard.html import html_report
from takeboard.parse import MAX_BYTES, clock, duration
from takeboard.report import at, csv_report, json_report, span, text_report


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = files("takeboard").joinpath("demo.json").read_bytes()


class Parsing(unittest.TestCase):
    def test_clock_is_not_duration(self):
        self.assertEqual(clock("10:20"), 37200)
        self.assertEqual(duration("10:20"), 620)
        self.assertEqual(clock("24:05:09"), 86709)
        self.assertEqual(duration("61:30"), 3690)
        self.assertEqual(duration("1:01:30"), 3690)
        self.assertEqual(duration("0"), 0)
        self.assertEqual(duration("999:59:59"), 3_599_999)

    def test_out_of_range_ambiguous_and_boolean_inputs(self):
        for value in (True, False, 1.0, None, " 3", "3.4", "0:3", "1:60",
                      "0:60:00", "-15", "1:2:03", "١:٠٢", "1000:00:00", float("nan")):
            for parse in (clock, duration):
                with self.subTest(value=value, parse=parse), self.assertRaises(SpecError):
                    parse(value)
        with self.assertRaises(SpecError):
            duration(3_600_000)
        with self.assertRaises(SpecError):
            clock(70200)

    def test_csv_and_json_examples_match(self):
        original = load_show(DEMO, "json")
        csv_show = load_show((EXAMPLES / "night-ferry.csv").read_bytes(), "csv",
                             title=original.title, start="19:30", end="20:00")
        self.assertEqual(original, csv_show)

    def test_csv_bom_quotes_and_optional_blanks(self):
        raw = '\ufeffid,title,duration,owner,notes,min\r\nx,"one, two",02:00,,"""Go!""",\r\n\r\n'
        show = load_show(raw, "csv", start="0:00")
        self.assertEqual(show.cues[0], Cue("x", "one, two", 120, notes='"Go!"'))

    def test_invalid_csv_shape(self):
        for raw in ("", "id,id,title,duration", "id,title", "id,title,duration,weigth",
                    "id,title,duration\nx,a,1,4", "id,title,duration\nx,hi",
                    'id,title,duration\nx,"oops,42', "id,title,duration\nx,,1"):
            with self.subTest(raw=raw), self.assertRaises(SpecError):
                load_show(raw, "csv", start="19:30")

    def test_json_requirements(self):
        for raw in ("[]", '{"cues":[]}', '{"cues":null}', '{"cues":[1]}',
                    '{"cues":[{"id":"a","title":"A","duration":false}]}',
                    '{"cues":[{"id":"a","title":"A","duration":NaN}]}',
                    '{"cues":[{"id":"a","title":"A","duration":1,"max":null}]}',
                    '{"cues":[{"id":"a","title":"A","duration":1,"foo":3}]}',
                    '{"cues":[{"id":"a","title":"A","duration":1,"id":"b"}]}',
                    '{"cues":[{"id":"a","title":"A","duration":1}],"time":"now"}',
                    '{"cues":[],"cues":[]}', "[", "[" * 2000 + "]" * 2000):
            with self.subTest(raw=raw[:100]), self.assertRaises(SpecError):
                load_show(raw, "json", start="19:30")

    def test_encoding_size_format_and_start(self):
        for raw, fmt in ((b"\xff", "csv"), ("bad\ud800", "json"),
                         (b" " * (MAX_BYTES + 1), "csv"),
                         ("id,title,duration\na,A,3", "csv"), ("", "tsv")):
            with self.assertRaises(SpecError):
                load_show(raw, fmt)

    def test_metadata_overrides(self):
        show = load_show(DEMO, "json", title="Rehearsal", start="19:25", end="20:01")
        self.assertEqual((show.title, show.start, show.end),
                         ("Rehearsal", clock("19:25"), clock("20:01")))

    def test_model_guards_bounds_and_text(self):
        for kwargs in ({"id": ".abc"}, {"id": "bad id"}, {"id": "a" * 65},
                       {"title": "  "}, {"duration": 0}, {"weight": 0},
                       {"weight": 10001}, {"minimum": 6}, {"maximum": 4},
                       {"gap": -1}, {"owner": "\x1b"}, {"notes": "a\nb"},
                       {"notes": "a\u2028b"}, {"notes": "a\u2029b"},
                       {"notes": "a" * 1201}, {"at": -1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SpecError):
                Cue(**({"id": "ok", "title": "Title", "duration": 5} | kwargs))

    def test_model_guards_identity_and_anchor_order(self):
        a, b = Cue("a", "A", 1), Cue("b", "B", 1, at=20)
        for cues, end in (((), None), ((a, a), None), ((a,), 10),
                          ((b,), None), ((a, b), 20), ((a, b), 12),
                          ((a, b, Cue("c", "C", 5, at=19)), 40)):
            with self.assertRaises(SpecError):
                Show("Show", 10, cues, end)

    def test_explicit_overnight(self):
        show = load_show((EXAMPLES / "overrun.json").read_bytes(), "json")
        self.assertEqual(at(show.end), "24:15:00")
        self.assertEqual(at(-5), "-00:00:05")
        self.assertEqual(span(3661, signed=True), "+01:01:01")
        self.assertEqual(span(-61), "-01:01")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


class Reports(unittest.TestCase):
    def test_chinese_conflict(self):
        result = plan(self.show, through=("live", clock("19:49")))
        report = text_report(result, zh=True)
        self.assertIn("晚点 00:15", report)
        self.assertIn("可用 14:00 · 最早 19:54:15", report)
        self.assertIn("余量 -00:15", report)
        self.assertNotIn("CONFLICT", report)
        self.assertIn("CONFLICT", text_report(result))

    def test_chinese_preserves_programme_words(self):
        show = load_show(DEMO, "json", title="Hold 等待 / Limit 保点切出")
        report = text_report(plan(show), zh=True)
        self.assertIn("Hold 等待 / Limit 保点切出 | 准点", report)
        self.assertIn("7 个环节", report)
        self.assertIn("Δ 相对原长", report)

    def setUp(self):
        self.show = load_show(DEMO, "json")
        self.result = plan(self.show, through=("live", clock("19:48")))

    def test_night_ferry_budget(self):
        base = plan(self.show)
        self.assertEqual([r.duration for r in base.rows], [80, 300, 180, 416, 379, 75, 250])
        self.assertEqual([r.duration for r in self.result.rows], [80, 300, 180, 480, 315, 75, 250])
        self.assertEqual(self.result.rows[3].margin, 45)
        self.assertEqual(self.result.rows[6].hold, 20)
        self.assertEqual(at(self.result.finish), "20:00:00")

    def test_report_machine_schema(self):
        data = json.loads(json_report(self.result))
        self.assertEqual(data["schema"], "takeboard/v1")
        self.assertEqual(data["windows"][1]["target_id"], "tide")
        self.assertEqual(data["windows"][1]["available"], 840)
        self.assertEqual(data["rows"][4]["shift_s"], 64)
        self.assertEqual(data["rows"][4]["revision_s"], -64)
        self.assertEqual(data["rows"][4]["delta_s"], -75)
        self.assertEqual(data["rows"][4]["anchor_limit"], "19:53:45")
        self.assertEqual(data["rows"][3]["margin_s"], 45)

    def test_csv_matches_json_for_demo(self):
        rows = list(csv.DictReader(StringIO(csv_report(self.result))))
        machine = json.loads(json_report(self.result))["rows"]
        self.assertEqual(len(rows), len(machine))
        for csv_row, json_row in zip(rows, machine):
            for field, value in json_row.items():
                self.assertEqual(csv_row[field], str(value) if value is not None else "")

    def test_spreadsheet_sensitive_cells_and_html_metacharacters(self):
        raw = Show(" =2+3", 0, (
            Cue("id", "+rate <script> & </style>", 40, minimum=30,
                owner="@host", notes='-2,"one"'),), 30)
        result = plan(raw)
        cells = next(csv.DictReader(StringIO(csv_report(result))))
        for name in ("show", "title", "owner", "notes"):
            self.assertTrue(cells[name].startswith("'"))
        self.assertEqual(cells["delta_s"], "-10")
        self.assertEqual(json.loads(json_report(result))["title"], raw.title)
        html = html_report(result)
        self.assertIn("&lt;script&gt; &amp; &lt;/style&gt;", html)
        parser = Tags()
        parser.feed(html)
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("link", parser.tags)
        self.assertIn("default-src 'none'", html)

    def test_html_static_bilingual_printable(self):
        html = html_report(self.result)
        parser = Tags()
        parser.feed(html)
        self.assertEqual(parser.tags.count("table"), 3)
        for text in ("@media print", "Live replan", "保点切出", "19:48:45", "05:15", "00:20"):
            self.assertIn(text, html)

    def test_downloadable_example_matches_current_renderer(self):
        preview = (EXAMPLES / "night-ferry.html").read_text(encoding="utf-8")
        self.assertEqual(preview, html_report(self.result))

    def test_conflict_exposed_in_every_format(self):
        result = plan(load_show((EXAMPLES / "overrun.json").read_bytes(), "json"))
        for text in (text_report(result), html_report(result)):
            for detail in ("dawn", "fold", "bell", "24:00:20", "晚点 00:20"):
                self.assertIn(detail, text)
        self.assertFalse(json.loads(json_report(result))["ok"])
        first = next(csv.DictReader(StringIO(csv_report(result))))
        self.assertEqual((first["ok"], first["window_miss_s"]), ("False", "20"))

    def test_free_zero_length_report(self):
        result = plan(Show("Zero", 0, (Cue("skip", "Skip", 1),)), actual={"skip": 0})
        self.assertIn("Free end", html_report(result))
        self.assertIsNone(json.loads(json_report(result))["rows"][0]["anchor_limit"])
        self.assertIn("00:00:00", text_report(result))
