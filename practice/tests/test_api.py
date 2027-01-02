"""Tests for the page and API endpoints."""

import itertools
import random
import re
from collections import Counter
from unittest import mock

from django.test import SimpleTestCase

from practice import theory, views

ROUND_KEYS = {"scale", "key", "direction", "form_id", "category",
              "display_label", "caged_shape", "starting_finger",
              "window_start", "notes"}
SEVENTHS = ("major7", "minor7", "dominant7", "minor7b5", "diminished7")
CHORDS = {infix: ",".join(
    f"{chord}{infix}_chord_{nth}_inv"
    for chord in SEVENTHS for nth in ("0th", "1st", "2nd", "3rd"))
    for infix in ("", "_drop3")}

# Start-menu checkboxes in page order: (heading, label, scale ids).
MENU = [
    ("Scales", "Pentatonic Scales", "major_pentatonic,minor_pentatonic"),
    ("Scales", "Major Scale", "major_scale"),
    ("Scales", "Natural Minor Scale", "natural_minor_scale"),
    ("Arpeggios", "Diatonic 7", "major7_arpeggio,minor7_arpeggio,"
     "dominant7_arpeggio,minor7b5_arpeggio"),
    ("Arpeggios", "Diminished 7", "diminished7_arpeggio"),
    ("Arpeggios", "Drop 2", ",".join(
        [f"{chord}_drop2_arpeggio" for chord in SEVENTHS]
        + ["major7_drop2_arpeggio_2nd_inv", "dominant7_drop2_arpeggio_2nd_inv",
           "minor7_drop2_arpeggio_1st_inv"])),
    ("Chord Inv.", "Drop 2", CHORDS[""]),
    ("Chord Inv.", "Drop 3", CHORDS["_drop3"]),
]

# Literal markup the page (and app.js) relies on, in page order.
PAGE = [
    "<title>ScaleRunner</title>",
    '<h1 class="app-title" title="Back to menu">',
    'aria-label="ScaleRunner"', ">Scale</tspan>", ">Runner</tspan>",
    'id="start-screen"', 'aria-label="Timer length"', 'id="timer-1"',
    'id="strings-6"', 'id="strings-7"', 'title="Coming soon"', ">soon</span>",
    ">Practice Exercises</span>", ">Scales</button>", ">Arpeggios</button>",
    ">Chord Inv.</button>", 'id="start-wrap"', 'id="exercise-hint"',
    "Pick at least one exercise", 'id="start-btn"', "Tip: during a round",
    "for correct", "for incorrect", 'id="round-label"',
    'id="round-direction"', 'id="tab"',
]


