"""The text of the Torah and the Prophets, read from the OSHB files (Westminster Leningrad Codex) in tools/source.

Every verse is kept as a list of words, each with its niqqud and without cantillation marks (te'amim).
A word joined to the next one by a maqaf carries the flag maqaf=True.
Ketiv / qere: the reading (qere) is used, since the written form (ketiv) has no vowels in the source.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

SRC = Path(__file__).parent / "source"
NS = "{http://www.bibletechnologies.net/2003/OSIS/namespace}"
BOOKS = [("Gen", "Genesis", "בראשית"), ("Exod", "Exodus", "שמות"), ("Lev", "Leviticus", "ויקרא"), ("Num", "Numbers", "במדבר"), ("Deut", "Deuteronomy", "דברים"),
         ("Josh", "Joshua", "יהושע"), ("Judg", "Judges", "שופטים"), ("1Sam", "I_Samuel", "שמואל א"), ("2Sam", "II_Samuel", "שמואל ב"),
         ("1Kgs", "I_Kings", "מלכים א"), ("2Kgs", "II_Kings", "מלכים ב"),
         ("Isa", "Isaiah", "ישעיהו")]
TORAH = {"Gen", "Exod", "Lev", "Num", "Deut"}  # the other books are Prophets: filtered by chapters, not parashot

# cantillation U+0591-U+05AF, meteg U+05BD, rafe U+05BF, upper/lower dots U+05C4/5, the morpheme slash, joiners
DROP = re.compile("[֑-ֽֿׅ֯ׄ/͏‌‍]")
POINTS = re.compile("[֑-ׇ]")
FINALS = str.maketrans("ךםןףץ", "כמנפצ")


def clean(word):
    return DROP.sub("", word)


def cons(text):
    """Consonants only (no niqqud, no maqaf, final letters as regular ones), for matching."""
    t = POINTS.sub("", text.replace("־", " "))
    t = re.sub("[^א-ת ]", "", t).translate(FINALS)
    return " ".join(t.split())


def load():
    """{(book, chapter, verse): [(word, maqaf), ...]}"""
    verses = {}
    for code, _, _ in BOOKS:
        root = ET.parse(SRC / f"{code}.xml").getroot()
        for v in root.iter(NS + "verse"):
            _, c, n = v.get("osisID").split(".")
            words = []
            for el in v:
                tag = el.tag.replace(NS, "")
                if tag == "w":
                    if el.get("type") == "x-ketiv":
                        continue  # its qere follows in a note
                    words.append([clean("".join(el.itertext())), False])
                elif tag == "note" and el.get("type") == "variant":
                    for r in el.iter(NS + "rdg"):
                        if r.get("type") == "x-qere":
                            for w in r.iter(NS + "w"):
                                words.append([clean("".join(w.itertext())), False])
                elif tag == "seg" and el.get("type") == "x-maqqef" and words:
                    words[-1][1] = True
            verses[(code, int(c), int(n))] = [tuple(w) for w in words]
    return verses


def text(words):
    return "".join(w + ("־" if m else " ") for w, m in words).strip()


if __name__ == "__main__":
    import sys
    V = load()
    print(len(V), "verses")
    book = "Gen"
    for ref in sys.argv[1:]:
        if ":" not in ref:  # a book code: Gen, Exod, ...
            book = ref
            continue
        c, n = ref.split(":")
        a, _, b = n.partition("-")
        for k in range(int(a), int(b or a) + 1):
            print(f"{c}:{k}", text(V[(book, int(c), k)]))
