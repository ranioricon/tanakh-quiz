"""Builds questions.js from tools/questions/*.json and the text of the Torah and the Prophets, and checks every question.

    python tools/build.py          # check, and write questions.js and review-sample.csv only if there are no errors

Checks:
- every reference exists in the text;
- "complete the verse" (v): the opening is found in the verse, and wherever it appears in the text it continues
  with the same words (otherwise there would be two right answers); the right answer is the next n words of the
  source itself; a wrong answer is never what follows the opening anywhere in the text, never the start of the
  verse's own continuation, and all its words exist in the text (their niqqud is taken from it);
- "who said to whom" (s): the quote is in the referenced verses and nowhere else in the text, and the evidence
  words (speaker and listener) are in the referenced verses;
- fact (f): the evidence words are in the referenced verses;
- four different answers, no duplicate questions, and the count per book, level and type;
- the parashot (tools/parashot.json): 54, each starting right after the one before it, together covering every verse
  of the five books; every question gets the parasha of its verses (p), and may not cross from one parasha to another.
  In the Prophets every chapter takes the place of a parasha: the units after the 54 parashot are the chapters, book
  by book, and a question there may not cross from one chapter to another;
- the Former Prophets: at least 8 questions in every chapter with a story, 3 in a chapter of lists (LISTS), and
  FAMILY's number in a chapter whose story is not for a family game;
- the Latter Prophets (LATER): at least 1 question in every chapter, and 3 a chapter on average in the whole book;
- the numbering of the verses is the same as Sefaria's (tools/source/sefaria.json), where MERGED, MOVED and EMPTY
  don't say otherwise.
Warnings (for a look by eye): a wrong answer of a fact question whose words appear in its verses.

    python tools/build.py -p       # also print the parashot report (it is always written to parashot-report.csv)
"""
import csv
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from corpus import BOOKS, TORAH, cons, load, text  # noqa: E402

ROOT = Path(__file__).parent.parent
QDIR = Path(__file__).parent / "questions"
FILES = {"Gen": "genesis.json", "Exod": "exodus.json", "Lev": "leviticus.json", "Num": "numbers.json", "Deut": "deuteronomy.json",
         "Josh": "joshua.json", "Judg": "judges.json", "1Sam": "samuel1.json", "2Sam": "samuel2.json",
         "1Kgs": "kings1.json", "2Kgs": "kings2.json", "Isa": "isaiah.json"}
MIN_PER_BOOK = 60
PER_LEVEL = 30  # the target: 90 questions a book, 30 at each level (10 v, 8 s, 12 f)
TYPES = {"v": "השלם את הפסוק", "s": "מי אמר למי", "f": "שאלת עובדה"}
LEVELS = {1: "קל", 2: "בינוני", 3: "קשה"}
# the Prophets are counted by chapters: at least 8 questions in a chapter with a story, and 3 in a chapter of lists of
# cities and borders (these chapters)
PER_CHAPTER, PER_LIST = 8, 3
LISTS = {"Josh": {12, 13, 15, 16, 17, 19, 20, 21}}
# chapters whose story is not for a family game: only general questions, or none. Their least number of questions.
# Judges 19 (the concubine in Gibeah): none. Judges 21 (Jabesh-gilead and the daughters of Shiloh): general ones only.
FAMILY = {"Judg": {19: 0, 21: 3}, "2Sam": {11: 3, 12: 8, 13: 5}}
# the Latter Prophets: at least 1 question in every chapter, and 3 a chapter on average in the book (more in the chapters
# with a story and on the well-known verses, one in a chapter of a prophecy on a foreign nation)
LATER = {"Isa"}
PER_LATER, AVG_LATER = 1, 3

V = load()
ORDER = list(V)  # verses in order
errors, warns = [], []

