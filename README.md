# Car-scanning

Erkennt und verfolgt Fahrzeuge (Auto, Bus, LKW) in Videos oder live von einer Kamera mit YOLO11 und ByteTrack. Jedes Fahrzeug bekommt eine Maske und eine feste ID (`#7 car 91%`). Ziel des Projekts ist ein Hobby-Blitzer, der die Geschwindigkeit pro Auto misst. Das ist ein Lernprojekt, kein geeichtes Messgerät.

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
| `--source` | (Pflicht) | Videodatei, Kameranummer (`0`, `1`, ...) oder Stream-URL (`rtsp://...`) |
| `--live` | aus | Echtzeitmodus (bei Kamera und URL automatisch), siehe unten |
| `--loop` | aus | Live mit Datei: am Ende von vorn |
| `--cam-size` | Kamera-Standard | gewünschte Kameraauflösung, z. B. `1920x1080` |
| `--cam-fps` | Kamera-Standard | gewünschte Kamera-Bildrate |
| `--output` | keins | MP4 speichern, überschreibt nie eine vorhandene Datei |
| `--headless` | aus | kein Fenster |
| `--width` | 1080 | Verarbeitungsbreite in Pixeln, 0 = Originalgröße |
| `--road-top` | 0 | oberen Bildanteil (0 bis 1) von der Erkennung ausnehmen |
| `--zone` | ganzes Bild | Messzone als Bildanteile `X1 Y1 X2 Y2`, z. B. `0 0.4 1 1`; nur dieser Ausschnitt geht an YOLO |
| `--model` | Datei: `yolo11m-seg.pt`, live: `yolo11n.pt` | YOLO-Gewichte (aus `models/`, sonst automatischer Download) |
| `--device` | auto | `auto` (NVIDIA, dann Apple, dann CPU), `cpu`, `mps` oder CUDA-Index wie `0` |
| `--backend` | auto | `auto` nimmt auf der CPU OpenVINO (gleiches Modell, etwa 4-mal schneller; der Export entsteht beim ersten Start in `models/`), auf der GPU PyTorch; `torch` oder `openvino` erzwingen es |
| `--half` | aus | FP16 auf der GPU, schneller auf NVIDIA |
| `--imgsz` | Datei: 960, live: 640 | Bildgröße für YOLO |
| `--max-frames` | 0 | nur so viele Frames, 0 = ganzes Video |
| `--decoder` | auto | `ffmpeg` erzwingt FFmpeg statt OpenCV |
| `--clean` | aus | Titelbox, Live-Statusbox und Zonenrahmen ausblenden |
| `--show-standing` | aus | auch stehende (parkende) Fahrzeuge umranden, sie bekommen trotzdem nie km/h |
| `--show-points` | aus | zeigt, womit gemessen wird: Straßen-Raster entlang der Fahrlinie (aus der roten Spur aller fahrenden Autos; bei Dateien in einem 2. Durchgang, live laufend; nur Anzeige, ändert keine km/h), Reifen-Aufstandspunkte (gelb), Bodenpunkt in Metern (rot), Spur der letzten Sekunden und die Gerade durch die Bodenpunkte im Messfenster (m/s und km/h; das große km/h-Schild ist der Median der letzten 5 solcher Werte); nicht gemessene Autos grau mit Grund (Bildrand, Objektiv-Rand, doppelt) |
| `--report` | keins | JSON mit km/h, Zeitpunkt und Box jedes gemessenen fahrenden Autos (nur Dateien, nutzt die Web-API) |
| `--calib` | keins | Kalibrierung (JSON von `calibrate.py`), schaltet km/h ein |
| `--stabilize` | aus | Verwacklung herausrechnen (Handyvideo ohne Stativ) |
| `--speed-window` | 1.0 | Sekunden Verlauf pro Geschwindigkeitswert |
| `--max-distance` | 30 | nur bis zu so vielen Metern vor der Kamera messen |

## Web-API (für die Lovable-Oberfläche)

