import random

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from . import theory


# Picker heading per form category. An unknown category fails loudly.
PARENT_BY_CATEGORY = {"pentatonic": "Scales", "scale": "Scales",
                      "arpeggio": "Arpeggios", "chord": "Chord Inv."}

# Scales sharing one start-menu checkbox: scale id -> its label.
MENU_BUNDLES = {
    **dict.fromkeys(["major_pentatonic", "minor_pentatonic"],
                    "Pentatonic Scales"),
    **dict.fromkeys(["major7_arpeggio", "minor7_arpeggio",
                     "dominant7_arpeggio", "minor7b5_arpeggio"], "Diatonic 7"),
}


def _exercise_groups():
    """Group scales for the start-menu picker.

    One checkbox per bundle name, voicing menu_group or scale name; its value
    is the comma-joined scale ids. Formless scales are omitted.
    """
    playable = {form["scale"] for form in theory.load_fingerings().values()}
    groups = {"Scales": {}, "Arpeggios": {}, "Chord Inv.": {}}
    for scale_id, spec in theory.load_scales().items():
        if scale_id not in playable:
            continue
        if spec["menu_group"]:
            label = theory.MENU_GROUP_LABELS[spec["menu_group"]]
        else:
            label = MENU_BUNDLES.get(
                scale_id, spec["name"].removesuffix(" Arpeggio"))
        parent = PARENT_BY_CATEGORY[spec["category"]]
        groups[parent].setdefault(label, []).append(scale_id)
    return [{"label": parent,
             "items": [{"id": ",".join(ids), "name": name}
                       for name, ids in items.items()]}
            for parent, items in groups.items()]


def _pick_form_id(form_ids, fingerings):
    """Draw a form id parent-first: a picker parent uniformly, then a form
    uniformly within it. Keeps Chord Inv.'s 80 variations from swamping the
    scale and arpeggio forms when everything is ticked.
    """
    pools = {}
    for form_id in form_ids:
        parent = PARENT_BY_CATEGORY[fingerings[form_id]["category"]]
        pools.setdefault(parent, []).append(form_id)
    return random.choice(random.choice(list(pools.values())))


def index(request):
    """Single-page practice game."""
    return render(request, "practice/index.html",
                  {"exercise_groups": _exercise_groups()})


@require_GET
def api_round(request):
    """Return a randomised practice round as JSON.

    A round = (fingering form, key, direction). The form is drawn
    parent-first (see _pick_form_id); key and direction are uniform. The
    form pool is optionally narrowed by ?scales=.
    """
    fingerings = theory.load_fingerings()
    scales = theory.load_scales()

    form_ids = list(fingerings)
    # ?scales=a,b narrows the pool to those scale ids. Empty tokens are
    # dropped; an empty, unknown or formless filter is a 400. (major/minor
    # arpeggio ship no forms.)
    scales_param = request.GET.get("scales")
    if scales_param is not None:
        wanted = {s for s in scales_param.split(",") if s}
        if not wanted:
            return JsonResponse({"errors": {
                "scales": "Must be a non-empty comma-separated list of "
                          f"scale ids (known: {list(scales)}).",
            }}, status=400)
        unknown = sorted(wanted - set(scales))
        if unknown:
            return JsonResponse({"errors": {
                "scales": f"Unknown scale id(s): {unknown} "
                          f"(known: {list(scales)}).",
            }}, status=400)
        form_ids = [f for f in form_ids if fingerings[f]["scale"] in wanted]
        if not form_ids:
            return JsonResponse({"errors": {
                "scales": "No playable forms for scale id(s): "
                          f"{sorted(wanted)}.",
            }}, status=400)
    form_id = _pick_form_id(form_ids, fingerings)
    key = random.choice(theory.KEYS)
    # Serve accidental keys as their flat spelling half the time.
    if key in theory.SHARP_TO_FLAT and random.random() < 0.5:
        key = theory.SHARP_TO_FLAT[key]

    form = fingerings[form_id]
    # Chords reveal all notes at once, so no direction.
    direction = None if form["category"] == "chord" else random.choice(theory.DIRECTIONS)
    window_start, notes = theory.resolve_form(form_id, key)
    return JsonResponse({
        "scale": scales[form["scale"]]["name"],
        "key": key,
        "direction": direction,
        "form_id": form_id,
        "category": form["category"],
        "display_label": form["display_label"],
        # XOR by category; both None for chords and voicing arpeggios.
        "caged_shape": form["caged_shape"],
        "starting_finger": form["starting_finger"],
        "window_start": window_start,
        "notes": notes,
    })
