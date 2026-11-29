#!/usr/bin/env python3
"""Checks the iOS String Catalogs (stdlib only).

  * every key of Localizable.xcstrings and InfoPlist.xcstrings has a non-empty "en" and "ru" value;
  * en and ru of one key use the same format specifiers (%@, %ld, %%, ...), so String(format:) cannot crash;
  * every literal key used in the Swift sources as L("...") exists in Localizable.xcstrings.

Run:  python3 ios/tools/check_strings.py      (exit code 1 on any problem)
"""
import json
import re
import sys
from pathlib import Path

IOS = Path(__file__).resolve().parent.parent
RES = IOS / "SCSignature" / "Resources"
SOURCES = IOS / "SCSignature" / "Sources"
CATALOGS = [RES / "Localizable.xcstrings", RES / "InfoPlist.xcstrings"]
LANGS = ("en", "ru")

# L("key") and L("key", args...): the first argument when it is a plain string literal
L_CALL = re.compile(r'\bL\(\s*"((?:[^"\\\n]|\\.)*)"')
SPEC = re.compile(r"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?(?:hh|h|ll|l|q|z|t|j)?[@dDuUxXoOfeEgGcCsSpaA%]")
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", '"': '"', "'": "'", "\\": "\\"}


def swift_unescape(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == "u" and s[i + 2 : i + 3] == "{":
                end = s.index("}", i)
                out.append(chr(int(s[i + 3 : end], 16)))
                i = end + 1
                continue
            out.append(ESCAPES.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def specs(s: str) -> list:
    # positional (%1$@) and plain (%@) forms of the same argument compare equal
    return sorted(re.sub(r"\d+\$", "", m) for m in SPEC.findall(s))


def value(entry: dict, lang: str):
    unit = entry.get("localizations", {}).get(lang, {}).get("stringUnit", {})
    return unit.get("value")


def main() -> int:
    problems = []
    catalog_keys = {}
    for path in CATALOGS:
        if not path.exists():
            problems.append(f"{path.name}: file missing")
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{path.name}: not valid JSON ({e})")
            continue
        strings = data.get("strings", {})
        catalog_keys[path.name] = set(strings)
        for key, entry in strings.items():
            vals = {}
            for lang in LANGS:
                v = value(entry, lang)
                if not v:
                    problems.append(f"{path.name}: {key!r} has no {lang!r} value")
                vals[lang] = v or ""
            if vals["en"] and vals["ru"] and specs(vals["en"]) != specs(vals["ru"]):
                problems.append(f"{path.name}: {key!r} format specifiers differ: en {specs(vals['en'])} ru {specs(vals['ru'])}")
            if specs(key) and vals["en"] and specs(key) != specs(vals["en"]):
                problems.append(f"{path.name}: {key!r} key and en value use different format specifiers")
        print(f"{path.name}: {len(strings)} keys")

    known = catalog_keys.get("Localizable.xcstrings", set())
    used = {}
    for swift in sorted(SOURCES.glob("*.swift")):
        text = swift.read_text(encoding="utf-8")
        for m in L_CALL.finditer(text):
            key = swift_unescape(m.group(1))
            line = text.count("\n", 0, m.start()) + 1
            used.setdefault(key, f"{swift.name}:{line}")
    for key, where in sorted(used.items(), key=lambda kv: kv[1]):
        if key not in known:
            problems.append(f"{where}: L({key!r}) is not in Localizable.xcstrings")
    print(f"Swift sources: {len(used)} literal L() keys")

    if problems:
        print(f"\nFAILED: {len(problems)} problem(s)")
        for p in problems:
            print("  " + p)
        return 1
    print("OK: every key has en + ru, every L() key is in the catalog")
    return 0


if __name__ == "__main__":
    sys.exit(main())