`api/server.py` ist ein kleiner Server (FastAPI), über den eine Web-Oberfläche Videos hochlädt und das Ergebnis abholt. Er ruft intern genau `main.py` auf (Dateimodus, `--clean`, Breite 1080, `--report`), misst also wie die Kommandozeile. Videos werden nacheinander ausgewertet (eins nach dem anderen, die CPU ist sonst überlastet). Alles liegt in `api_data/jobs/<id>/`, der Verlauf bleibt nach einem Neustart erhalten.

Starten (im Projektordner, mit aktivierter `.venv` und `pip install -r requirements.txt`):

```powershell
python -m api.server
```

Dann läuft er auf `http://127.0.0.1:8000`, die interaktive Doku zum Ausprobieren ist unter `http://127.0.0.1:8000/docs`. Umgebungsvariablen: `PORT` (8000), `HOST` (127.0.0.1), `PUBLIC_URL` (Adresse, unter der das Frontend den Server erreicht; sonst aus der Anfrage), `BLITZER_DATA` (Datenordner), `BLITZER_MAX_MB` (500), `BLITZER_CORS_ORIGINS` (weitere erlaubte Frontend-Adressen, mit Komma).

| Endpunkt | Antwort |
| --- | --- |
| `POST /api/jobs` (multipart: `video`, `limit`, `show_points`, `show_standing`, optional `camera_height`, `calib`, `stabilize`) | `{ id }` |
| `GET /api/jobs/{id}` | `{ status: queued/running/done/error, progress: 0-100, step, eta_s, error, message, position }` |
| `GET /api/jobs/{id}/result` | `{ video_url, cars: [{ id, kmh, t_s, snapshot_url, over_limit, kmh_last, kmh_max }], stats, limit, message }` |
| `GET /api/jobs` | Verlauf: `[{ id, status, filename, created_at, cars_count, max_kmh, over_limit, thumbnail_url }]` |
| `DELETE /api/jobs/{id}` | löscht die Auswertung (bricht sie ab, falls sie läuft) |
| `GET /api/calibrations` | Namen für `calib` (Dateien in `calib/`) |
| `GET /files/{id}/result.mp4`, `.../snapshots/car_1.jpg`, `.../thumb.jpg` | Ergebnisvideo (H.264, mit Spulen) und Blitzerfotos |

- `kmh` ist der Wert über die ganze Durchfahrt (`pass`), `t_s` der Zeitpunkt des Blitzerfotos (Auto am größten im Bild). Das Foto ist ein Ausschnitt aus dem Ergebnisvideo mit dem km/h-Schild.
- Kein fahrendes Auto: `status` ist `done`, `cars` leer und `message` = „Kein fahrendes Auto gefunden“. Fehler (kaputtes Video usw.) stehen in `error` auf Deutsch.
- Kalibrierung: Ohne `calib` schätzt der Server sie aus dem Kameramodell (iPhone-Hauptkamera, Horizont bei 43 % der Bildhöhe) und der Kamerahöhe `camera_height` (Standard 1,6 m). Das passt nur zu Handyvideos ungefähr in Augenhöhe Richtung Straße; genauer ist eine eigene Kalibrierung mit `calibrate.py` in `calib/`, die man dann per `calib` auswählt.
- `stabilize` ist standardmäßig an (Handy aus der Hand). Mit Stativ `stabilize=false` schicken, das ist schneller.
- CORS erlaubt `*.lovable.app`, `*.lovableproject.com`, `*.lovable.dev` und `localhost`.

Getestet (4 CPU-Kerne, OpenVINO): IMG_7861 mit `calib=IMG_7861` 33,1 km/h (Tacho 33) in 78 s, IMG_7862 nur mit `camera_height=1.59` ohne Kalibrierdatei 49,1 km/h (Tacho 50) in 91 s.

### Mit Lovable verbinden

Lovable läuft im Internet, der Server auf deinem PC. Dazwischen braucht es einen Tunnel mit https-Adresse, am einfachsten Cloudflare (kostenlos, ohne Konto):

```powershell
winget install Cloudflare.cloudflared
python -m api.server
# in einem zweiten Fenster:
cloudflared tunnel --url http://localhost:8000
```

