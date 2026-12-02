#!/usr/bin/env python3
"""Reads the public contribution calendar and saves it to scripts/contrib.json.

    python scripts/fetch.py

This is the only script that touches the network (one public GitHub page, no token). build.py then
draws the contribution graphs from the saved file, so a build never needs the network.
"""
import json, os, re, sys, urllib.request
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cells, self.tips = [], {}
        self._tip_for, self._tip = None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "td" and a.get("data-date"):
            self.cells.append((a["data-date"], a.get("id")))
        elif tag == "tool-tip" and a.get("for"):
            self._tip_for, self._tip = a["for"], []

    def handle_data(self, data):
        if self._tip_for is not None:
            self._tip.append(data)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self._tip_for is not None:
            self.tips[self._tip_for] = " ".join("".join(self._tip).split())
            self._tip_for = None


def parse(html):
    """The contributions page -> {iso date: count}, read from each cell's tooltip."""
    p = Calendar()
    p.feed(html)
    if not p.cells:
        sys.exit("no calendar cells found: the page markup may have changed")
    days = {}
    for d, cid in p.cells:
        m = re.match(r"(No|[\d,]+) contributions? on", p.tips.get(cid, ""))
        if not m:
            sys.exit(f"unreadable tooltip for {d}: {p.tips.get(cid)!r}")
        days[d] = 0 if m.group(1) == "No" else int(m.group(1).replace(",", ""))
    return dict(sorted(days.items()))


def main():
    user = json.load(open(os.path.join(ROOT, "profile.json"), encoding="utf8"))["user"]
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions", headers={"User-Agent": "profile-build"})
    with urllib.request.urlopen(req, timeout=30) as r:
        days = parse(r.read().decode("utf8"))
    with open(os.path.join(HERE, "contrib.json"), "w", encoding="utf8") as f:
        json.dump({"days": days}, f, indent=0)
        f.write("\n")
    print("saved", len(days), "days,", sum(days.values()), "contributions, up to", max(days))


if __name__ == "__main__":
    main()
