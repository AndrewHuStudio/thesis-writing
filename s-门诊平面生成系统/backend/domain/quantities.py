"""Normalize architectural dimensions and hospital service scale."""

import re
import unicodedata

NUM = r"\d+(?:\.\d+)?[万千]?|[零〇一二两三四五六七八九十百千万]+"
CAPACITY = re.compile(rf"({NUM})\s*(张床位|张床|床位|床|人次(?:/日|/天)?|平方米|㎡)")


def number(text):
    digits = dict(zip("零一二三四五六七八九", range(10))) | {"两": 2, "〇": 0}
    units = {"十": 10, "百": 100, "千": 1000, "万": 10000}
    if text[0].isascii():
        return float(text.rstrip("万千")) * units.get(text[-1], 1)
    if all(c in digits for c in text):
        return int("".join(str(digits[c]) for c in text))
    total = group = digit = 0
    for char in text:
        if char in digits:
            digit = digits[char]
        elif char == "万":
            total += (group + digit or 1) * units[char]
            group = digit = 0
        else:
            group += (digit or 1) * units[char]
            digit = 0
    return total + group + digit


def capacity(text):
    match = CAPACITY.search(unicodedata.normalize("NFKC", text or "").replace("m2", "平方米"))
    if match:
        unit = match[2]
        return number(match[1]), ("床" if "床" in unit else "人次/日" if "人次" in unit else "平方米")
