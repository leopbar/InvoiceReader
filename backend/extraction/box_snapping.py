"""
Snap Claude's approximate boxes to the exact word positions from a PDF's text layer.

Claude reads the value correctly but its box can be off by a line or so. When the
page has a text layer we find the printed value among the page's words and use
their exact box. If the value occurs several times (e.g. "1" or "USD"), the
occurrence closest to Claude's box wins. Scans and photos have no text layer, so
their boxes are left as Claude returned them.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

Word = Tuple[float, float, float, float, str]

MAX_WORDS_PER_VALUE = 40          # multi-line addresses can span many words
_NON_ALNUM = re.compile(r"[^0-9a-z@]+")


def _norm(text: str) -> str:
    return _NON_ALNUM.sub("", (text or "").lower())


def _value_text(data: Dict[str, Any], path: str) -> Optional[str]:
    cur: Any = data
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)] if part.isdigit() and int(part) < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return None if cur is None or isinstance(cur, (dict, list)) else str(cur)


def _union(words: Sequence[Word]) -> Dict[str, float]:
    return {
        "x0": min(w[0] for w in words),
        "y0": min(w[1] for w in words),
        "x1": max(w[2] for w in words),
        "y1": max(w[3] for w in words),
    }


def _center(b: Dict[str, float]) -> Tuple[float, float]:
    return (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2


def find_candidates(words: List[Word], target: str) -> List[Dict[str, float]]:
    """Boxes of every run of consecutive words whose text equals `target` (ignoring case/punctuation).

    A run may start or end in the middle of a word ("Total: 12,623.04" matches "12,623.04"),
    in which case only the words that contain the value are boxed.
    """
    t = _norm(target)
    if not t:
        return []
    normed = [_norm(w[4]) for w in words]
    exact: List[Dict[str, float]] = []
    partial: List[Dict[str, float]] = []
    for i in range(len(words)):
        if not normed[i]:
            continue
        acc = ""
        for j in range(i, min(len(words), i + MAX_WORDS_PER_VALUE)):
            acc += normed[j]
            if acc == t:
                exact.append(_union(words[i:j + 1]))
                break
            # Value glued to other text inside a word ("PO#GF-118." vs "GF-118"). Only for
            # values long enough not to match by accident ("1" is inside "120.00").
            if len(t) >= 4 and t in acc:
                start = i
                while start < j and t in "".join(normed[start + 1:j + 1]):
                    start += 1
                box = _union(words[start:j + 1])
                if box not in partial:     # runs starting at earlier words end at the same value
                    partial.append(box)
                break
            if len(acc) >= len(t) + 40 or not t.startswith(acc) and len(t) < 4:
                break
    return exact or partial


def _best(candidates: List[Dict[str, float]], hint: Optional[Dict[str, float]]) -> Dict[str, float]:
    if not hint or len(candidates) == 1:
        return candidates[0]
    hx, hy = _center(hint)
    # Vertical distance matters more: Claude's x is usually closer than its y.
    return min(candidates, key=lambda b: abs(_center(b)[0] - hx) + 1.5 * abs(_center(b)[1] - hy))


def snap_locations(locations: List[Dict[str, Any]], page_words: List[List[Word]], data: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not page_words or not any(page_words):
        return locations
    snapped = []
    for loc in locations:
        page_idx = (loc.get("page") or 1) - 1
        words = page_words[page_idx] if 0 <= page_idx < len(page_words) else []
        new_loc = dict(loc)
        if words:
            candidates = []
            for text in (loc.get("source_text"), _value_text(data, loc["field"])):
                if text:
                    candidates = find_candidates(words, text)
                    if candidates:
                        break
            if candidates:
                new_loc["box"] = _best(candidates, loc.get("box"))
                new_loc["snapped"] = True
        snapped.append(new_loc)
    return snapped
