from backend.extraction.box_snapping import find_candidates, snap_locations

# (x0, y0, x1, y1, text) normalized
WORDS = [
    (0.10, 0.10, 0.20, 0.12, "Total:"),
    (0.22, 0.10, 0.35, 0.12, "$12,623.04"),
    (0.10, 0.20, 0.14, 0.22, "Qty"),
    (0.50, 0.30, 0.52, 0.32, "1"),
    (0.60, 0.30, 0.70, 0.32, "120.00"),
    (0.50, 0.40, 0.52, 0.42, "1"),
    (0.10, 0.50, 0.30, 0.52, "Notes:"),
    (0.32, 0.50, 0.60, 0.52, "PO#GF-2024-118."),
    (0.10, 0.60, 0.25, 0.62, "Sacramento,"),
    (0.26, 0.60, 0.30, 0.62, "CA"),
]


def test_exact_value_ignores_symbols():
    assert find_candidates(WORDS, "12,623.04") == [{"x0": 0.22, "y0": 0.10, "x1": 0.35, "y1": 0.12}]


def test_multi_word_value():
    assert find_candidates(WORDS, "Sacramento, CA") == [{"x0": 0.10, "y0": 0.60, "x1": 0.30, "y1": 0.62}]


def test_short_value_does_not_match_inside_other_numbers():
    boxes = find_candidates(WORDS, "1")
    assert len(boxes) == 2  # the two standalone "1"s, not "120.00" or "$12,623.04"


def test_long_value_glued_to_other_text():
    assert find_candidates(WORDS, "GF-2024-118") == [{"x0": 0.32, "y0": 0.50, "x1": 0.60, "y1": 0.52}]


def test_snap_picks_occurrence_nearest_claude_box():
    locs = [{"field": "line_items.1.quantity", "page": 1, "source_text": "1",
             "box": {"x0": 0.49, "y0": 0.43, "x1": 0.53, "y1": 0.45}}]
    out = snap_locations(locs, [WORDS], {"line_items": [{}, {"quantity": "1"}]})
    assert out[0]["box"] == {"x0": 0.50, "y0": 0.40, "x1": 0.52, "y1": 0.42}
    assert out[0]["snapped"] is True


def test_no_text_layer_keeps_claude_box():
    locs = [{"field": "notes", "page": 1, "source_text": "x", "box": {"x0": 0, "y0": 0, "x1": 1, "y1": 1}}]
    assert snap_locations(locs, [[]], {"notes": "x"}) == locs


def test_falls_back_to_value_when_source_text_not_found():
    locs = [{"field": "totals.total_amount", "page": 1, "source_text": "US$ 12.623,04", "box": None}]
    out = snap_locations(locs, [WORDS], {"totals": {"total_amount": "12623.04"}})
    assert out[0]["box"]["x0"] == 0.22
