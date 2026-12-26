> **Development has moved.** [Open the maintained project](https://github.com/duyuuu2159/opensource-lab/tree/main/kits/takeboard). This repository preserves the original versions and history.

# Takeboard

[简体中文](README.zh-CN.md) · [Editable CSV](examples/night-ferry.csv) · [Offline HTML sheet](examples/night-ferry.html) · [Timing model](docs/timing.md)

**How long can our guest keep talking without missing the next live hit?**

Takeboard turns a CSV or JSON cue list into a bilingual run of show for a podcast,
small stage or community event. It protects changeovers, computes the last safe
stop for each cue, and tells you exactly which clock will slip when a recovery
is impossible. It never invents negative durations to make a show look on time.

Python 3.10+ · No runtime dependencies · No network, accounts or browser scripts · MIT

## Put it on the desk

**No installation:** with the portable file, run
`python takeboard.pyz --demo -o desk.html`. To build it from this checkout,
run `python tools/build_zipapp.py`; the file is written to `dist/takeboard.pyz`.
Only Python is needed, including for the build.

**Console command:** from a checkout, in a fresh virtual environment:

```sh
python -m pip install .
takeboard --demo
takeboard --sample -o show.json
takeboard show.json -o initial.html
takeboard show.json --through live=19:48 -o updated.html
```

A downloaded wheel can be installed offline with
`python -m pip install --no-index path/to/takeboard-0.1.0-py3-none-any.whl`.
Use `python -m takeboard` if the console command isn't on your PATH.
Open the HTML locally, print it or save as PDF. To see the result without
installing anything, download [the example](examples/night-ferry.html) and
open the file, rather than viewing GitHub's source listing.

### A 64-second overrun, with 45 seconds to spare

In the bundled **Night Ferry** programme a call starts at 19:40. A bulletin
must start at 19:54. The call was scheduled to stop at 19:46:56 but actually
stops at 19:48. Takeboard keeps both changeovers and shortens the letters
segment from 06:19 to 05:15. Earlier cue lengths stay frozen.

| Observed call stop | Letters length | Bulletin start | Exit |
|---|---:|---:|---:|
| 19:48:00 | 05:15 | 19:54:00 | 0 |
| **19:48:45** | **04:30** | 19:54:00 | 0 |
| 19:48:46 | 04:30 | 19:54:01 | 1 |

The **Limit** column answers the question at the top: 19:54 minus 30 seconds
for the first changeover, 04:30 for the letters at minimum length and 15 seconds
for the last changeover. This is the last *actual* stop that saves the next
clock, not permission to schedule beyond the call's own maximum.

![Live desk sheet showing cue times, changes, margins, leads and notes](docs/desk.png)

## Write your show

```csv
id,title,duration,min,max,weight,gap,at,owner,notes
intro,Welcome,01:00,,,,10,,Jo,Open mic
talk,Interview,08:30,06:00,09:00,3,20,,Mei,Skip final question first
spot,Partner read,00:30,,,,,19:40,Jo,Read verbatim
```

Save that as `show.csv`. CSV needs a start clock; JSON can supply metadata.
Use `takeboard --sample -o show.json` for a complete editable JSON document.
The required JSON shape is `{"start":"19:30","cues":[{"id":"a","title":"Opening","duration":45}]}`.
Optional top-level fields: `title`, `end`. CLI `--title`, `--start` and `--end`
override metadata.

```sh
takeboard show.csv --start 19:30 --end 19:40:30 -o sheet.html
takeboard examples/night-ferry.csv --start 19:30 --end 20:00 -o sheet.csv
takeboard --demo --actual bell=01:20 --actual route=05:10 -f json
takeboard examples/overrun.json -o overnight.html
```

The final example deliberately fails a midnight anchor by 20 seconds while
recovering by 24:15. Its exit status is **1**, not a broken export.

| Cue field | Meaning |
|---|---|
| `id` | Required unique, case-sensitive ASCII ID, 1–64 chars. Start with a letter/digit. Then letters, digits, dot, dash or underscore. |
| `title` | Required single-line text, up to 240 characters. |
| `duration` | Required nominal length, at least one second. |
| `min`, `max` | Inclusive bounds. Each omitted side defaults independently to `duration`. Omit both for a fixed cue. |
| `weight` | Integer 1–10,000, default 1. Larger values absorb **more** change in either direction, not more protection. |
| `gap` | Fixed non-negative changeover **after** the cue, even the last or a skipped one. Default 0. |
| `at` | Hard start clock. The first cue starts at show start. Other anchors and end must strictly increase. |
| `owner`, `notes` | Optional one-line text, at most 100 and 1,200 characters respectively. |

- **Clocks:** `HH:MM[:SS]`. Cross midnight explicitly: `24:10`, not `00:10`.
- **Durations:** integer seconds, `MM:SS` or `HH:MM:SS`.
  Thus `10:20` means 10:20 AM as a clock but 620 seconds as a length.
- All input times are bounded by 999:59:59. UTF-8 (optional BOM), at most
  8 MiB and 10,000 cues. Empty optional CSV cells are omitted; omit absent
  JSON fields rather than using null. Duplicate keys, unknown fields,
  control characters and invalid bounds are errors.

## During the show

**Choose one correction strategy per invocation:**

- `--through live=19:48:00` records a cue's observed stop *before* its gap.
  Earlier cues are assumed to have followed the first plan.
- Repeat `--actual ID=MM:SS` for observed durations. These may exceed planned
  bounds. Zero means skip the cue, retaining its gap. Unreported cues up to
  the last observation keep their first-plan durations, not their nominal values.

Runs are stateless: repeat prior observations if they matter. The solver
compresses or expands only unplayed material. A surplus beyond all maxima
becomes an explicit **hold after the gap**. A shortfall produces the earliest
possible timeline and a conflict for every missed target. No end clock means
the last window keeps its nominal durations.

## Output contract

Use `takeboard --demo --through live=19:49 --lang zh` for Chinese console labels and conflict diagnostics. User-supplied titles, notes and all machine exports are preserved. Omit the flag to keep bilingual output.

- `takeboard --help` prints English usage; use `takeboard --help-zh` for Chinese.
- Default: bilingual text on stdout. Use `-f text|html|json|csv`, or provide
  `-o` and let the extension choose. Warnings go to stderr.
- **Exit 0**: no missed clocks. **1**: report produced, at least one missed
  clock. **2**: invalid specification, arguments or I/O error.
- Output files are UTF-8. Existing files need `--force`. Inputs, hard-link
  aliases and symlink destinations are protected. New files use an exclusive
  hard link from a sibling temporary file: use a local filesystem that supports
  hard links, or redirect stdout to a fresh path.
- JSON and CSV are **reports, not input templates**. Use JSON for lossless
  text. CSV prefixes spreadsheet-formula-like text with an apostrophe.
  See [the schema and algorithm](docs/timing.md).

## Library and development

```python
from takeboard import Cue, Show, plan

show = Show("Sound check", start=0, end=90, cues=(
    Cue("hello", "Welcome", 40, minimum=20, gap=5),
    Cue("sound", "House mix", 50, minimum=35),
))
result = plan(show, actual={"hello": 50})
assert result.ok and result.rows[1].duration == 35
```

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
python -m pip wheel --no-deps . -w dist
```

Tests include a slow independent allocation oracle, seeded constraint checks,
one-second limit probes, CLI failure paths and the checked-in HTML preview.
Regenerate the preview after render changes with
`takeboard --demo --through live=19:48 -o examples/night-ferry.html --force`.

There is no database, clock sync, concurrent-track solver or frame-accurate
playout. Use a separate show for each independent track. [MIT license](LICENSE).