class IndexPageTests(SimpleTestCase):
    def setUp(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.html = response.content.decode()

    def test_markup_present_and_in_order(self):
        positions = [self.html.find(fragment) for fragment in PAGE]
        self.assertNotIn(-1, positions,
                         [f for f in PAGE if f not in self.html])
        self.assertEqual(positions, sorted(positions))

    def test_control_defaults(self):
        for element_id, attributes in (
                ("strings-6", ('value="6"', "checked")),
                ("strings-7", ('value="7"', "disabled")),
                ("exercise-hint", ("hidden",))):
            with self.subTest(element_id):
                tag = re.search(rf'<[^<>]*id="{element_id}"[^<>]*>', self.html)
                for attribute in attributes:
                    self.assertIn(attribute, tag[0])
        self.assertIn('role="radiogroup"', self.html)
        self.assertIn('role="img"', self.html)

    def test_exercise_menu_is_exact(self):
        """Every playable scale exactly once, grouped, labelled and checked."""
        found = re.findall(
            r'class="group-toggle"[^>]*>([^<]*)</button>|'
            r'class="exercise-checkbox"\s+value="([^"]*)"[^>]*checked>'
            r'.*?class="exercise-name">([^<]*)</span>', self.html, re.S)
        items, heading = [], None
        for title, value, label in found:
            if title:
                heading = title
            else:
                items.append((heading, label, value))
        self.assertEqual(items, MENU)
        self.assertEqual(
            sorted(i for *_, value in MENU for i in value.split(",")),
            sorted({f["scale"] for f in theory.load_fingerings().values()}))


class ApiMixin:
    def get_round(self, scales=None):
        """One successful, fully validated round."""
        response = self.client.get(
            "/api/round/", {} if scales is None else {"scales": scales})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        data = response.json()
        self.assertEqual(set(data), ROUND_KEYS)
        form = theory.load_fingerings()[data["form_id"]]
        for field in ("category", "display_label", "caged_shape",
                      "starting_finger"):
            self.assertEqual(data[field], form[field])
        self.assertEqual(data["scale"],
                         theory.load_scales()[form["scale"]]["name"])
        # Chords reveal all notes at once, so carry no direction.
        self.assertIn(data["direction"], [None] if form["category"] == "chord"
                      else theory.DIRECTIONS)
        # resolve_form is verified exhaustively in test_theory.
        self.assertEqual(
            (data["window_start"], data["notes"]),
            theory.resolve_form(data["form_id"], data["key"]))
        return data


class RoundApiTests(ApiMixin, SimpleTestCase):
    def test_unfiltered_rounds_cover_the_whole_domain(self):
        # Coupon collector: 40 expected hits for the rarest form keeps
        # P(never drawn) negligible.
        sizes = Counter(views.PARENT_BY_CATEGORY[f["category"]]
                        for f in theory.load_fingerings().values())
        rounds = [self.get_round()
                  for _ in range(len(sizes) * max(sizes.values()) * 40)]
        self.assertEqual({r["form_id"] for r in rounds},
                         set(theory.load_fingerings()))
        self.assertEqual({r["direction"] for r in rounds},
                         {*theory.DIRECTIONS, None})
        self.assertEqual({r["key"] for r in rounds}, set(theory.VALID_KEYS))
        self.assertEqual(theory.DIRECTIONS, ["Ascending", "Descending"])

    def test_post_is_rejected(self):
        for url in ("/api/round/", "/api/round/?scales=major_scale"):
            with self.subTest(url):
                self.assertEqual(self.client.post(url).status_code, 405)


class RoundFilterTests(ApiMixin, SimpleTestCase):
    def forms_of(self, *scale_ids):
        return {form_id for form_id, form in theory.load_fingerings().items()
                if form["scale"] in scale_ids}

    def test_filter_serves_exactly_the_requested_forms(self):
        cases = {
            "major_pentatonic": ("major_pentatonic",),
            "major_scale,minor7_arpeggio": ("major_scale", "minor7_arpeggio"),
            "major_scale,major_scale": ("major_scale",),
            "major_scale,": ("major_scale",),
            # Formless ids alongside a playable one are harmless.
            "major_arpeggio,major_scale": ("major_scale",),
        }
        for param, scale_ids in cases.items():
            with self.subTest(param):
                seen = {self.get_round(param)["form_id"] for _ in range(100)}
                self.assertEqual(seen, self.forms_of(*scale_ids))

    def test_every_scale_id_alone(self):
        """Playable ids serve rounds; formless ids are a 400, never a 500."""
        for scale_id in theory.load_scales():
            with self.subTest(scale=scale_id):
                if self.forms_of(scale_id):
                    form_id = self.get_round(scale_id)["form_id"]
                    self.assertIn(form_id, self.forms_of(scale_id))
                else:
                    response = self.client.get(
                        f"/api/round/?scales={scale_id}")
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(scale_id,
                                  response.json()["errors"]["scales"])
        self.get_round(",".join(theory.load_scales()))

    def test_bad_filters_are_400_naming_the_problem(self):
        cases = {
            "": "non-empty", ",,": "non-empty",
            "phrygian": "phrygian", "major scale": "major scale",
            "MAJOR_SCALE": "MAJOR_SCALE", "%20": "%20",
            "x" * 500: "x" * 500, "мажор": "мажор",
            "major_scale,phrygian,nope": "['nope', 'phrygian'] (known: ",
        }
        for param, fragment in cases.items():
            with self.subTest(param[:30]):
                response = self.client.get("/api/round/", {"scales": param})
                self.assertEqual(response.status_code, 400)
                self.assertIn(fragment, response.json()["errors"]["scales"])

    def test_draw_uses_only_the_filtered_pool(self):
        expected = [f for f, form in theory.load_fingerings().items()
                    if form["scale"] == "minor_pentatonic"]
        with mock.patch("practice.views.random.choice",
                        side_effect=random.choice) as spy:
            self.client.get("/api/round/?scales=minor_pentatonic")
        pools = [c.args[0] for c in spy.call_args_list
                 if c.args[0] is not theory.KEYS
                 and c.args[0] is not theory.DIRECTIONS]
        # Parent draw, then form draw.
        self.assertEqual(pools, [[expected], expected])


class RoundKeySpellingTests(ApiMixin, SimpleTestCase):
    def test_accidental_keys_flip_to_flats_half_the_time(self):
        """Every key x both sides of the coin; naturals never toss it."""
        for key in theory.KEYS:
            for coin in (0.0, 0.49999, 0.5, 0.99999):
                with self.subTest(key=key, coin=coin):
                    def choose(seq, key=key):
                        return key if seq is theory.KEYS else seq[0]

                    with mock.patch("practice.views.random.choice",
                                    side_effect=choose), \
                         mock.patch("practice.views.random.random",
                                    return_value=coin) as toss:
                        data = self.get_round()
                    accidental = key in theory.SHARP_TO_FLAT
                    self.assertEqual(
                        data["key"],
                        theory.SHARP_TO_FLAT[key]
                        if accidental and coin < 0.5 else key)
                    self.assertEqual(toss.called, accidental)


class PickFormIdTests(SimpleTestCase):
    """_pick_form_id: a picker parent first, then a form inside it."""

    def setUp(self):
        self.fingerings = theory.load_fingerings()
        self.by_parent = {}
        for form_id, form in self.fingerings.items():
            parent = views.PARENT_BY_CATEGORY[form["category"]]
            self.by_parent.setdefault(parent, []).append(form_id)

    def test_parents_match_picker_headings(self):
        headings = {group["label"] for group in views._exercise_groups()}
        self.assertEqual(set(views.PARENT_BY_CATEGORY.values()), headings)
        self.assertEqual(set(self.by_parent), headings)

    def test_every_parent_subset_reaches_each_form_exactly_once(self):
        """Each non-empty parent set walks its full (parent, index) grid."""
        parents = sorted(self.by_parent)
        for size in range(1, len(parents) + 1):
            for subset in itertools.combinations(parents, size):
                pools = [self.by_parent[p] for p in subset]
                form_ids = [f for pool in pools for f in pool]
                for i, pool in enumerate(pools):
                    for j, expected in enumerate(pool):
                        with self.subTest(parents=subset, parent=i, index=j):
                            picks = iter((i, j))
                            offered = []

                            def choose(seq):
                                offered.append(seq)
                                return seq[next(picks)]

                            with mock.patch("practice.views.random.choice",
                                            side_effect=choose):
                                got = views._pick_form_id(
                                    form_ids, self.fingerings)
                            self.assertEqual(got, expected)
                            self.assertEqual(offered, [pools, pool])

    def test_full_pool_parents_are_equally_likely(self):
        draws = 60000
        with mock.patch("practice.views.random", random.Random(20261011)):
            counts = Counter(
                views._pick_form_id(list(self.fingerings), self.fingerings)
                for _ in range(draws))
        for parent, forms in self.by_parent.items():
            with self.subTest(parent=parent):
                self.assertAlmostEqual(
                    sum(counts[f] for f in forms) / draws, 1 / 3, delta=0.01)
                share = 1 / (3 * len(forms))
                for form_id in forms:
                    self.assertAlmostEqual(
                        counts[form_id] / draws, share, delta=share * 0.25)
