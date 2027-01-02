"""Exhaustive tests for the pure functions in practice/theory.py."""

from django.test import SimpleTestCase

from practice import theory

SHARPS = "C C# D D# E F F# G G# A A# B".split()
FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}

# Root fret for keys C..B on each anchor string; the open string maps to 12.
ROOT_FRETS = {
    "root_low_e": [8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7],
    "root_low_a": [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2],
    "root_low_d": [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    "root_low_g": [5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4],
}

FLAT_MAJOR = {
    "Db": "Db Eb F Gb Ab Bb C",
    "Eb": "Eb F G Ab Bb C D",
    "Gb": "Gb Ab Bb Cb Db Eb F",
    "Ab": "Ab Bb C Db Eb F G",
    "Bb": "Bb C D Eb F G A",
}
MAJOR = [0, 2, 4, 5, 7, 9, 11]

SEVENTHS = {
    "major7": ("Major 7", [0, 4, 7, 11]),
    "minor7": ("Minor 7", [0, 3, 7, 10]),
    "dominant7": ("Dominant 7", [0, 4, 7, 10]),
    "minor7b5": ("Minor 7b5", [0, 3, 6, 10]),
    "diminished7": ("Diminished 7", [0, 3, 6, 9]),
}
ORDINALS = ["0th", "1st", "2nd", "3rd"]


def expected_scales():
    """id -> (name, intervals, category, inversion, menu_group)."""
    scales = {
        "major_pentatonic": ("Major Pentatonic", [0, 2, 4, 7, 9], "pentatonic"),
        "minor_pentatonic": ("Minor Pentatonic", [0, 3, 5, 7, 10], "pentatonic"),
        "major_arpeggio": ("Major Arpeggio", [0, 4, 7], "arpeggio"),
        "minor_arpeggio": ("Minor Arpeggio", [0, 3, 7], "arpeggio"),
        "major_scale": ("Major Scale", MAJOR, "scale"),
        "natural_minor_scale":
            ("Natural Minor Scale", [0, 2, 3, 5, 7, 8, 10], "scale"),
    }
    scales = {k: (*v, None, None) for k, v in scales.items()}
    for chord, (name, intervals) in SEVENTHS.items():
        arpeggio = (f"{name} Arpeggio", intervals, "arpeggio")
        scales[f"{chord}_arpeggio"] = (*arpeggio, None, None)
        scales[f"{chord}_drop2_arpeggio"] = (*arpeggio, 0, "drop_2")
        for inversion, nth in enumerate(ORDINALS):
            for infix, group in (("", "drop_2"), ("_drop3", "drop_3")):
                scales[f"{chord}{infix}_chord_{nth}_inv"] = (
                    f"{name} Chord", intervals, "chord", inversion, group)
    # Arpeggio inversions shipped so far.
    for chord, inversion in (("major7", 2), ("dominant7", 2), ("minor7", 1)):
        name, intervals = SEVENTHS[chord]
        scales[f"{chord}_drop2_arpeggio_{ORDINALS[inversion]}_inv"] = (
            f"{name} Arpeggio", intervals, "arpeggio", inversion, "drop_2")
    return scales


class HelperTests(SimpleTestCase):
    def check(self, function, cases, invalid):
        for args, expected in cases:
            with self.subTest(function=function.__name__, args=args):
                self.assertEqual(function(*args), expected)
        for args in invalid:
            with self.subTest(function=function.__name__, invalid=args):
                with self.assertRaises(ValueError):
                    function(*args)

    def test_note_name(self):
        self.check(
            theory.note_name,
            [((pc,), SHARPS[pc % 12]) for pc in range(-12, 24)],
            [("A",), (4.5,), (None,), (True,)])
        with self.assertRaisesMessage(ValueError, "Pitch class must be an int"):
            theory.note_name("A")

    def test_ordinal(self):
        words = ("0th 1st 2nd 3rd 4th 5th 10th 11th 12th 13th 14th 21st 22nd "
                 "23rd 24th 101st 111th 112th 113th").split()
        self.check(
            theory.ordinal, [((int(w[:-2]),), w) for w in words],
            [("2",), (2.0,), (None,), (True,)])

    def test_parsing_and_pitch_classes(self):
        # name: (letter, accidental offset, pitch class)
        cases = {
            **{n: (n, 0, pc) for n, pc in zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11))},
            "C#": ("C", 1, 1), "D#": ("D", 1, 3), "F#": ("F", 1, 6),
            "G#": ("G", 1, 8), "A#": ("A", 1, 10), "E#": ("E", 1, 5),
            "B#": ("B", 1, 0), "Db": ("D", -1, 1), "Eb": ("E", -1, 3),
            "Gb": ("G", -1, 6), "Ab": ("A", -1, 8), "Bb": ("B", -1, 10),
            "Cb": ("C", -1, 11), "Fb": ("F", -1, 4), "F##": ("F", 2, 7),
            "Bbb": ("B", -2, 9), "Cbb": ("C", -2, 10), "B##": ("B", 2, 1),
        }
        invalid = [(x,) for x in
                   ("", "H", "c", "B#b", "Cx", "#", "b", None, 3, True)]
        self.check(theory.parse_note_name,
                   [((n,), c[:2]) for n, c in cases.items()], invalid)
        self.check(theory.note_name_to_pc,
                   [((n,), c[2]) for n, c in cases.items()], invalid)

    def test_keys(self):
        self.assertEqual(theory.KEYS, SHARPS)
        self.assertEqual(theory.FLAT_TO_SHARP, FLATS)
        self.assertEqual(theory.SHARP_TO_FLAT,
                         {sharp: flat for flat, sharp in FLATS.items()})
        self.assertEqual(theory.VALID_KEYS, SHARPS + list(FLATS))
        self.check(
            theory.key_to_pc,
            [((k,), pc) for pc, k in enumerate(SHARPS)]
            + [((f,), SHARPS.index(s)) for f, s in FLATS.items()],
            [(x,) for x in
             ("H", "Cb", "E#", "Bbb", "", "a", "bb", None, 5)])

    def test_anchor_fret(self):
        cases = [((key, anchor), frets[SHARPS.index(FLATS.get(key, key))])
                 for anchor, frets in ROOT_FRETS.items()
                 for key in [*SHARPS, *FLATS]]
        self.check(theory.anchor_fret, cases,
                   [("X", a) for a in ROOT_FRETS] + [("A", "caged")])
        self.assertEqual(theory.anchor_fret("A"), 5)
        self.assertEqual(theory.ANCHOR_STRATEGIES, tuple(ROOT_FRETS))

    def test_spelling(self):
        for key, names in FLAT_MAJOR.items():
            with self.subTest(key=key):
                spelled = theory.spell_scale(key, MAJOR)
                self.assertEqual(
                    [spelled[(theory.key_to_pc(key) + i) % 12] for i in MAJOR],
                    names.split())
        for key in theory.VALID_KEYS:
            with self.subTest(key=key):
                spelled = theory.spell_scale(key, MAJOR)
                self.assertEqual(
                    sorted(n[0] for n in spelled.values()), sorted("ABCDEFG"))
                for pc, name in spelled.items():
                    self.assertEqual(theory.note_name_to_pc(name), pc)
        self.assertIn("E#", theory.spell_scale("F#", MAJOR).values())
        self.check(
            theory.spell_interval,
            [(("Bb", 6), "Fb"), (("C", 6), "Gb"), (("Gb", 17), "Cb"),
             (("C", 1), "Db"), (("C", 8), "Ab")],
            [("Gb", bad) for bad in ("2", 2.0, None, True)])


