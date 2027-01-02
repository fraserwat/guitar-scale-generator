"""Shipped fingering configs, and load-time rejection of broken ones."""

import re
import tempfile
from pathlib import Path

import yaml
from django.test import SimpleTestCase

from practice import theory

SHIPPED_TABS = yaml.safe_load(
    (Path(__file__).parent / "shipped_tabs.yaml").read_text())

# The id encodes everything else about a form.
SEVENTHS = "(?:major7|minor7|dominant7|minor7b5|diminished7)"
FORM_ID = re.compile(
    rf"(?:(?P<scale>major-scale|natural-minor-scale|{SEVENTHS}-arpeggio)"
    r"-(?P<root>[ea])-root-(?P<finger>1st|2nd|4th)-finger-form"
    rf"|(?P<chord>{SEVENTHS})(?P<kind>-chord|-drop3-chord|-drop2-arpeggio)"
    r"-(?P<vroot>[ead])-root-(?P<inv>0th|1st|2nd|3rd)-inv"
    r"|(?P<pent>(?:major|minor)-pentatonic)-(?P<shape>[caged])-shape)")
BOX_ANCHORS = {"C": "a", "A": "a", "G": "g", "E": "e", "D": "d"}


def expected_fields(form_id):
    """(scale id, anchor, display label) implied by a shipped form id."""
    m = FORM_ID.fullmatch(form_id).groupdict()
    if m["pent"]:
        shape = m["shape"].upper()
        return (m["pent"].replace("-", "_"),
                f"root_low_{BOX_ANCHORS[shape]}", f"{shape} Shape")
    if m["scale"]:
        root = m["root"]
        return (m["scale"].replace("-", "_"), f"root_low_{root}",
                f"{m['finger']} Finger Form ({root.upper()}-root)")
    root, inv, kind = m["vroot"], m["inv"], m["kind"]
    scale = m["chord"] + kind.replace("-", "_")
    if kind != "-drop2-arpeggio":
        scale += f"_{inv}_inv"
        voicing = "Drop 3" if "drop3" in kind else "Drop 2"
        label = f"{root.upper()} Root {voicing} ({inv} Inversion)"
    else:
        # Root-position arpeggio scales carry no inversion suffix.
        scale += "" if inv == "0th" else f"_{inv}_inv"
        label = f"{inv} Inversion Form ({root.upper()}-root)"
    return scale, f"root_low_{root}", label


def pitches(tab):
    """Absolute pitch of each note, low string first."""
    return [theory.STRING_BASE_SEMITONES[theory.TAB_STRINGS[label]] + fret
            for label in "EADGBe" for fret in tab[label]]