# ---- the parashot: their boundaries (from Sefaria, checked against Hebcal), and the parasha of every verse.
# After them, the units of the Prophets: every chapter is one (index 54 on).
PAR = json.loads((Path(__file__).parent / "parashot.json").read_text(encoding="utf-8"))["parashot"]
PAR_OF = {}  # (book, chapter, verse) → index in PAR
TORDER_V = [k for k in ORDER if k[0] in TORAH]  # the verses of the Torah, in order
# ---- the numbering of the verses. The questions (r, and so the id) use the codex's numbering (OSHB), but everything
# shown (rh, the verses' labels) and the links to Sefaria use Sefaria's, which is the numbering of the printed Chumashim.
# Where they differ:
# - "לא תרצח, לא תנאף, לא תגנב, לא תענה" are 4 verses in the codex and one in Sefaria: Exodus 20:13-16 and Deuteronomy
#   5:17-20. Every verse after them in the chapter is 3 lower in Sefaria (Exod 20:26 → 20:23, Deut 5:28 → 5:25).
# - Numbers 25:19 ("ויהי אחרי המגפה") is the start of 26:1 in Sefaria.
# - Joshua 21:36-37 (the cities of Reuben) are in the codex, and empty in Sefaria.
# build.py checks this against tools/source/sefaria.json (made by tools/sefaria.py) every time: the same verses in every
# chapter, and every verse starts and ends with the same word. A book without it there is an error.
MERGED = {("Exod", 20): (13, 16), ("Deut", 5): (17, 20)}
MOVED = {("Num", 25, 19): (26, 1)}
EMPTY = {("Josh", 21, 36), ("Josh", 21, 37)}
# a word that is written differently in the two texts (not a difference of numbering): (codex, Sefaria)
# - 2 Kings 12:22: the name of the first killer of Joash, יוזבד in the codex and יוזכר in Sefaria (Aleppo Codex).
# - Isaiah 44:25: the last word, ישכל (the qere) in the codex and יסכל (the ketiv) in Sefaria.
VARIANT = {("2Kgs", 12, 22): ("ויוזבד", "ויוזכר"), ("Isa", 44, 25): ("ישכל", "יסכל")}
SEF = json.loads((Path(__file__).parent / "source" / "sefaria.json").read_text(encoding="utf-8"))


def sef(k):
    """A verse of the codex (book, chapter, verse) → its (chapter, verse) in Sefaria."""
    if k in MOVED:
        return MOVED[k]
    b, c, v = k
    if (b, c) in MERGED:
        a, z = MERGED[(b, c)]
        if a <= v <= z:
            return c, a
        if v > z:
            return c, v - (z - a)
    return c, v


def codex(book, cv):
    """"20:23" in Sefaria's numbering → the last verse of the codex that is part of it, as "20:26"."""
    want = tuple(map(int, cv.split(":")))
    ks = [k for k in ORDER if k[0] == book and sef(k) == want]
    return f"{ks[-1][1]}:{ks[-1][2]}" if ks else cv


def check_numbering():
    """Every chapter of every book has the same verses as in Sefaria, and every verse starts and ends with the same
    word (up to the spelling: ו, י, א and ה are left out, and a word joined to the next one in one text may be two)."""
    norm = lambda w: re.sub("[ויאה]", "", w)  # the matres lectionis, and a trivial qere (סותו / סותה)
    same = lambda x, y, f: norm(x) == norm(y) or f(norm(x), norm(y)) or f(norm(y), norm(x))
    groups = defaultdict(list)  # (book, chapter, verse) in Sefaria → the codex's verses
    for k in ORDER:
        groups[(k[0], *sef(k))].append(k)
    for code, _, bhe in BOOKS:
        if code not in SEF:
            errors.append(f"{bhe}: no numbering from Sefaria: run python tools/sefaria.py {code}")
            continue
        ours = {k for k in groups if k[0] == code}
        theirs = {(code, int(c), i) for c, vs in SEF[code].items() for i in range(1, len(vs) + 1)}
        for k in sorted(ours ^ theirs):
            errors.append(f"numbering: {bhe} {k[1]}:{k[2]} is " + ("only in the codex" if k in ours else "only in Sefaria"))
        for k in sorted(ours & theirs):
            first, last = SEF[code][str(k[1])][k[2] - 1]
            ks = groups[k]
            if all(x in EMPTY for x in ks):
                if first or last:
                    errors.append(f"numbering: {bhe} {k[1]}:{k[2]} is not empty in Sefaria any more")
                continue
            a, z = cons(V[ks[0]][0][0]).split()[0], cons(V[ks[-1]][-1][0]).split()[-1]
            if k in VARIANT and VARIANT[k] in ((a, first), (z, last)):
                first, last = (a, last) if VARIANT[k] == (a, first) else (first, z)
            if not (same(a, first, str.startswith) and same(z, last, str.endswith)):
                errors.append(f"numbering: {bhe} {k[1]}:{k[2]} is {a}…{z} in the codex, {first}…{last} in Sefaria")


