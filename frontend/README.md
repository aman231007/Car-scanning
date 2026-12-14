# Blitzer Cockpit

aus folgendem repo:(https://github.com/aman231007/Car-scanning/tree/claude/project-thread-11dwtg) Baue eine Web-App „Blitzer“ zur Geschwindigkeitsmessung von Autos aus Videos. Sprache: Deutsch.

Design: dunkles, modernes Dashboard (fast schwarz, Akzentfarbe Signalrot #E10600 wie ein Blitzer, Grün/Gelb/Rot für Tempo-Status), klare Sans-Serif-Schrift (Inter), große Zahlen für km/h, abgerundete Karten, dezente Animationen. Voll responsive (Handy + Desktop).

Seiten:

1. Start/Upload

   - Großes Drag-&-Drop-Feld „Video hier ablegen“ (mp4, mov, max. 500 MB) plus Button „Datei wählen“.

   - Optionale Einstellungen (einklappbar): Tempolimit in km/h (Standard 50), Kamerahöhe in m, „Messpunkte anzeigen“ (Schalter), „Stehende Autos anzeigen“ (Schalter).

   - Button „Auswerten“.

2. Verarbeitung

   - Fortschrittsbalken mit Prozent und Schritt-Anzeige (Hochladen → Autos erkennen → Geschwindigkeit messen → Video rendern), Restzeit-Schätzung.

   - Status per Polling alle 2 s von GET /api/jobs/{id}.

3. Ergebnis

   - Oben: Videoplayer mit dem fertigen Ergebnisvideo + Download-Button.

   - Kennzahlen-Karten: Anzahl Autos, schnellstes Auto, Durchschnitt, Anzahl über dem Limit.

   - Tabelle pro Auto: ID, gemessene km/h (Badge grün/gelb/rot je nach Limit), Zeitpunkt im Video (Klick springt im Player dorthin), Blitzerfoto als Vorschaubild.

   - Button „Neues Video auswerten“.

4. Verlauf: Liste früherer Auswertungen mit Datum, Vorschaubild, Anzahl Autos.

Backend-Anbindung (eigene API, Basis-URL als Umgebungsvariable VITE_API_URL):

- POST /api/jobs (multipart: video, limit, show_points, show_standing) → { id }

- GET /api/jobs/{id} → { status: "queued"|"running"|"done"|"error", progress: 0-100, step, eta_s }

- GET /api/jobs/{id}/result → { video_url, cars: [{ id, kmh, t_s, snapshot_url }] }

Fehler freundlich anzeigen (z. B. „Kein fahrendes Auto gefunden“).

This project was built with [Lovable](https://lovable.dev).

## Build with Lovable

Continue developing this project in the [Lovable editor](https://lovable.dev/projects/438d7446-341a-48a3-a4e2-516d63154aef).

- **Ship faster**: describe what you want to build and Lovable handles the code.
- **Stay in sync**: every change made in Lovable is committed straight to this repository.
- **Full ownership**: this code is yours. Push to `main` on GitHub and your changes sync back into Lovable, ready for your next prompt.

## Development

Prefer working locally? You need Node.js and npm — [install with nvm](https://github.com/nvm-sh/nvm#installing-and-updating).

```sh
git clone <this-repository-url>
cd <repository-name>
npm i
npm run dev
```
