#!/usr/bin/env python3
"""
Triviar Brotbackkurs-Monitor - Digest fuer Duesseldorf, Bonn, Koeln.

Bei JEDEM Lauf wird EINE ntfy-Nachricht gesendet, die alle aktuell buchbaren
Brotbackkurs-Termine in diesen drei Staedten auflistet. Termine, die seit dem
letzten Lauf neu dazugekommen sind, werden mit "(neu)" markiert - beim naechsten
Lauf gelten sie dann nicht mehr als neu.

Der bundesweite Platzhalter-Kurs (inaktiv, nur Interessens-Anfrage, Dummy-Datum)
wird ausgefiltert. Nur Python-Standardbibliothek.

Umgebungsvariablen:
  NTFY_URL    Voll-URL des ntfy-Topics, z.B. https://ntfy.sh/mein-topic (Pflicht)
  NTFY_TOKEN  Optional: Bearer-Token fuer geschuetzte Topics
  STATE_FILE  Pfad zur State-Datei (Default: state.json neben diesem Skript)
"""

import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone

# Staedte: Slug (triviar) -> Anzeigename
CITIES = [
    ("duesseldorf", "Düsseldorf"),
    ("bonn", "Bonn"),
    ("koeln", "Köln"),
    ("linz", "Linz"),
    ("koblenz", "Koblenz"),
    ("wuppertal", "Wuppertal"),
]
CITY_NAMES = [label for _, label in CITIES]
CITY_URL = "https://triviar.de/c/backkurse/lokale-kurse/{slug}"
COURSE_URL = "https://triviar.de/course/{id}"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) brotbackkurs-monitor/2.0"
NAME_FILTER = "brotback"

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.environ.get("STATE_FILE") or os.path.join(HERE, "state.json")


def http_get(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"GET fehlgeschlagen fuer {url}: {last}")


def discover_city_courses():
    """course_id -> set von Stadt-Anzeigenamen, auf deren Seite der Kurs auftaucht."""
    found = {}
    for slug, label in CITIES:
        html = http_get(CITY_URL.format(slug=slug))
        for cid, name in re.findall(
            r'"url":"https://triviar\.de/course/(\d+)","name":"([^"]*)"', html
        ):
            try:
                name = name.encode().decode("unicode_escape")
            except Exception:  # noqa: BLE001
                pass
            if NAME_FILTER in name.lower():
                found.setdefault(cid, set()).add(label)
    return found


def course_field(html, cid, field):
    m = re.search(r'"id":%s,.*?"%s":("?[^",}\]]*"?)' % (re.escape(cid), field), html)
    return m.group(1).strip('"') if m else None


def course_title(html, cid, fallback):
    t = course_field(html, cid, "title")
    if t:
        try:
            return t.encode().decode("unicode_escape")
        except Exception:  # noqa: BLE001
            return t
    return fallback


def parse_future_dates(html, cid, now_utc):
    dates = set()
    for obj in re.findall(r'\{[^{}]*?"course_id":%s[^{}]*?\}' % re.escape(cid), html):
        m = re.search(r'"date":"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8})"', obj)
        if not m:
            continue
        if '"cancelled_at":null' not in obj or '"deleted_at":null' not in obj:
            continue
        try:
            dt = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if dt.replace(tzinfo=timezone.utc) > now_utc:
            dates.add(m.group(1))
    return sorted(dates)


def collect():
    """Liste echter, buchbarer Brotbackkurse in den Staedten mit ihren Terminen."""
    now_utc = datetime.now(timezone.utc)
    city_courses = discover_city_courses()
    out = []
    for cid, labels in sorted(city_courses.items()):
        html = http_get(COURSE_URL.format(id=cid))
        # Platzhalter/inaktive Kurse ausfiltern (z.B. bundesweiter Interessens-Kurs)
        if course_field(html, cid, "active") == "0":
            continue
        dates = parse_future_dates(html, cid, now_utc)
        if not dates:
            continue
        out.append({
            "cid": cid,
            "title": course_title(html, cid, "Brotbackkurs"),
            "url": COURSE_URL.format(id=cid),
            "cities": sorted(labels),
            "dates": dates,
        })
    return out


def load_seen():
    if not os.path.exists(STATE_FILE):
        return set()
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return set(data.get("seen", []))
    except Exception:  # noqa: BLE001
        return set()


def save_seen(pairs):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.now(timezone.utc).isoformat(),
                   "seen": sorted(pairs)}, f, ensure_ascii=False, indent=2)


def fmt(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return s


def build_message(courses, prev_seen):
    """(body, current_pairs, n_neu)."""
    pairs = set()
    n_neu = 0
    if not courses:
        return (f"Aktuell keine buchbaren Brotbackkurs-Termine in "
                f"{', '.join(CITY_NAMES)}.", pairs, 0)
    lines = []
    for c in courses:
        where = "/".join(c["cities"])
        lines.append(f"🍞 {c['title']} [{where}]")
        for d in c["dates"]:
            key = f"{c['cid']}|{d}"
            pairs.add(key)
            neu = " (neu)" if key not in prev_seen else ""
            if neu:
                n_neu += 1
            lines.append(f"   • {fmt(d)}{neu}")
        lines.append("")
    return ("\n".join(lines).strip(), pairs, n_neu)


def ntfy_send(title, message, tags="bread"):
    url = os.environ.get("NTFY_URL", "").strip()
    if not url:
        print(f"[kein NTFY_URL]\nTITEL: {title}\n{message}")
        return
    headers = {"User-Agent": UA, "Title": title.encode("utf-8"),
               "Tags": tags, "Priority": "default"}
    token = os.environ.get("NTFY_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=message.encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        print(f"[gepusht] {title}")
    except urllib.error.HTTPError as e:
        print(f"[ntfy {e.code}] {e.read().decode('utf-8','replace')}")
    except Exception as e:  # noqa: BLE001
        print(f"[ntfy-Fehler] {e}")


def main():
    prev_seen = load_seen()
    courses = collect()
    body, pairs, n_neu = build_message(courses, prev_seen)

    ndates = sum(len(c["dates"]) for c in courses)
    title = "Brotbackkurse " + "/".join(CITY_NAMES)
    if n_neu:
        title += f" – {n_neu} neu"
    tags = "bread,new" if n_neu else "bread"

    ntfy_send(title, body, tags=tags)
    save_seen(pairs)
    print(f"Lauf ok: {len(courses)} Kurse, {ndates} Termine, {n_neu} neu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