class ShippedConfigTests(SimpleTestCase):
    def test_exactly_the_expected_forms_with_the_expected_tabs(self):
        shipped = {
            form_id: " | ".join(
                " ".join(map(str, form["tab"][s])) or "-" for s in "EADGBe")
            for form_id, form in theory.load_fingerings().items()}
        self.assertEqual(shipped, SHIPPED_TABS)

    def test_every_form_matches_what_its_id_says(self):
        for form_id, form in theory.load_fingerings().items():
            with self.subTest(form=form_id):
                self.assertEqual(
                    (form["scale"], form["anchor"], form["display_label"]),
                    expected_fields(form_id))
                self.assertTrue(form["name"])
                self.assertEqual(
                    form["category"],
                    theory.load_scales()[form["scale"]]["category"])
                shape = form["display_label"].split()[0]
                self.assertEqual(
                    form["caged_shape"],
                    shape if form["category"] == "pentatonic" else None)
                finger = ("Finger Form" in form["display_label"]
                          and int(shape[0])) or None
                self.assertEqual(form["starting_finger"], finger)
                anchor = theory.anchor_fret("A", form["anchor"])
                self.assertEqual(form["offsets"], {
                    string: [f - anchor for f in form["tab"][label]]
                    for label, string in theory.TAB_STRINGS.items()})

    def test_chord_voicings(self):
        """One note on each of four strings, four distinct tones: a close
        voicing with one voice dropped an octave."""
        scales = theory.load_scales()
        # menu_group: (form count, strings used counting up from the anchor,
        # position from the top of the close voicing of the dropped voice)
        table = {"drop_2": (60, (0, 1, 2, 3), 2),
                 "drop_3": (20, (0, 2, 3, 4), 3)}
        for group, (count, strings, voice) in table.items():
            chords = [f for f in theory.load_fingerings().values()
                      if f["category"] == "chord"
                      and scales[f["scale"]]["menu_group"] == group]
            self.assertEqual(len(chords), count)
            for form in chords:
                with self.subTest(form=form["id"]):
                    lowest = "EADGBe".index(form["anchor"][-1].upper())
                    self.assertEqual(
                        {s: len(f) for s, f in form["tab"].items() if f},
                        {"EADGBe"[lowest + i]: 1 for i in strings})
                    notes = pitches(form["tab"])
                    self.assertEqual(len({p % 12 for p in notes}), 4)
                    # Raising the bass an octave restores the close voicing.
                    close = sorted([notes[0] + 12, *notes[1:]])
                    self.assertLess(close[-1] - close[0], 12)
                    self.assertEqual(close[-voice], notes[0] + 12)

    def test_non_chord_forms_play_every_scale_tone_once(self):
        """From lowest note to highest: no gaps, no repeats."""
        scales = theory.load_scales()
        for form_id, form in theory.load_fingerings().items():
            if form["category"] == "chord":
                continue
            with self.subTest(form=form_id):
                intervals = scales[form["scale"]]["intervals"]
                notes = sorted(pitches(form["tab"]))
                # Pitch 0 is low E; TABs are in A, 5 semitones up.
                self.assertEqual(notes, [
                    p for p in range(notes[0], notes[-1] + 1)
                    if (p - 5) % 12 in intervals])

    def test_higher_starting_finger_sits_lower_on_the_neck(self):
        """The finger on the root sets the hand position."""
        groups = {}
        for form in theory.load_fingerings().values():
            if form["starting_finger"]:
                frets = [f for fs in form["tab"].values() for f in fs]
                groups.setdefault((form["scale"], form["anchor"]), {})[
                    form["starting_finger"]] = sum(frets) / len(frets)
        for group, position in groups.items():
            with self.subTest(group=group):
                by_finger = [position[finger] for finger in sorted(position)]
                self.assertEqual(by_finger, sorted(by_finger, reverse=True))

    def test_caged_shapes_climb_the_neck_in_order(self):
        """C, A, G, E, D, then C again an octave up."""
        boxes = {}
        for form in theory.load_fingerings().values():
            if form["caged_shape"]:
                boxes.setdefault(form["scale"], {})[form["caged_shape"]] = min(
                    f for fs in form["tab"].values() for f in fs)
        self.assertEqual(len(boxes), 2)
        for scale, lowest in boxes.items():
            with self.subTest(scale=scale):
                above_c = [(lowest[s] - lowest["C"]) % 12 for s in "CAGED"]
                self.assertEqual(above_c, sorted(set(above_c)))

    def test_drop2_arpeggios_contain_their_drop2_chord(self):
        fingerings = theory.load_fingerings()
        arpeggios = [f for f in fingerings if "drop2-arpeggio" in f]
        self.assertEqual(len(arpeggios), 8)
        for form_id in arpeggios:
            with self.subTest(form=form_id):
                shape = fingerings[form_id.replace("drop2-arpeggio", "chord")]
                for string, frets in shape["tab"].items():
                    self.assertLessEqual(
                        set(frets), set(fingerings[form_id]["tab"][string]))


# --- Temporary configs -------------------------------------------------------

def form(form_id, scale, e_to_e, anchor="root_low_e", **extra):
    tab = dict(zip("EADGBe", e_to_e))
    return {"id": form_id, "scale": scale, "name": "Test", "anchor": anchor,
            "example_key": "A", "tab": tab, **extra}