`cloudflared` zeigt eine Adresse wie `https://irgendwas.trycloudflare.com`. Die trägst du in Lovable als `VITE_API_URL` ein (ohne `/` am Ende). Die Adresse ändert sich bei jedem Start von `cloudflared`; eine feste bekommt man mit einem Cloudflare-Konto und eigenem Tunnel. Cloudflare nimmt Uploads bis etwa 100 MB an, für größere Videos den Server direkt ins Netz stellen (z. B. ein Rechner mit öffentlicher Adresse). Der PC muss während der Auswertung laufen.

## Aufbau

| Datei | Inhalt |
| --- | --- |
| `main.py` | Einstiegspunkt: Kommandozeile, Verarbeitungsschleife, Vorschau mit Cache |
| `blitzer/video.py` | `VideoReader`: OpenCV, bei fehlendem Codec FFmpeg; `FrameWriter`: MP4 über FFmpeg |
| `blitzer/camera.py` | `LiveSource`: Kamera/Stream/Datei in eigenem Thread, immer nur das neueste Bild |
| `blitzer/overlay.py` | `render()` und `draw_title()`: Masken, Umrisse, Labels |
| `calibrate.py` | erstellt eine Kalibrierung: Rechteck anklicken oder Kameramodell |
| `estimate_lens.py` | schätzt die Objektiv-Verzerrung (`lens_k`) aus vorbeifahrenden Autos |
| `blitzer/calibration.py` | Objektiv-Entzerrung + Homographie Pixel → Meter auf der Fahrbahn |
| `blitzer/ground.py` | Reifen-Aufstandspunkte aus der Segmentierungsmaske (sonst Box-Ecken) |
| `blitzer/speed.py` | Geschwindigkeit pro Fahrzeug: live aus 1 s Verlauf, am Ende über die ganze Durchfahrt; ID-Wechsel werden zusammengeführt |
| `blitzer/motion.py` | `MotionGate`: fährt das Fahrzeug oder steht es (Verwacklung herausgerechnet) |
| `blitzer/stabilize.py` | Verwacklung ausgleichen (ORB-Merkmale, Fahrzeuge ausgeblendet) |
| `api/server.py` | Web-API für die Oberfläche: Upload, Warteschlange, Fortschritt, Ergebnis, Blitzerfotos, Verlauf |
| `blitzer/violations.py` | Limit, Blitzerfoto, CSV (Phase 5, noch leer) |

## Nur fahrende Fahrzeuge

Stehende Autos werden weiter erkannt und verfolgt, im Video aber nicht umrandet und ohne km/h. Ob ein Fahrzeug fährt, entscheidet `blitzer/motion.py` im Bild, unabhängig von der Kalibrierung: Die Kamerabewegung wird per Phasenkorrelation (etwa 1 ms pro Bild) herausgerechnet, dann zählt, wie weit sich die Box in einer Sekunde verschiebt oder wächst, gemessen an ihrer Höhe. Ab 0,25 Boxhöhen pro Sekunde gilt das Fahrzeug als fahrend, erst nach einer Sekunde unter 0,10 wieder als stehend. Wird eine Box von einem näheren Fahrzeug verdeckt, behält sie ihren Zustand. Vorher bekam ein geparkter Transporter in 30 m Entfernung durch das Wackeln der Hand 4 bis 8 km/h.

## Live-Betrieb

Mit Kamera statt Datei läuft alles in Echtzeit: Ein eigener Thread liest die Kamera und hält nur das neueste Bild bereit. Ist die Erkennung langsamer als die Kamera, werden Bilder verworfen, statt dass sich Verzögerung aufstaut. Jedes Bild bekommt seinen Zeitstempel direkt beim Einlesen, deshalb stimmen die km/h auch bei schwankender Bildrate. Live nutzt standardmäßig das schnelle Detektionsmodell `yolo11n.pt` (ohne Masken) mit `--imgsz 640`.

```powershell
# USB-/Webcam (0 = erste Kamera)
python main.py --source 0 --calib calib/strasse.json
# IP-Kamera, dazu mitschneiden
python main.py --source rtsp://user:pass@192.168.1.50:554/stream1 --calib calib/strasse.json --output live.mp4
# Live-Modus mit einer Datei testen (in Echtzeit abgespielt, Bilder werden wie live verworfen)
python main.py --source IMG_7862.mov --live --calib calib/IMG_7862.json
```