def check_parashot():
    """Every parasha starts where the one before it ended, and ends right before the next one (or at the end of its
    book); its "to" (in Sefaria's numbering) must say so. Sets PAR_OF, and "to" in the codex numbering."""
    if len(PAR) != 54:
        errors.append(f"parashot.json: {len(PAR)} parashot, 54 expected")
    starts = []
    for p in PAR:
        a = (p["b"], *map(int, p["from"].split(":")))
        if a not in V:
            errors.append(f"parasha {p['he']}: its first verse {p['from']} is not in the text")
            return
        starts.append(TORDER_V.index(a))
    if starts[0] != 0 or starts != sorted(starts):
        errors.append("the parashot are not in order, from Genesis 1:1")
        return
    for i, p in enumerate(PAR):
        last = (starts[i + 1] if i + 1 < len(PAR) else len(TORDER_V)) - 1
        z = TORDER_V[last]
        to = codex(p["b"], p["to"])
        if z[0] != p["b"] or f"{z[1]}:{z[2]}" != to:
            errors.append(f"parasha {p['he']} should end at {p['to']}, but the next one starts after {z[0]} {z[1]}:{z[2]}")
        p["to"] = to
        for k in TORDER_V[starts[i]:last + 1]:
            PAR_OF[k] = i


def add_chapters():
    """The Prophets: a unit for every chapter, after the parashot, with c (its chapter)."""
    for code, _, _ in BOOKS:
        if code in TORAH:
            continue
        chs = sorted({k[1] for k in ORDER if k[0] == code})
        for c in chs:
            last = max(k[2] for k in ORDER if k[0] == code and k[1] == c)
            PAR.append({"id": f"{code}.{c}", "he": f"פרק {heb(c)}", "b": code, "from": f"{c}:1", "to": f"{c}:{last}", "c": c})
            for n in range(1, last + 1):
                PAR_OF[(code, c, n)] = len(PAR) - 1


def err(q, msg):
    errors.append(f"[{q.get('r')}] {q.get('q')}: {msg}")


