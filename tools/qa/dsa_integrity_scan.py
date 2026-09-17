"""Phase D requirement 11 — frontend DSA integrity scan.

The frontend may ONLY do: coordinate -> screen transformation, rendering, hit
testing, UI state and display-only calculations.  It must not implement a Quad
Tree, an R-Tree, an MBR builder, a nearest-neighbour search, a spatial range
algorithm, Haversine, point-to-segment distance, or pull in a spatial-index
package.

Run:  python3 tools/qa/dsa_integrity_scan.py
"""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
SRC = os.path.join(ROOT, 'frontend', 'src')
PKG = os.path.join(ROOT, 'frontend', 'package.json')

# Forbidden: code that would mean the frontend is doing the DSA itself.
BANNED_CODE = [
    (r'\bsubdivide\b', 'quad-tree subdivision'),
    (r'\binsert\s*\(', 'tree insertion'),
    (r'least[_ ]?enlargement', 'R-Tree least-enlargement'),
    (r'\bquadratic[_ ]?split\b|\bpick[_ ]?seeds?\b', 'R-Tree quadratic split'),
    (r'\bhaversine\b', 'Haversine distance'),
    (r'\bsplit_node\b|\bsplitNode\b', 'node splitting'),
    (r'\bpoint_to_segment\b|\bpointToSegment\b|\bsegment_distance\b', 'point-to-segment distance'),
    (r'\bmin_distance\b|\bmindist\b', 'R-Tree min-distance pruning'),
    (r'\bknn\b|\bk_nearest\b|\bkNearest\b', 'kNN implementation'),
    (r'\bnearest_neighbor\b|\bnearestNeighbor\b', 'nearest-neighbour implementation'),
    (r'\bbrute_force\b|\bbruteForce\b', 'brute-force scan'),
]

# Spatial-index npm packages that must never appear.
BANNED_DEPS = [
    'rbush', 'flatbush', 'kdbush', 'geokdbush', 'rtree', 's2geometry',
    'leaflet', 'mapbox-gl', 'ol', 'geotiff', 'turf', 'shapely',
]

# Allowed: the only real maths in the codebase.
ALLOWED = [
    (os.path.join('lib', 'projection.js'), 'Math.hypot', 'projection self-check (verifies the canvas transform against backend coords)'),
    (os.path.join('components', 'canvas', 'SpatialCanvas.jsx'), 'area', 'hit-test: pick the SMALLEST rectangle under the cursor'),
]