Oben links stehen die verarbeiteten Bilder pro Sekunde (grün ab 20), die Verzögerung und der Anteil verworfener Bilder. Ziel sind mindestens 20, besser 30 FPS: Je weniger Bilder, desto ungenauer die km/h bei schnellen Autos.

Schneller machen, der Reihe nach:

1. GPU: `--device auto` nimmt sie automatisch. Mit NVIDIA zusätzlich `--half`. Dafür muss PyTorch mit CUDA installiert sein (`pip install torch --index-url https://download.pytorch.org/whl/cu124`), sonst läuft alles auf der CPU.
2. Messzone: `--zone 0 0.35 1 1` gibt nur den unteren Teil an YOLO, der Himmel kostet dann keine Rechenzeit.
3. Kleinere Bildgröße: `--imgsz 480` (weiter entfernte Autos werden schlechter erkannt).
4. Ohne GPU läuft das Modell automatisch über OpenVINO (`--backend auto`, braucht `pip install openvino`). Beim ersten Start wird das Modell einmalig exportiert (`models/<name>_openvino_model/`), danach geht es direkt los. Auf Rechnern mit Intel-Grafik (Iris Xe, Arc) rechnet OpenVINO mit der Umgebungsvariable `BLITZER_OV_DEVICE=intel:gpu` auf der Grafikkarte; der erste Lauf danach dauert länger, weil das Modell für die GPU übersetzt wird. Gemessen mit yolo11m-seg auf einem i5-12500H, 5-s-Video in 1080p mit Video-Export: CPU 0,9 Bilder/s, Iris Xe 3,6 Bilder/s, mit `--stride 2` und Verwacklungsausgleich (API-Standard) 6,3 Bilder/s. Für NVIDIA ist TensorRT (`yolo export ... format=engine`) das Gegenstück, auf dem Mac `format=coreml`.

Gemessen auf einem Cloud-Rechner mit 4 CPU-Kernen ohne GPU (Testvideos als Live-Quelle, `--width 1080`): mit PyTorch 14 bis 16 FPS mit ganzem Bild, 22 FPS mit `--zone 0 0.4 1 1`, mit `--stabilize` nur 6 bis 8 FPS. Mit OpenVINO (Standard auf der CPU) 24 FPS mit ganzem Bild und 9 FPS mit `--stabilize`; dann bremst der Verwacklungsausgleich, mit Stativ fällt er weg. Die km/h stimmen trotzdem, weil jedes Bild seinen echten Zeitstempel hat: live 32,0 km/h (Tacho 33) und 50,6 km/h (Tacho 50). Eine NVIDIA-GPU schafft 30 FPS ohne Mühe.

Videodateien (yolo11m-seg, 960 px, `--stabilize`) auf denselben 4 CPU-Kernen: mit PyTorch etwa 0,7 bis 0,9 s pro Bild, mit OpenVINO etwa 0,2 s. Beide Testvideos (774 Bilder) brauchen so knapp 3 statt rund 10 Minuten. Der Verwacklungsausgleich läuft dabei in einem zweiten Thread parallel zur Erkennung des nächsten Bildes. Die km/h ändern sich dadurch nicht (OpenVINO gegen PyTorch höchstens 0,2 km/h Rechenrauschen: 33,1 statt 33,3 und 52,1 statt 52,0).

Für die km/h nimmt der Blitzer die ungefilterte YOLO-Box, nicht die Box aus dem Kalman-Filter von ByteTrack. Der Filter rechnet mit festen Zeitschritten und hinkt bei verworfenen Bildern hinter schnellen Autos her (live kamen so 75 statt 50 km/h heraus).

Die Kalibrierung muss zur Kamera passen: dieselbe Position und dasselbe Seitenverhältnis wie beim Kalibrieren (bei einem anderen Seitenverhältnis gibt es eine Warnung). Ein Standbild für `calibrate.py` bekommt man, indem man mit `--output` kurz mitschneidet. Für den Live-Betrieb die Kamera fest montieren (erhöht, Stativ oder Halterung), 30 fps oder mehr, kurze Belichtungszeit. Ein iPhone geht als Kamera über eine Webcam-App (z. B. Camo oder Iriun), dann erscheint es als Kameranummer.

