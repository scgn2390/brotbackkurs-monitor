# Triviar Brotbackkurs-Monitor — Düsseldorf / Bonn / Köln

Prüft alle 30 Minuten per GitHub Actions, welche **Brotbackkurs-Termine** in
**Düsseldorf, Bonn und Köln** auf [triviar.de](https://triviar.de) buchbar sind,
und schickt bei **jedem Lauf** einen Überblick per [ntfy](https://ntfy.sh).
Termine, die seit dem letzten Lauf neu dazugekommen sind, bekommen ein
**„(neu)"** — beim nächsten Lauf gelten sie nicht mehr als neu.

## Wie es funktioniert

- `monitor.py` liest die Stadt-Seiten `/c/backkurse/lokale-kurse/{duesseldorf,bonn,koeln}`,
  sammelt die dort gelisteten Brotbackkurse, holt je Kursseite die kommenden
  (nicht stornierten) Termine und filtert den bundesweiten Platzhalter-Kurs
  (inaktiv, nur Interessens-Anfrage) heraus.
- Bei jedem Lauf geht **eine** ntfy-Nachricht raus (auch „keine Termine").
- Welche Termin-/Kurs-Kombinationen schon bekannt waren, steht in `state.json`
  (vom Workflow zurück committet); daraus ergibt sich die „(neu)"-Markierung.
- Nur Python-Standardbibliothek, keine Abhängigkeiten.

## Einrichtung

Repo-Secret unter **Settings → Secrets and variables → Actions**:
- `NTFY_URL` = volle Topic-URL, z. B. `https://ntfy.sh/dein-topic`
- optional `NTFY_TOKEN` für geschützte Topics

Manuell testen: **Actions → Brotbackkurs-Monitor → Run workflow**.

## Lokal testen

```bash
NTFY_URL=https://ntfy.sh/dein-topic python3 monitor.py
```

Ohne `NTFY_URL` wird die Nachricht nur in der Konsole ausgegeben.

## Hinweise

- Stand Dez. 2026 gibt es in diesen drei Städten **keine** echten Brotbackkurse,
  daher meldet der Monitor zunächst „keine Termine" und schlägt an, sobald dort
  echte Kurse/Termine erscheinen.
- Ob in einem bereits ausgebuchten Termin wieder ein Platz frei wird, lässt sich
  über die öffentlichen Seitendaten nicht zuverlässig erkennen.