def strip_strings(text):
    """Blank out string/template literals.

    Needed because the frontend legitimately contains the WORDS 'knn' and
    'nearest_neighbor' (they are backend query-type values sent as parameters)
    and prose describing what the BACKEND's R-Tree does.  Those are data, not
    algorithms.  A match inside a literal is reported as informational; a match
    in real code is a failure.
    """
    out, i, n = [], 0, len(text)
    quote = None
    while i < n:
        c = text[i]
        if quote:
            if c == '\\':
                out.append('  ')
                i += 2
                continue
            if c == quote:
                quote = None
                out.append(' ')
                i += 1
                continue
            out.append('\n' if c == '\n' else ' ')
            i += 1
            continue
        if c in '\'"`':
            quote = c
            out.append(' ')
            i += 1
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def strip_comments(text):
    """Blank out // and /* */ comments and JSX comments so only CODE is scanned."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            while i < n and text[i] != '\n':
                out.append(' ')
                i += 1
        elif c == '/' and i + 1 < n and text[i + 1] == '*':
            while i < n and not (text[i] == '*' and i + 1 < n and text[i + 1] == '/'):
                out.append('\n' if text[i] == '\n' else ' ')
                i += 1
            out.append('  ')
            i += 2
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def strip_jsx_text(text):
    """Blank out JSX TEXT NODES — the prose written between > and < in JSX.

    Same reasoning as strip_strings(): the UI legitimately writes the words
    'kNN', 'quadratic split' and 'least enlargement' in labels and explanation
    cards that describe what the BACKEND does.  That is display text, not an
    algorithm, so it is classified like a string literal instead of like code.

    Only .jsx/.tsx files are treated this way, because there '>' and '<'
    delimit markup; in .js they are comparisons.  The '=>' case is skipped so
    an arrow function body is never mistaken for markup.  Every mention is
    still printed in the "Mentions found anywhere" section of the report, so
    nothing becomes invisible — only its classification changes.
    """
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '>' and not (i > 0 and text[i - 1] == '='):
            out.append('>')
            i += 1
            j = i
            while j < n and text[j] not in '<\n':
                j += 1
            if j < n and text[j] == '<':
                out.append(' ' * (j - i))
                i = j
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def main():
    print('=' * 78)
    print('FRONTEND DSA INTEGRITY SCAN')
    print('=' * 78)
    print(f'scanning: {SRC}\n')

    files = []
    for dirpath, _, names in os.walk(SRC):
        for name in names:
            if name.endswith(('.js', '.jsx', '.ts', '.tsx')):
                files.append(os.path.join(dirpath, name))
    print(f'{len(files)} source files\n')

    findings = []      # real code -> failure
    literal_only = []  # inside a string literal -> informational
    for path in sorted(files):
        raw = open(path, encoding='utf-8').read()
        code = strip_comments(raw)
        if path.endswith(('.jsx', '.tsx')):
            code = strip_jsx_text(code)
        code_no_strings = strip_strings(code)
        rel = os.path.relpath(path, SRC)
        for pattern, label in BANNED_CODE:
            for m in re.finditer(pattern, code_no_strings, re.IGNORECASE):
                line = code_no_strings[:m.start()].count('\n') + 1
                findings.append((rel, line, label, code.splitlines()[line - 1].strip()[:90]))
            for m in re.finditer(pattern, code, re.IGNORECASE):
                line = code[:m.start()].count('\n') + 1
                if not re.search(pattern, code_no_strings.splitlines()[line - 1], re.IGNORECASE):
                    literal_only.append((rel, line, label, raw.splitlines()[line - 1].strip()[:90]))

    if findings:
        print('BANNED CONSTRUCT IN REAL CODE (comments and string literals excluded):')
        for rel, line, label, snippet in findings:
            print(f'  {rel}:{line}  [{label}]  {snippet}')
    else:
        print('[PASS] no Quad Tree / R-Tree / MBR / kNN / Haversine / point-to-segment')
        print('       logic in frontend CODE (comments AND string literals excluded)')

    if literal_only:
        print('\nAppears only in display text (string literals / JSX text — not algorithms):')
        for rel, line, label, snippet in literal_only:
            print(f'  {rel}:{line}  [{label}]  {snippet}')

    # Show that every textual mention is a comment explaining what the frontend
    # does NOT do, so nothing is smuggled in under a comment.
    print('\nMentions found anywhere (code + comments):')
    hits = 0
    for path in sorted(files):
        raw = open(path, encoding='utf-8').read()
        rel = os.path.relpath(path, SRC)
        for pattern, label in BANNED_CODE:
            for m in re.finditer(pattern, raw, re.IGNORECASE):
                line = raw[:m.start()].count('\n') + 1
                text = raw.splitlines()[line - 1].strip()
                is_comment = text.startswith('//') or text.startswith('*') or text.startswith('/*')
                print(f'  {rel}:{line}  {"COMMENT" if is_comment else "CODE   "}  {text[:88]}')
                hits += 1
    if not hits:
        print('  (none)')

    print('\nAllowed numeric operations (deliberately permitted):')
    for rel, token, why in ALLOWED:
        p = os.path.join(SRC, rel)
        if not os.path.exists(p):
            print(f'  [WARN] expected file missing: {rel}')
            continue
        raw = open(p, encoding='utf-8').read()
        code = strip_comments(raw)
        n = len(re.findall(re.escape(token), code, re.IGNORECASE))
        print(f'  {"[OK]  " if n else "[--]  "}{rel}: {token} x{n} in code — {why}')

    print('\nDependencies:')
    deps = {}
    if os.path.exists(PKG):
        data = json.load(open(PKG))
        deps = {**data.get('dependencies', {}), **data.get('devDependencies', {})}
    bad = [d for d in deps if d.lower() in BANNED_DEPS]
    print(f'  {len(deps)} packages: {", ".join(sorted(deps))}')
    if bad:
        print(f'  [FAIL] spatial-index / mapping package present: {bad}')
    else:
        print('  [PASS] no spatial-index or mapping library (no rbush/rtree/leaflet/mapbox/turf)')

    print('\n' + '=' * 78)
    ok = not findings and not bad
    print('DSA INTEGRITY:', 'PASS' if ok else 'FAIL')
    print('=' * 78)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