## Testvideo für die Genauigkeit

Was die Messung genau macht: Bodenpunkt jedes Fahrzeugs = Mitte zwischen den beiden Reifen-Aufstandspunkten (aus der Segmentierungsmaske; ohne Maske die unteren Box-Ecken), beide erst entzerrt und in Meter umgerechnet. Die Zeit kommt aus den Zeitstempeln der Videodatei. Was dabei hilft:

- Stativ statt Hand: kein Wackeln, `--stabilize` unnötig.
- 30 fps oder mehr: Ein quer fahrendes Auto mit 50 km/h ist oft nur eine Sekunde ganz im Bild, bei 7 fps sind das 7 Messpunkte, bei 30 fps 30.
- Kamera so, dass die Autos möglichst lange ganz im Bild sind (schräg statt genau quer).
- Ein Segmentierungsmodell (`-seg`, Standard bei Dateien), sonst fehlen die Reifenpunkte.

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

   Weitwinkel- und Überwachungskameras biegen gerade Linien zum Rand hin (tonnenförmige Verzerrung, Handy: keine). Den Wert dafür schätzt `estimate_lens.py` aus einem Video, in dem Autos quer durchs Bild fahren: Der Abstand zwischen Vorder- und Hinterrad muss überall gleich sein. Ohne bekannte Geschwindigkeit. Am besten mit Autos in beiden Richtungen (nahe und ferne Spur decken verschiedene Bildteile ab); mehrere Videos derselben Kamera gehen auf einmal:

   ```powershell
   python estimate_lens.py --source richtung_a.mp4 richtung_b.mp4 --calib calib/strasse.json --out calib/strasse_lens.json
   ```

   Gerade Linien auf der Straße (Bordstein, Fugen) wären in der Theorie auch ein Maßstab; im Test mit ForeSpeed waren sie aber unzuverlässig (Bordsteinabsenkungen an Einfahrten, zwei Kanten pro Bordstein) und ergaben Werte, die nicht zu den Autos passten (Kasa −0,37 statt −0,46, Lorex −0,69 statt −0,36). Die Autos sind der verlässlichere Maßstab.

   Oder von Hand mit `calibrate.py ... --lens-k -0.4` (typisch −0,3 bis −0,6).

2. Messen:

   ```powershell
   python main.py --source verkehr.mp4 --calib calib/strasse.json --output blitzer.mp4
   ```

   Am Ende steht pro Fahrzeug in der Konsole: `pass` = Gerade durch alle Messpunkte der Durchfahrt (am genauesten bei gleichbleibendem Tempo) und `last` = letzter Wert (besser, wenn das Auto noch beschleunigt), im Video steht sie am Label. Bei Handyvideos ohne Stativ `--stabilize` dazunehmen.

## Test mit fremden Videos: ForeSpeed (14.12.2026)