def heb(n):
    """1 → א, 15 → טו, 16 → טז, 21 → כא (no geresh, as in "בראשית כא, ג")."""
    ones, tens, hund = "אבגדהוזחט", "יכלמנסעפצ", "קרשת"
    out = ""
    while n >= 400:
        out += "ת"; n -= 400
    if n >= 100:
        out += hund[n // 100 - 1]; n %= 100
    if n in (15, 16):
        return out + ("טו" if n == 15 else "טז")
    if n >= 10:
        out += tens[n // 10 - 1]; n %= 10
    if n:
        out += ones[n - 1]
    return out


check_numbering()
check_parashot()
NPAR = len(PAR)  # 54: the units after them are chapters of the Prophets
add_chapters()


def parse_refs(book, r):
    """"1:3-5,1:31" → [(book,1,3),(book,1,4),(book,1,5),(book,1,31)], and the parts for display."""
    out, parts = [], []
    for part in r.split(","):
        c, vv = part.strip().split(":")
        a, _, b = vv.partition("-")
        a, b = int(a), int(b or a)
        parts.append((int(c), a, b))
        for k in range(a, b + 1):
            out.append((book, int(c), k))
    return out, parts


def sef_parts(book, parts):
    """The parts of a reference, in Sefaria's numbering: (chapter, verse, chapter, verse) each."""
    out = []
    for c, a, b in parts:
        x, y = sef((book, c, a)), sef((book, c, b))
        if out and (out[-1][2:] == x or (out[-1][2] == x[0] and out[-1][3] + 1 == x[1])):
            out[-1] = (*out[-1][:2], *y)  # Sefaria joins the verses, or the parts are next to each other: one range
        else:
            out.append((*x, *y))
    return out


def ref_he(bname, sparts):
    s = []
    for c, a, c2, b in sparts:
        if c2 != c:
            s.append(f"{heb(c)}, {heb(a)}-{heb(c2)}, {heb(b)}")
        else:
            s.append(f"{heb(c)}, {heb(a)}" + (f"-{heb(b)}" if b != a else ""))
    return bname + " " + "; ".join(s)


def sefaria(ben, sparts):
    c, a = sparts[0][:2]
    c2, b = sparts[-1][2:]
    if c2 == c:
        rng = f"{c}.{a}" + (f"-{b}" if b != a else "")
    else:
        rng = f"{c}.{a}-{c2}.{b}"
    return f"https://www.sefaria.org/{ben}.{rng}?lang=he"


# ---- the text as consonants, for searching
CV = {k: [cons(w) for w, _ in ws] for k, ws in V.items()}
CVS = {k: " ".join(ws) for k, ws in CV.items()}
ALL = "\n".join(CVS.values())
FORMS = defaultdict(Counter)  # consonants → Counter((form, maqaf))
FORM_SET = {}  # a form typed with niqqud (in any order of the marks) → the form as the source writes it
for ws in V.values():
    for w, m in ws:
        FORMS[cons(w)][(w, m)] += 1
        FORM_SET[unicodedata.normalize("NFC", w)] = w
NIQ = re.compile("[ְ-ׇ]")


def occurrences(seq):
    """Every (verse, start index) where the word sequence seq (consonants) appears."""
    n, out = len(seq), []
    for k, ws in CV.items():
        for i in range(len(ws) - n + 1):
            if ws[i:i + n] == seq:
                out.append((k, i))
    return out


def vocalize(q, phrase):
    """A wrong answer written without niqqud: every word gets its most common form in the text.
    A word written with niqqud is used as is, and must exist in the text in that form."""
    words, picks = phrase.split(), []
    for j, w in enumerate(words):
        last = j == len(words) - 1
        if NIQ.search(w):
            parts = w.split("־")
            for k, part in enumerate(parts):
                src = FORM_SET.get(unicodedata.normalize("NFC", part))
                if not src:
                    err(q, f"the form {part} is not in the text")
                picks.append((src or part, k < len(parts) - 1))
            continue
        c = cons(w)
        if c not in FORMS:
            err(q, f"the word {w} is not in the text")
            picks.append((w, False))
            continue
        cands = FORMS[c].most_common()
        if last:  # the last word never ends with a maqaf
            cands = [x for x in cands if not x[0][1]] or [((cands[0][0][0], False), 0)]
        picks.append(cands[0][0])
    return text(picks)


def build():
    out = []
    books = {code: (ben, bhe) for code, ben, bhe in BOOKS}
    for code, fname in FILES.items():
        ben, bhe = books[code]
        src = json.loads((QDIR / fname).read_text(encoding="utf-8"))
        for q in [x for x in src if "t" in x]:
            refs, parts = parse_refs(code, q["r"])
            missing = [k for k in refs if k not in V]
            if missing:
                err(q, f"no such verse: {missing}")
                continue
            vt = [("{}, {}".format(*map(heb, sef(k))), text(V[k])) for k in refs]
            pars = {PAR_OF.get(k) for k in refs}
            if len(pars) != 1:
                err(q, "its verses are in more than one parasha or chapter: " + ", ".join(PAR[i]["he"] for i in pars if i is not None))
            item = {"b": code, "t": q["t"], "l": q["l"], "r": q["r"], "c": parts[0][0], "p": PAR_OF.get(refs[0]),
                    "rh": ref_he(bhe, sef_parts(code, parts)), "u": sefaria(ben, sef_parts(code, parts)), "v": vt}
            vtext = " ".join(CVS[k] for k in refs)

            if q["t"] == "v":
                k = refs[0]
                stem, n = cons(q["q"]).split(), q["n"]
                hits = [i for kk, i in occurrences(stem) if kk == k]
                if not hits:
                    err(q, "the opening is not in the verse")
                    continue
                i = hits[0]
                if i + len(stem) + n > len(V[k]):
                    err(q, "the answer runs past the end of the verse")
                    continue
                words = V[k]
                item["q"] = ("…" if i else "") + text(words[i:i + len(stem)]) + " …"
                ans_words = words[i + len(stem):i + len(stem) + n]
                item["a"] = text(ans_words)
                a_cons = " ".join(CV[k][i + len(stem):i + len(stem) + n])
                rest = " ".join(CV[k][i + len(stem):])
                # wherever the opening appears, it must go on with the same words
                for kk, j in occurrences(stem):
                    nxt = " ".join(CV[kk][j + len(stem):j + len(stem) + n])
                    if nxt != a_cons:
                        err(q, f"the opening also appears in {kk[1]}:{kk[2]}, going on with: {nxt}")
                wrong = []
                for w in q["w"]:
                    wc = cons(w)
                    if wc == a_cons or a_cons.startswith(wc) or rest.startswith(wc):
                        err(q, f"the wrong answer {w} is right (it is what the verse says)")
                    if (" ".join(stem) + " " + wc) in ALL:
                        err(q, f"the opening goes on with {w} somewhere in the text")
                    wrong.append(vocalize(q, w))
                item["w"] = wrong
                item["ac"], item["wc"] = a_cons, [cons(w) for w in q["w"]]

            elif q["t"] == "s":
                qc = cons(q["q"])
                if f" {qc} " not in f" {vtext} ":
                    err(q, "the quote is not in the verses")
                    continue
                elsewhere = [f"{k[1]}:{k[2]}" for k in ORDER if k not in refs and f" {qc} " in f" {CVS[k]} "]
                if elsewhere:
                    err(q, f"the quote also appears in {elsewhere}")
                # the quote with its niqqud, from the source
                for k in refs:
                    ws = CV[k]
                    seq = qc.split()
                    hit = [i for i in range(len(ws) - len(seq) + 1) if ws[i:i + len(seq)] == seq]
                    if hit:
                        item["q"] = text(V[k][hit[0]:hit[0] + len(seq)])
                        break
                else:
                    err(q, "the quote crosses a verse boundary")
                    continue
                for e in q.get("ev", []):
                    if cons(e) not in vtext:
                        err(q, f"the evidence {e} is not in the verses")
                if not q.get("ev"):
                    err(q, "no evidence for the speaker")
                item["a"], item["w"] = q["a"], q["w"]

            elif q["t"] == "f":
                for e in q.get("ev", []):
                    if cons(e) not in vtext:
                        err(q, f"the evidence {e} is not in the verses")
                if not q.get("ev"):
                    err(q, "no evidence")
                for w in q["w"]:
                    wc = cons(w)
                    if len(wc) > 2 and re.search(r"(^| )[והבלמכש]?" + re.escape(wc) + r"( |$)", vtext):
                        warns.append(f"[{q['r']}] {q['q']}: the wrong answer '{w}' is in the verse — check by eye")
                item["q"], item["a"], item["w"] = q["q"], q["a"], q["w"]
            else:
                err(q, "unknown type")
                continue

            if len(item["w"]) != 3:
                err(q, "needs exactly 3 wrong answers")
            opts = [item["a"]] + item["w"]
            if len({" ".join(NIQ.sub("", x).split()) for x in opts}) != 4:
                err(q, f"the answers are not all different: {opts}")
            if q["l"] not in LEVELS:
                err(q, "bad level")
            out.append(item)

    # duplicates: the same question twice, or two questions on the same verse and type
    seen = {}
    for it in out:
        for key in [("q", it["t"], cons(it["q"]) or it["q"]), ("r", it["b"], it["r"], it["t"])]:
            if key in seen:
                errors.append(f"duplicate: [{it['r']}] {it['q']} — and [{seen[key]['r']}] {seen[key]['q']}")
            seen[key] = it
    # ids: book.chapter.verse.type, stable when questions are added or moved
    ids = Counter()
    for it in out:
        base = f"{it['b']}.{it['r'].split(',')[0].replace(':', '.')}.{it['t']}"
        ids[base] += 1
        it["id"] = base if ids[base] == 1 else f"{base}{ids[base]}"
    return out


def write(out):
    pub = [{k: it[k] for k in ("id", "b", "t", "l", "c", "p", "r", "rh", "u", "q", "a", "w", "v")} for it in out]
    # g: the part of the Tanakh (t the Torah, n the Prophets)
    books = [{"id": c, "en": e, "he": h, "g": "t" if c in TORAH else "n"} for c, e, h in BOOKS]
    # the parashot, in order (a question's p is an index here): name, book, first and last verse; then the chapters of
    # the Prophets, as units of their own (with c, the chapter)
    pars = [{k: p[k] for k in ("id", "he", "b", "from", "to", "c") if k in p} for p in PAR]
    js = ("// Generated by tools/build.py from tools/questions/*.json, tools/parashot.json and the Westminster Leningrad Codex (OSHB). Do not edit.\n"
          "const QB=" + json.dumps({"books": books, "parashot": pars, "qs": pub}, ensure_ascii=False, separators=(",", ":")) + ";\n")
    (ROOT / "questions.js").write_text(js, encoding="utf-8")
    # review sample: 10 random questions from every book (all of them if fewer), with the source and the right answer
    rnd = random.Random(2026)
    rows = []
    for c, _, h in BOOKS:
        qs = [x for x in out if x["b"] == c]
        for it in sorted(rnd.sample(qs, min(10, len(qs))), key=lambda x: ORDER.index((c, x["c"], int(x["r"].split(",")[0].split(":")[1].split("-")[0])))):
            rows.append([h, TYPES[it["t"]], LEVELS[it["l"]], it["q"], it["a"], " | ".join(it["w"]), it["rh"],
                         " ".join(t for _, t in it["v"]), it["u"]])
    with open(ROOT / "review-sample.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["חומש", "סוג", "רמה", "השאלה", "התשובה הנכונה", "התשובות השגויות", "המקור", "הפסוק", "קישור"])
        w.writerows(rows)
    report(out)


def target(i):
    """The least number of questions a chapter of the Prophets needs (None for a parasha)."""
    p = PAR[i]
    if "c" not in p:
        return None
    if p["c"] in FAMILY.get(p["b"], {}):
        return FAMILY[p["b"]][p["c"]]
    if p["b"] in LATER:
        return PER_LATER
    return PER_LIST if p["c"] in LISTS.get(p["b"], ()) else PER_CHAPTER


def report(out, show=False):
    """parashot-report.csv: how many questions every parasha (and every chapter of the Prophets) has, of every type and
    level. In the Prophets, the target column is the least number a chapter needs: 8 with a story, 3 of lists, and
    FAMILY's number in a chapter not for a family game."""
    cnt = Counter((it["p"], it["l"], it["t"]) for it in out)
    books = {c: h for c, _, h in BOOKS}
    head = ["ספר", "פרשה או פרק", "פסוקים", "יעד", "סה״כ"] + [LEVELS[l] for l in LEVELS] + [TYPES[t] for t in TYPES] + \
           [f"{LEVELS[l]}: {TYPES[t]}" for l in LEVELS for t in TYPES]

    def row(book, name, verses, keys, goal=""):
        c = lambda f: sum(v for k, v in cnt.items() if k[0] in keys and f(k))
        return [book, name, verses, goal, c(lambda k: True)] + [c(lambda k, l=l: k[1] == l) for l in LEVELS] + \
               [c(lambda k, t=t: k[2] == t) for t in TYPES] + [cnt_of(keys, l, t) for l in LEVELS for t in TYPES]

    def cnt_of(keys, l, t):
        return sum(cnt[(i, l, t)] for i in keys)

    rows = []
    for code, bhe in books.items():
        idx = [i for i, p in enumerate(PAR) if p["b"] == code]
        for i in idx:
            p = PAR[i]
            g = target(i)
            note = " (משפחתי)" if p.get("c") in FAMILY.get(code, {}) else " (רשימות)" if g == PER_LIST and code not in LATER else ""
            rows.append(row(bhe, p["he"], f"{p['from']}-{p['to']}", [i], "" if g is None else f"{g}{note}"))
        rows.append(row(bhe, "כל החומש" if code in TORAH else "כל הספר", "", idx,
                        f"{AVG_LATER * len(idx)} (ממוצע {AVG_LATER})" if code in LATER else ""))
    rows.append(row("התורה", "כל הפרשות", "", list(range(NPAR))))
    rows.append(row("הנביאים", "כל הפרקים", "", list(range(NPAR, len(PAR)))))
    with open(ROOT / "parashot-report.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(rows)
    if show:
        print(f"\n{'פרשה או פרק':<12}{'יעד':>4}{'סה״כ':>5} | קל בינ קשה | השל מי עוב")
        for r in rows:
            print(f"{r[1]:<12}{str(r[3]).split()[0] if r[3] else '':>4}{r[4]:>5} | {r[5]:>2} {r[6]:>3} {r[7]:>3} | {r[8]:>3} {r[9]:>2} {r[10]:>3}")
    empty = [PAR[i]["he"] for i in range(NPAR) if not any(it["p"] == i for it in out)]
    print(f"parashot: {NPAR}; without questions: {len(empty)}" + (f" ({', '.join(empty)})" if empty else ""))


if __name__ == "__main__":
    out = build()
    books_he = {c: h for c, _, h in BOOKS}
    cnt = Counter((it["b"], it["l"], it["t"]) for it in out)
    for c, _, h in BOOKS:
        total = sum(v for k, v in cnt.items() if k[0] == c)
        print(f"{h}: {total} questions")
        for l in LEVELS:
            print("  ", LEVELS[l], {TYPES[t]: cnt[(c, l, t)] for t in TYPES})
        if total < MIN_PER_BOOK:
            errors.append(f"{h}: only {total} questions, at least {MIN_PER_BOOK} needed")
        for l in LEVELS:
            n = sum(cnt[(c, l, t)] for t in TYPES)
            if n < PER_LEVEL:
                warns.append(f"{h}: {LEVELS[l]} has {n} questions, the target is {PER_LEVEL}")
    # the Prophets: every chapter has its least number of questions (8 with a story, 3 of lists)
    per = Counter(it["p"] for it in out)
    for i in range(NPAR, len(PAR)):
        if per[i] < target(i):
            p = PAR[i]
            errors.append(f"{books_he[p['b']]} {p['he']}: {per[i]} questions, at least {target(i)} needed")
    # the Latter Prophets: 3 a chapter on average
    for code in LATER:
        n = sum(1 for p in PAR if p["b"] == code)
        total = sum(1 for it in out if it["b"] == code)
        if total < AVG_LATER * n:
            errors.append(f"{books_he[code]}: {total} questions in {n} chapters, at least {AVG_LATER * n} needed (an average of {AVG_LATER})")
    if "-v" in sys.argv:
        for it in out:
            print(f"\n{it['id']} [{LEVELS[it['l']]}] {it['q']}\n   ✓ {it['a']}\n   ✗ " + "\n   ✗ ".join(it["w"]))
    for w in warns:
        print("WARN", w)
    for e in errors:
        print("ERROR", e)
    if errors:
        sys.exit(f"{len(errors)} errors: nothing written")
    write(out)
    if "-p" in sys.argv:
        report(out, True)
    print("OK: questions.js, review-sample.csv and parashot-report.csv written")
