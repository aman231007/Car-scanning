# Car-scanning

Erkennt und verfolgt Fahrzeuge (Auto, Bus, LKW) in Videos mit YOLO11-seg und ByteTrack. Jedes Fahrzeug bekommt eine Maske und eine feste ID (`#7 car 91%`). Ziel des Projekts ist ein Hobby-Blitzer, der die Geschwindigkeit pro Auto misst. Das ist ein Lernprojekt, kein geeichtes Messgerät.

## Installation (Windows)

Python 3.10 oder neuer, dann im Projektordner:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Das Modell `models/yolo11m-seg.pt` liegt nicht im Repo. Fehlt es, lädt Ultralytics `yolo11m-seg.pt` beim ersten Start automatisch herunter.

## Aufruf

Vorschaufenster (rechnet beim ersten Mal das Video vor, danach flüssige Wiedergabe aus dem Cache; Q oder Esc beendet):

```powershell
python main.py --source verkehr.mp4
```

Ergebnis als MP4 mit Originalton speichern:

```powershell
python main.py --source verkehr.mp4 --output ergebnis.mp4
```

Schneller Test mit nur 60 Frames, ohne Fenster:

```powershell
python main.py --source verkehr.mp4 --output test.mp4 --headless --max-frames 60
```

| Option | Standard | Bedeutung |
| --- | --- | --- |
| `--source` | (Pflicht) | Eingabevideo |
| `--output` | keins | MP4 speichern, überschreibt nie eine vorhandene Datei |
| `--headless` | aus | kein Fenster |
| `--width` | 1080 | Verarbeitungsbreite in Pixeln, 0 = Originalgröße |
| `--road-top` | 0 | oberen Bildanteil (0 bis 1) von der Erkennung ausnehmen |
| `--model` | `models/yolo11m-seg.pt` | YOLO-Gewichte |
| `--device` | cpu | `cpu`, `mps` oder CUDA-Index wie `0` |
| `--imgsz` | 960 | Bildgröße für YOLO |
| `--max-frames` | 0 | nur so viele Frames, 0 = ganzes Video |
| `--decoder` | auto | `ffmpeg` erzwingt FFmpeg statt OpenCV |
| `--clean` | aus | Titelbox ausblenden |
| `--calib` | keins | Kalibrierung (JSON von `calibrate.py`), schaltet km/h ein |
| `--stabilize` | aus | Verwacklung herausrechnen (Handyvideo ohne Stativ) |
| `--speed-window` | 1.0 | Sekunden Verlauf pro Geschwindigkeitswert |
| `--max-distance` | 30 | nur bis zu so vielen Metern vor der Kamera messen |

## Aufbau

| Datei | Inhalt |
| --- | --- |
| `main.py` | Einstiegspunkt: Kommandozeile, Verarbeitungsschleife, Vorschau mit Cache |
| `blitzer/video.py` | `VideoReader`: OpenCV, bei fehlendem Codec FFmpeg |
| `blitzer/overlay.py` | `render()` und `draw_title()`: Masken, Umrisse, Labels |
| `calibrate.py` | erstellt eine Kalibrierung: Rechteck anklicken oder Kameramodell |
| `blitzer/calibration.py` | Homographie Pixel → Meter auf der Fahrbahn |
| `blitzer/speed.py` | Geschwindigkeit pro Track aus 1 s Verlauf (Gerade durch Weg über Zeit) |
| `blitzer/stabilize.py` | Verwacklung ausgleichen (ORB-Merkmale, Fahrzeuge ausgeblendet) |
| `blitzer/violations.py` | Limit, Blitzerfoto, CSV (Phase 5, noch leer) |

## Testvideo für die Genauigkeit

Für spätere Messungen braucht es ein Video mit bekannter Geschwindigkeit: Kamera fest auf ein Stativ, erhöht, 30 fps oder mehr. Ein Auto fährt mit Tempomat einmal 30 und einmal 50 km/h vorbei, am besten mehrmals. Notiere zu jeder Fahrt die Tacho-Geschwindigkeit und miss eine Strecke auf der Fahrbahn mit dem Maßband (zum Beispiel eine Leitlinie), das wird die Kalibrierung.

## Geschwindigkeit messen

1. Kalibrierung einmal pro Kameraposition erstellen. Am genauesten mit einem ausgemessenen Rechteck auf der Fahrbahn (zum Beispiel Fahrbahnbreite × Länge zwischen zwei Leitlinien):

   ```powershell
   python calibrate.py --source verkehr.mp4 --out calib/strasse.json --rect 3.0 6.0
   ```

   Ecken in dieser Reihenfolge anklicken: nah links, nah rechts, fern rechts, fern links. Enter speichert.

   Ohne Messung geht es mit dem Kameramodell (Brennweite und Horizont in Pixeln bei `--width 1920`, Kamerahöhe in Metern):

   ```powershell
   python calibrate.py --source verkehr.mp4 --out calib/x.json --camera --focal 1540 --height 1.6 --horizon 463
   ```

2. Messen:

   ```powershell
   python main.py --source verkehr.mp4 --calib calib/strasse.json --output blitzer.mp4
   ```

   Am Ende steht pro Fahrzeug die letzte gemessene Geschwindigkeit in der Konsole, im Video steht sie am Label. Bei Handyvideos ohne Stativ `--stabilize` dazunehmen.

## Ergebnis der Testvideos (13.12.2026)

Zwei iPhone-Videos (4K, 30 fps, aus der Hand), ein VW Passat fährt frontal auf die Kamera zu und erreicht erst am Ende die Zielgeschwindigkeit. Auf dem Tacho standen am Ende 33 und 50 km/h. Nichts auf der Straße war ausgemessen, deshalb `calib/IMG_7861.json` und `calib/IMG_7862.json` aus dem Kameramodell:

- Horizont und Kamerahöhe (1,6 m) aus dem Auto selbst geschätzt: Unterkante und Höhe der Box wachsen beim Näherkommen im festen Verhältnis Kamerahöhe / Autohöhe (Passat 1,48 m).
- Brennweite 1670 px bei 1920 Breite (rund 60° Bildwinkel), so gewählt, dass beide Fahrten zusammen am besten zum Tacho passen. Alle km/h skalieren direkt mit dieser einen Zahl.

| Video | Tacho am Ende | gemessen (letzte Sekunde, ~6 m vor der Kamera) | Abweichung |
| --- | --- | --- | --- |
| IMG_7861 (12 s) | 33 km/h | 32,2 km/h | −2 % |
| IMG_7862 (13 s) | 50 km/h | 50,1 km/h | 0 % |

Aufruf: `python main.py --source IMG_7861.mov --calib calib/IMG_7861.json --stabilize --output blitzer_33.mp4`.

Was die Messung unabhängig von der Kalibrierung zeigt: Das Verhältnis der beiden Geschwindigkeiten (50,1 / 32,2 = 1,56) passt zum Tacho (50 / 33 = 1,52). Die absolute Größe hängt an der Brennweite. Die Breite des Autos (1,83 m) hilft dabei nicht, sie legt nur den Maßstab quer zur Straße fest. Für die Tiefe braucht es eine Länge entlang der Straße.

Tachos zeigen in Deutschland meist etwas zu viel an. Die echten Geschwindigkeiten lagen deshalb wahrscheinlich ein paar Prozent darunter, und die Kalibrierung misst entsprechend etwas zu hoch. Eine ausgemessene Strecke entlang der Fahrbahn (dann `--rect` statt `--camera`) oder eine GPS-Geschwindigkeit würde das klären.