[ForeSpeed](https://github.com/ampedsoftware/forespeed) (CC BY-NC 4.0): Überwachungskameras filmen einen Ford F-150, der quer mit 30 bis 31 mph (48 bis 50 km/h, laut Paper) vorbeifährt. Auf der Fahrbahn ist ein Rechteck von 256 × 144 Zoll (6,50 × 3,66 m) zwischen den Betonfugen ausgemessen. Kalibrierungen: `calib/forespeed/`.

Der erste Lauf maß rund 30 % zu wenig. Ursachen und Umbau:

- Der Bodenpunkt war die Pixelmitte der Box. Bei einem quer fahrenden Auto ist das wegen Perspektive und Objektiv nicht die Mitte des Autos. Jetzt werden die beiden unteren Ecken einzeln in Meter umgerechnet und gemittelt.
- Starke Weitwinkel-Verzerrung: neue Option `--lens-k`. Der Wert wurde ohne die echten Geschwindigkeiten bestimmt, nur so, dass der Pickup überall im Bild gleich lang ist (dann stimmt auch der Radstand: 3,66 statt 3,68 m).
- Boxen, die den Bildrand berühren (1,5 % der Breite), werden nicht gemessen.
- Quer fahrende Autos sind oft nur eine Sekunde zu sehen: Die Bewegungserkennung entscheidet bei deutlicher Bewegung schon nach 0,3 s, und eine Messung braucht nur noch 4 Punkte über 0,3 s.

Zweiter Umbau (Reifenpunkte, `estimate_lens.py`, Zeitstempel der Datei, Wert über die ganze Durchfahrt, ID-Wechsel zusammengeführt, halb sichtbare Autos aussortiert). `lens_k` jeweils nur aus Durchfahrt 2 geschätzt (Kasa −0,48, Lorex −0,32), ohne die echten Geschwindigkeiten:

| Kamera | Durchfahrt | echt | 1. Lauf | 1. Umbau | jetzt (`pass`) | Abweichung |
| --- | --- | --- | --- | --- | --- | --- |
| Kasa 1080p, 15 fps | 2 | 48,3 km/h | 33,6 | 42,0 | 45,8 | −5 % |
| | 4 | 49,9 km/h | 41,1 | 46,8 | 47,9 | −4 % |
| | 6 | 48,3 km/h | 32,4 | 38,2 | 48,8 | +1 % |
| Lorex 4K, 7 fps | 2 | 48,3 km/h | – | 42,3 | 48,3 | 0 % |
| | 4 | 49,9 km/h | 31,6 | 40,9 | 44,3 | −11 % |
| | 6 | 48,3 km/h | 34,2 | 40,7 | 44,0 | −9 % |

Im Schnitt −5 % (erster Lauf −29 %). Die „echten“ Werte sind im Paper nur ganze mph; eine Messung über den Radstand ergab bei Kasa 2 rund 46 km/h. Lorex bleibt schwächer: nur 7 fps, also 5 bis 7 Messpunkte pro Durchfahrt.

Eigene iPhone-Videos mit dem Umbau (letzter Wert, das Auto beschleunigt bis zum Ende): 33,1 km/h (Tacho 33) und 52,8 km/h (Tacho 50), vorher 31,9 und 50,7. Beide rund 4 % höher, weil die Reifenpunkte etwas anders liegen als die Box-Unterkante. Die Brennweite dieser Kalibrierung war damals an den Tacho angepasst und nicht gemessen; eine ausgemessene Strecke auf der Straße würde das klären.

## Dritter Umbau: kurze Durchfahrten (18.12.2026)

Test mit allen 6 ForeSpeed-Durchfahrten pro Kamera. Neu dabei sind 1, 3 und 5: Dort fährt der Pickup von links nach rechts auf der näheren Spur. Mit dem alten Stand lagen diese Fahrten rund 33 % zu niedrig. Was geändert wurde:

- **Reifenpunkte über die Standlinie** (`blitzer/ground.py`): Bisher galt der tiefste Punkt jeder Maskenhälfte als Reifen. Steht das Auto schräg im Bild (Weitwinkel, Straße im Bogen), liegt der Schweller in der Mitte tiefer als das Vorderrad, und der vordere Punkt rutschte zur Mitte. Jetzt wird eine Gerade unter die Maske gelegt, und die beiden Berührpunkte sind die Reifen. Das war der Hauptfehler.
- **Box aus der Maske:** Bei 7 fps passt die Tracker-Box manchmal nur auf einen Teil des Autos, die Maske zeigt aber das ganze Auto.
- **Halb abgeschnittene Autos zählen mit,** solange beide Reifen im Bild sind. Ihr Abstand in Metern muss dabei zum Radstand aus den vollständig sichtbaren Bildern passen (±15 %). Das verlängert kurze Durchfahrten deutlich.
- **Wert schon ab 3 Bildern** über die ganze Durchfahrt, für Querverkehr bei niedriger Bildrate. So ein Wert gilt nur, wenn das Auto sich mindestens 2 m bewegt hat und mindestens 10 km/h fährt, damit halb verdeckte parkende Autos keinen Wert bekommen.
- **`estimate_lens.py` nimmt mehrere Videos**, also Autos in beiden Richtungen. Neu bestimmt mit Durchfahrt 2 und 3: Kasa −0,46, Lorex −0,36.

| Kamera | Fahrt | Richtung | echt | vorher | jetzt | Abweichung |
| --- | --- | --- | --- | --- | --- | --- |
| Kasa 15 fps | 1 | → | 46,7 | 25,5 | 45,8 | −2 % |
| | 2 | ← | 48,3 | 45,9 | 45,7 | −5 % |
| | 3 | → | 48,3 | 25,6 | 48,2 | 0 % |
| | 4 | ← | 49,9 | 47,9 | 48,3 | −3 % |
| | 5 | → | 48,3 | 32,6 | 47,4 | −2 % |
| | 6 | ← | 48,3 | 48,7 | 48,0 | −1 % |
| Lorex 7 fps | 1 | → | 46,7 | – | 52,3 | +12 % |
| | 2 | ← | 48,3 | 41,6 | 48,0 | −1 % |
| | 3 | → | 48,3 | 44,6 | 54,6 | +13 % |
| | 4 | ← | 49,9 | 44,3 | 45,4 | −9 % |
| | 5 | → | 48,3 | 32,7 | 44,2 | −9 % |
| | 6 | ← | 48,3 | 44,0 | 44,9 | −7 % |

Im Schnitt liegt die Abweichung jetzt bei 5 % (Betrag) statt 19 %. Bei Kasa (15 fps) sind es 2 %, bei Lorex (7 fps) 8 %. Bei Lorex ist der Pickup nur in 3 bis 5 Bildern ganz zu sehen, und ein Pixel Fehler macht dann schon mehrere km/h aus. Der DVR teilt die Durchfahrten 1, 3 und 5 außerdem auf mehrere Dateien auf. Für den Test wurden sie mit gleichmäßigen 7 fps aneinandergehängt.

Eigene iPhone-Videos (frontal): 33,1 km/h (Tacho 33, unverändert) und 49,6 km/h (Tacho 50, vorher 52,1).

## Ergebnis der Testvideos (13.12.2026)

Zwei iPhone-Videos (4K, 30 fps, aus der Hand), ein VW Passat fährt frontal auf die Kamera zu und erreicht erst am Ende die Zielgeschwindigkeit. Auf dem Tacho standen am Ende 33 und 50 km/h. Nichts auf der Straße war ausgemessen, deshalb `calib/IMG_7861.json` und `calib/IMG_7862.json` aus dem Kameramodell:

- Horizont und Kamerahöhe (1,6 m) aus dem Auto selbst geschätzt: Unterkante und Höhe der Box wachsen beim Näherkommen im festen Verhältnis Kamerahöhe / Autohöhe (Passat 1,48 m).
- Brennweite 1670 px bei 1920 Breite (rund 60° Bildwinkel), so gewählt, dass beide Fahrten zusammen am besten zum Tacho passen. Alle km/h skalieren direkt mit dieser einen Zahl.

| Video | Tacho am Ende | gemessen (letzte Sekunde, ~6 m vor der Kamera) | Abweichung |
| --- | --- | --- | --- |
| IMG_7861 (12 s) | 33 km/h | 31,9 km/h | −3 % |
| IMG_7862 (13 s) | 50 km/h | 50,7 km/h | +1 % |

(Seit Phase 1 mit ungefilterten Boxen, vorher 32,2 und 50,1 km/h.)

Aufruf: `python main.py --source IMG_7861.mov --calib calib/IMG_7861.json --stabilize --output blitzer_33.mp4`.

Was die Messung unabhängig von der Kalibrierung zeigt: Das Verhältnis der beiden Geschwindigkeiten (50,1 / 32,2 = 1,56) passt zum Tacho (50 / 33 = 1,52). Die absolute Größe hängt an der Brennweite. Die Breite des Autos (1,83 m) hilft dabei nicht, sie legt nur den Maßstab quer zur Straße fest. Für die Tiefe braucht es eine Länge entlang der Straße.

Tachos zeigen in Deutschland meist etwas zu viel an. Die echten Geschwindigkeiten lagen deshalb wahrscheinlich ein paar Prozent darunter, und die Kalibrierung misst entsprechend etwas zu hoch. Eine ausgemessene Strecke entlang der Fahrbahn (dann `--rect` statt `--camera`) oder eine GPS-Geschwindigkeit würde das klären.
