#!/usr/bin/env python3
"""
Triviar Brotbackkurs-Monitor.

Durchsucht triviar.de nach allen Brotbackkursen und deren kommenden Terminen.
Vergleicht mit dem zuletzt gespeicherten Zustand (state.json) und sendet bei
NEUEN Kursen oder NEUEN Terminen eine Push-Nachricht via ntfy.

Nur Python-Standardbibliothek -> laeuft ohne Abhaengigkeiten (auch in GitHub Actions).

Konfiguration ueber Umgebungsvariablen:
  NTFY_URL    Voll-URL des ntfy-Topics, z.B. https://ntfy.sh/mein-geheimes-topic
              (Pflicht, sonst wird nur geloggt und nicht gepusht)
  NTFY_TOKEN  Optional: Bearer-Token fuer geschuetzte ntfy-Topics
  STATE_FILE  Pfad zur State-Datei (Default: state.json neben diesem Skript)
"""

import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone

LISTING_URL = "https://triviar.de/c/backkurse/kurse"
COURSE_URL = "https://triviar.de/course/{id}"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) brotbackkurs-monitor/1.0"
MAX_PAGES = 20
NAME_FILTER = "brotback"  # case-insensitive substring des Kurstitels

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


def discover_courses():
    """Alle Brotbackkurse (id -> name) aus dem Backkurse-Listing holen."""
    found = {}
    for page in range(1, MAX_PAGES + 1):
        url = LISTING_URL if page == 1 else f"{LISTING_URL}?page={page}"
        html = http_get(url)
        pairs = re.findall(
            r'"url":"https://triviar\.de/course/(\d+)","name":"([^"]*)"', html
        )
        if not pairs:
            break
        for cid, name in pairs:
            name = name.encode().decode("unicode_escape")
            if NAME_FILTER in name.lower():
                found[cid] = name
    return found


def parse_future_dates(html, cid, now_utc):
    """Kommende, nicht stornierte Termine eines Kurses als sortierte Liste."""
    dates = set()
    for obj in re.findall(r'\{[^{}]*?"course_id":%s[^{}]*?\}' % re.escape(cid), html):
        m = re.search(r'"date":"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8})"', obj)
        if not m:
            continue
        if '"cancelled_at":null' not in obj:
            continue
        if '"deleted_at":null' not in obj:
            continue
        try:
            dt = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        # naive lokale Zeit -> grob gegen "jetzt" vergleichen (Tagesgenauigkeit reicht)
        if dt.replace(tzinfo=timezone.utc) > now_utc:
            dates.add(m.group(1))
    return sorted(dates)


def course_title(html, cid):
    m = re.search(r'"id":%s,.*?"title":"([^"]*)"' % re.escape(cid), html)
    if m:
        try:
            return m.group(1).encode().decode("unicode_escape")
        except Exception:  # noqa: BLE001
            return m.group(1)
    return None


def build_state():
    now_utc = datetime.now(timezone.utc)
    courses = discover_courses()
    state = {"generated_at": now_utc.isoformat(), "courses": {}}
    for cid, name in sorted(courses.items()):
        html = http_get(COURSE_URL.format(id=cid))
        title = course_title(html, cid) or name
        dates = parse_future_dates(html, cid, now_utc)
        state["courses"][cid] = {
            "name": title,
            "url": COURSE_URL.format(id=cid),
            "dates": dates,
        }
    return state


def load_state():
    if not os.path.exists(STATE_FILE):
        return None
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def fmt_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return s


def diff_states(old, new):
    """Liste von (titel, text, url)-Events fuer neue Kurse / neue Termine."""
    events = []
    old_courses = (old or {}).get("courses", {})
    for cid, cur in new["courses"].items():
        prev = old_courses.get(cid)
        if prev is None:
            when = ", ".join(fmt_date(d) for d in cur["dates"][:3]) or "noch keine Termine"
            events.append((
                f"Neuer Brotbackkurs: {cur['name']}",
                f"{len(cur['dates'])} kommende Termine. Naechste: {when}",
                cur["url"],
            ))
            continue
        new_dates = [d for d in cur["dates"] if d not in set(prev.get("dates", []))]
        if new_dates:
            shown = ", ".join(fmt_date(d) for d in new_dates[:4])
            more = "" if len(new_dates) <= 4 else f" (+{len(new_dates) - 4} weitere)"
            events.append((
                f"Neuer Termin: {cur['name']}",
                f"{len(new_dates)} neue(r) Termin(e): {shown}{more}",
                cur["url"],
            ))
    return events


def ntfy_send(title, message, url, click=None, tags="bread"):
    ntfy_url = os.environ.get("NTFY_URL", "").strip()
    if not ntfy_url:
        print(f"[kein NTFY_URL] {title} | {message} | {click}")
        return
    headers = {
        "User-Agent": UA,
        "Title": title.encode("utf-8"),
        "Tags": tags,
        "Priority": "default",
    }
    if click:
        headers["Click"] = click
    token = os.environ.get("NTFY_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(ntfy_url, data=message.encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        print(f"[gepusht] {title}")
    except urllib.error.HTTPError as e:
        print(f"[ntfy-Fehler {e.code}] {title}: {e.read().decode('utf-8','replace')}")
    except Exception as e:  # noqa: BLE001
        print(f"[ntfy-Fehler] {title}: {e}")


def main():
    old = load_state()
    new = build_state()

    n_courses = len(new["courses"])
    n_dates = sum(len(c["dates"]) for c in new["courses"].values())

    if old is None:
        # Erstlauf: Basis speichern, kurze Bestaetigung senden, keine Einzel-Events.
        save_state(new)
        ntfy_send(
            "Brotbackkurs-Monitor aktiv",
            f"Beobachte {n_courses} Brotbackkurse mit {n_dates} kommenden Terminen. "
            f"Melde mich bei neuen Kursen oder Terminen.",
            None,
            tags="bread,white_check_mark",
        )
        print(f"Erstlauf: {n_courses} Kurse, {n_dates} Termine gespeichert.")
        return 0

    events = diff_states(old, new)
    for title, message, url in events:
        ntfy_send(title, message, url, click=url)

    save_state(new)
    print(f"Lauf ok: {n_courses} Kurse, {n_dates} Termine, {len(events)} Push(es).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