class ScaleTests(SimpleTestCase):
    def test_all_scales_literal(self):
        scales = theory.load_scales()
        fields = ("name", "intervals", "category", "inversion", "menu_group")
        self.assertEqual(
            {k: tuple(v[f] for f in fields) for k, v in scales.items()},
            expected_scales())
        self.assertEqual(theory.scale_names(),
                         [spec["name"] for spec in scales.values()])
        self.assertEqual(theory.MENU_GROUP_LABELS,
                         {"drop_2": "Drop 2", "drop_3": "Drop 3"})


class ResolveFormTests(SimpleTestCase):
    def test_every_form_in_every_key(self):
        """All forms x all 17 key spellings against an independent model:
        the authored TAB slid by the key's distance from A, then by octaves
        until its lowest fret is in [1, 12]."""
        scales = theory.load_scales()
        for form_id, form in theory.load_fingerings().items():
            intervals = scales[form["scale"]]["intervals"]
            authored = [(string, fret)
                        for label, string in theory.TAB_STRINGS.items()
                        for fret in form["tab"][label]]
            lowest = min(fret for _, fret in authored)
            for key in theory.VALID_KEYS:
                with self.subTest(form=form_id, key=key):
                    root = SHARPS.index(FLATS.get(key, key))
                    start = (lowest + root - SHARPS.index("A") - 1) % 12 + 1
                    names = (theory.spell_scale(key, intervals)
                             if key in FLATS else SHARPS)
                    expected = []
                    for string, fret in authored:
                        fret += start - lowest
                        pc = (theory.STANDARD_TUNING[string] + fret) % 12
                        expected.append({
                            "string": string, "fret": fret, "pitch_class": pc,
                            "note_name": names[pc], "is_root": pc == root})
                    window_start, notes = theory.resolve_form(form_id, key)
                    # List equality also pins play order: low string first.
                    self.assertEqual((window_start, notes), (start, expected))
                    self.assertEqual(
                        {(n["pitch_class"] - root) % 12 for n in notes},
                        set(intervals))
                    self.assertLess(
                        max(n["fret"] for n in notes) - start,
                        theory.WINDOW_SIZE)

    def test_hand_checked_examples(self):
        """Literal frets, so the model above can't be wrong unnoticed."""
        # (form, key): (window start, frets for strings 6..1)
        cases = {
            # Upward octave shifts.
            ("major-scale-e-root-4th-finger-form", "F"):
                (9, "13|10 12 13|10 12|9 10 12|10 11 13|10 12 13"),
            ("major-scale-a-root-4th-finger-form", "B"):
                (11, "|14|11 13 14|11 13|11 12 14|11 12 14"),
            ("major-scale-e-root-1st-finger-form", "E"):
                (12, "12 14 16|12 14 16|13 14 16|13 14 16|14 16 17|14 16 17"),
            ("minor-pentatonic-g-shape", "C"):
                (5, "6 8|6 8|5 8|5 8|6 8|6 8"),
            ("major-scale-e-root-2nd-finger-form", "C"):
                (7, "8 10|7 8 10|7 9 10|7 9 10|8 10|7 8"),
        }
        for (form_id, key), (start, strings) in cases.items():
            with self.subTest(form=form_id, key=key):
                window_start, notes = theory.resolve_form(form_id, key)
                got = "|".join(
                    " ".join(str(n["fret"]) for n in notes if n["string"] == s)
                    for s in range(6, 0, -1))
                self.assertEqual((window_start, got), (start, strings))

    def test_flat_major_forms_spell_the_expected_names(self):
        for form_id, form in theory.load_fingerings().items():
            if form["scale"] != "major_scale":
                continue
            for key, names in FLAT_MAJOR.items():
                with self.subTest(form=form_id, key=key):
                    _, notes = theory.resolve_form(form_id, key)
                    self.assertEqual({n["note_name"] for n in notes},
                                     set(names.split()))

    def test_unknown_form_or_key_raises(self):
        for args in (("no-such-form", "A"),
                     ("major-scale-e-root-1st-finger-form", "H")):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    theory.resolve_form(*args)
