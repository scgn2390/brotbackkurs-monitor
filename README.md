# Triviar Brotbackkurs-Monitor

Prüft alle 30 Minuten per GitHub Actions, welche **Brotbackkurse** es auf
[triviar.de](https://triviar.de/c/backkurse/kurse) gibt und welche kommenden
Termine sie haben. Bei **neuen Kursen** oder **neuen Terminen** kommt eine
Push-Nachricht über [ntfy](https://ntfy.sh).

## Wie es funktioniert

- `monitor.py` holt die Brotbackkurs-Liste und jede Kursseite, liest die
  kommenden (nicht stornierten) Termine aus und speichert den Zustand in
  `state.json`.
- Bei jedem Lauf wird mit dem letzten `state.json` verglichen. Unterschiede
  (neuer Kurs / neuer Termin) lösen eine ntfy-Nachricht aus.
- Der neue Zustand wird zurück ins Repo committet, damit der nächste Lauf
  vergleichen kann.
- Nur Python-Standardbibliothek, keine Abhängigkeiten.

## Einrichtung

1. Repo zu GitHub pushen.
2. Unter **Settings → Secrets and variables → Actions → New repository secret**
   anlegen:
   - `NTFY_URL` = volle Topic-URL, z. B. `https://ntfy.sh/mein-geheimes-topic`
   - `NTFY_TOKEN` *(optional)* = Bearer-Token für geschützte Topics
3. Unter **Actions** den Workflow einmal manuell starten
   (*Brotbackkurs-Monitor → Run workflow*). Der erste Lauf legt `state.json` an
   und schickt eine kurze Bestätigung.

## Lokal testen

```bash
NTFY_URL=https://ntfy.sh/mein-topic python3 monitor.py
```

Ohne `NTFY_URL` werden die Nachrichten nur in der Konsole ausgegeben.

## Grenzen

Ob in einem einzelnen, ausgebuchten Termin wieder ein Platz frei wird, lässt
sich über die öffentlichen Seitendaten **nicht zuverlässig** erkennen
(die Platzzahlen der Seite sind dafür nicht eindeutig). Erkannt werden daher
**neue Kurse** und **neue/zusätzliche Termine**.