PENT = form("pent", "minor_pentatonic",
            [[5, 8], [5, 7], [5, 7], [5, 7], [5, 8], [5, 8]], caged_shape="E")
SCALE = form("scale", "major_scale",
             [[5, 7], [4, 5, 7], [4, 6, 7], [4, 6, 7], [5, 7], [4, 5, 7]],
             starting_finger=2)
A_ROOT = form("a-root", "major_scale",
              [[], [12, 14], [11, 12, 14], [11, 13, 14], [12, 14],
               [10, 12, 14]], "root_low_a", starting_finger=2)
ARPEGGIO = form("arp", "major_arpeggio",
                [[5], [4, 7], [7], [6], [5], [5]], starting_finger=1)
CHORD = form("chord", "major7_chord_1st_inv",
             [[9], [7], [6, 7], [6, 9], [9, 10], []])
VOICED = form("voiced", "major7_drop2_arpeggio",
              [[], [], [7, 11], [9], [9, 10], [9, 12]], "root_low_d")


def patched(base, **tab):
    return {**base, "tab": {**base["tab"], **tab}}


def without(base, field):
    return {k: v for k, v in base.items() if k != field}


def load(*forms, **kwargs):
    with tempfile.TemporaryDirectory() as tmp:
        for i, data in enumerate(forms):
            Path(tmp, f"form_{i}.yaml").write_text(yaml.safe_dump(data))
        return theory.load_fingerings(tmp, **kwargs)


def load_scales(data):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "scales.yaml")
        path.write_text(yaml.safe_dump(data))
        return theory.load_scales(path)


class LoadableConfigTests(SimpleTestCase):
    def test_valid_variants_load(self):
        cases = {
            "pentatonic": (PENT, "E Shape", None),
            "scale": (SCALE, "2nd Finger Form (E-root)", 2),
            "a-root": (A_ROOT, "2nd Finger Form (A-root)", 2),
            "arpeggio, 1-note strings":
                (ARPEGGIO, "1st Finger Form (E-root)", 1),
            "chord 1st inv": (CHORD, "E Root Drop 2 (1st Inversion)", None),
            "chord root position": (
                {**patched(CHORD, E=[5, 9]), "scale": "major7_chord_0th_inv"},
                "E Root Drop 2 (0th Inversion)", None),
            "voiced arpeggio": (VOICED, "0th Inversion Form (D-root)", None),
            "box plays below the root":
                (patched(PENT, E=[3, 5, 8]), "E Shape", None),
            "A-root box plays below the root": (
                form("box", "minor_pentatonic",
                     [[8, 10], [10, 12], [10, 12], [9, 12], [10, 13], [8, 10]],
                     "root_low_a", caged_shape="G"), "G Shape", None),
            "skipped string": (patched(PENT, e=[]), "E Shape", None),
            "unsorted frets are sorted":
                (patched(PENT, E=[8, 5]), "E Shape", None),
        }
        for name, (data, label, finger) in cases.items():
            with self.subTest(name):
                got = load(data)[data["id"]]
                self.assertEqual(
                    (got["display_label"], got["starting_finger"]),
                    (label, finger))
                self.assertEqual(
                    got["tab"],
                    {k: sorted(v) for k, v in data["tab"].items()})


