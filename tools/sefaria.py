"""Downloads Sefaria's verse numbering for every book in corpus.BOOKS, for build.py to check ours against it.

    python tools/sefaria.py            # the books not yet in tools/source/sefaria.json
    python tools/sefaria.py Josh Judg  # these books again

For every chapter it keeps only the first and the last word of every verse, as consonants (corpus.cons), from the
text of Sefaria's Hebrew version ("Miqra according to the Masorah"), with the ketiv in parentheses left out.
Written to tools/source/sefaria.json: {"Exod": {"20": [["אנכי", "עבדים"], ...], ...}, ...}
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from corpus import BOOKS, cons  # noqa: E402

OUT = Path(__file__).parent / "source" / "sefaria.json"
API = "https://www.sefaria.org/api"


def get(url):
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tanakh-quiz build check"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            if i == 3:
                raise
            print("retry", url, e)
            time.sleep(3)


def words(html):
    t = re.sub(r"<[^>]+>", "", html).replace("&nbsp;", " ")
    t = re.sub(r"\{[^}]*\}", " ", t)  # {ס} {פ}
    t = re.sub(r"\([^)]*\)", " ", t)  # the ketiv, in parentheses
    t = t.replace("[", " ").replace("]", " ")
    return cons(t).split()


def fetch(code, name):
    shape = get(f"{API}/shape/{name}")[0]["chapters"]
    out = {}
    for c, n in enumerate(shape, 1):
        d = get(f"{API}/v3/texts/{name}.{c}?version=hebrew")
        vs = d["versions"][0]["text"]
        if len(vs) != n:
            sys.exit(f"{name} {c}: the shape says {n} verses, the text has {len(vs)}")
        out[str(c)] = [[w[0], w[-1]] if w else ["", ""] for w in map(words, vs)]
        print(name, c, n)
    return out


if __name__ == "__main__":
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    want = sys.argv[1:] or [c for c, _, _ in BOOKS if c not in data]
    for code, name, _ in BOOKS:
        if code in want:
            data[code] = fetch(code, name)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("written", OUT)