class BrokenConfigTests(SimpleTestCase):
    def test_broken_forms_are_rejected_with_a_clear_message(self):
        long_id = "x" * (theory.FORM_ID_MAX_LENGTH + 1)
        numeric_keys = {**PENT, "tab": dict(zip(
            range(6, 0, -1), PENT["tab"].values()))}
        # (case, config, fragments the error must mention)
        cases = [
            ("not a mapping", ["x"], "mapping"),
            ("unknown field", {**PENT, "starting_finer": 1}, "starting_finer"),
            ("misspelt required field",
             {**without(PENT, "anchor"), "anchr": "root_low_e"}, "anchr"),
            ("legacy schema", {**PENT, "offsets": {}}, "legacy"),
            *[(f"missing {f}", without(PENT, f), f) for f in
              ("id", "scale", "name", "anchor", "example_key", "tab")],
            ("blank id", {**PENT, "id": "  "}, "id"),
            ("non-str id", {**PENT, "id": 5}, "id"),
            ("long id", {**PENT, "id": long_id}, str(theory.FORM_ID_MAX_LENGTH)),
            ("unknown scale", {**PENT, "scale": "nope"}, "nope"),
            ("blank name", {**PENT, "name": " "}, "name"),
            ("non-str name", {**PENT, "name": 5}, "name"),
            ("unknown anchor", {**PENT, "anchor": "root_high_e"}, "anchor"),
            *[(f"example_key {k!r}", {**PENT, "example_key": k}, "example_key")
              for k in ("C", "a", "", None, 5)],
            ("no caged_shape", without(PENT, "caged_shape"), "caged_shape"),
            *[(f"caged_shape {s!r}", {**PENT, "caged_shape": s}, "caged_shape")
              for s in ("X", "e", "", 5, None)],
            ("finger on box", {**PENT, "starting_finger": 1},
             "starting_finger", "forbidden"),
            *[(f"no finger: {b['id']}", without(b, "starting_finger"),
               "starting_finger") for b in (SCALE, ARPEGGIO)],
            *[(f"finger {f!r}", {**SCALE, "starting_finger": f},
               "starting_finger") for f in (0, 5, -1, "2", 2.0, True, None)],
            *[(f"shape on {b['id']}", {**b, "caged_shape": "E"},
               "caged_shape", "forbidden")
              for b in (SCALE, ARPEGGIO, CHORD, VOICED)],
            *[(f"finger on {b['id']}", {**b, "starting_finger": 2},
               "starting_finger", "forbidden") for b in (CHORD, VOICED)],
            ("extra string", patched(PENT, C=[5]), "tab"),
            ("numeric string keys", numeric_keys, "tab"),
            ("missing string", {**PENT, "tab": without(PENT["tab"], "E")},
             "tab"),
            ("tab not a mapping", {**PENT, "tab": [5]}, "tab"),
            ("frets not a list", patched(PENT, D=5), "string D"),
            ("non-int fret", patched(PENT, D=[5, "7"]), "string D"),
            ("open string", patched(PENT, A=[0, 5, 7]), ">= 1", "fret 0"),
            ("no notes", patched(PENT, **{s: [] for s in "EADGBe"}),
             "no notes"),
            ("span", patched(PENT, E=[5, 12]), "span", "8 frets"),
            ("below low-E root", patched(SCALE, E=[2, 5, 7]),
             "below the low root", "fret 2"),
            ("below A root", patched(A_ROOT, E=[12]),
             "below the low root", "A-string fret 12"),
            ("no root on E", patched(PENT, E=[8]), "root", "string E"),
            ("empty anchor string", patched(PENT, E=[]), "root"),
            ("no root on A", patched(A_ROOT, A=[14]), "root", "string A"),
            ("bass off anchor string",
             {**patched(CHORD, E=[5], A=[1], D=[], G=[], B=[]),
              "anchor": "root_low_a"}, "anchor string"),
            ("wrong inversion", {**CHORD, "scale": "major7_chord_2nd_inv"},
             "inversion"),
            ("out of scale", patched(PENT, D=[5, 6]),
             "string D", "fret 6", "form_0.yaml"),
            ("incomplete box", patched(PENT, D=[7], B=[5]),
             "incomplete", "[10]", "minor_pentatonic"),
            ("incomplete scale", patched(SCALE, D=[4, 7], e=[5, 7]),
             "incomplete", "[11]"),
        ]
        for name, data, *fragments in cases:
            with self.subTest(name):
                with self.assertRaises(theory.ConfigError) as ctx:
                    load(data)
                for fragment in fragments:
                    self.assertIn(fragment, str(ctx.exception))

    def test_directory_level_errors(self):
        for name, forms, fragment in (("duplicate id", (PENT, PENT), "duplicate"),
                                      ("empty dir", (), "No fingering")):
            with self.subTest(name):
                with self.assertRaisesMessage(theory.ConfigError, fragment):
                    load(*forms)

    def test_duplicate_yaml_keys_are_rejected(self):
        form_text = yaml.safe_dump(PENT, sort_keys=False)
        cases = {
            "scale id": (theory.load_scales, "x: {}\nx: {}\n", "'x'"),
            "scale field":
                (theory.load_scales, "x: {name: a, name: b}\n", "'name'"),
            "form field": (theory.load_fingerings,
                           form_text + "name: Other\n", "'name'"),
            "tab string": (theory.load_fingerings,
                           form_text.replace("tab:\n", "tab:\n  E: [5]\n"),
                           "'E'"),
        }
        for name, (loader, text, key) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, "bad.yaml")
                path.write_text(text)
                target = tmp if loader is theory.load_fingerings else path
                with self.assertRaisesMessage(theory.ConfigError,
                                              f"duplicate key {key}"):
                    loader(target)

    def test_stray_files_in_the_forms_folder_are_rejected(self):
        for name in ("x.YAML", "x.yaml.txt", "x.yaml~", "nested/x.Yml"):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "form.yaml").write_text(yaml.safe_dump(PENT))
                stray = Path(tmp, name)
                stray.parent.mkdir(exist_ok=True)
                stray.write_text("")
                with self.assertRaisesMessage(theory.ConfigError, stray.name):
                    theory.load_fingerings(tmp)

    def test_readme_and_dotfiles_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "form.yaml").write_text(yaml.safe_dump(PENT))
            for name in ("README.md", ".DS_Store", ".form.yaml.swp"):
                Path(tmp, name).write_text("")
            self.assertEqual(list(theory.load_fingerings(tmp)), ["pent"])

    def test_scale_definitions(self):
        good = {"name": "X", "intervals": [0, 4, 7, 11], "category": "arpeggio"}
        voiced = {**good, "inversion": 0, "menu_group": "drop_2"}
        for spec in (good, voiced, {**voiced, "category": "chord"}):
            with self.subTest(ok=spec):
                self.assertEqual(
                    load_scales({"x": spec})["x"],
                    {"inversion": None, "menu_group": None, **spec})
        bad = [
            ({}, "non-empty mapping"),
            (["x"], "non-empty mapping"),
            ({"x": "y"}, "must be a mapping"),
            *[({scale_id: good}, "scale id") for scale_id in
              (True, 5, None, "", "a,b", "a b", "A", "a-b", "_a")],
            ({"x": {**good, "inversoin": 0}}, "inversoin"),
            *[({"x": {**good, **patch}}, field) for field, patch in (
                ("name", {"name": ""}), ("name", {"name": 5}),
                ("intervals", {"intervals": []}),
                ("intervals", {"intervals": "047"}),
                ("intervals", {"intervals": [0, 12]}),
                ("intervals", {"intervals": [-1]}),
                ("intervals", {"intervals": [False, 4]}),
                ("intervals", {"intervals": [0, True]}),
                ("category", {"category": "mode"}),
                ("menu_group", {"inversion": 0}),
                ("inversion", {"menu_group": "drop_2"}))],
            *[({"x": {**voiced, **patch}}, field) for field, patch in (
                ("inversion", {"inversion": 4}),
                ("inversion", {"inversion": -1}),
                ("inversion", {"inversion": "0"}),
                ("inversion", {"inversion": False}),
                ("inversion", {"inversion": True}),
                ("menu_group", {"menu_group": "drop_4"}))],
            *[({"x": {**good, "category": "chord", **patch}}, field)
              for field, patch in (("inversion", {"menu_group": "drop_2"}),
                                   ("menu_group", {"inversion": 0}))],
            *[({"x": {**good, "category": "scale", field: value}}, field)
              for field, value in (("inversion", 0), ("menu_group", "drop_2"))],
        ]
        for data, fragment in bad:
            with self.subTest(bad=data):
                with self.assertRaisesMessage(theory.ConfigError, fragment):
                    load_scales(data)
