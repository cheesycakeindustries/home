# SD-Rescue

Stellt **Fotos und Videos von formatierten SD-Karten** wieder her. Schwerpunkt
sind Kameradaten: Sony **ARW**, JPEG, MP4/XAVC S. Dazu kommen NEF, CR2, CR3, DNG,
PNG, MOV und HEIC.

Das Programm arbeitet mit *File Carving*. Es liest die Karte Sektor für Sektor
und sucht nach den typischen Anfängen von Bild- und Videodateien. Das
Dateisystem ist dabei egal, deshalb klappt es auch nach dem Formatieren. Die
Karte wird **nur gelesen**, nie beschrieben.

## Bevor du anfängst: die wichtigsten Regeln

1. **Die Karte nicht mehr benutzen.** Kein neues Foto, nicht nochmal
   formatieren, nichts darauf kopieren. Jeder Schreibvorgang kann alte Daten
   endgültig überschreiben.
2. **Der Zielordner darf nie auf der Karte liegen**, sondern auf der Festplatte
   oder einem anderen Laufwerk.
3. Wenn Windows anbietet „Datenträger muss formatiert werden“, dann auf
   **Abbrechen** klicken.

### Wann klappt es, wann nicht?

| Situation | Chance |
|---|---|
| Schnellformat am PC, Formatieren in der Kamera (Standard) | gut, die Daten liegen meist noch da |
| Danach weiter fotografiert | Teile sind überschrieben, ältere Dateien können fehlen |
| „Vollständig formatieren“ unter Windows (ohne Haken bei Schnellformatierung) | sehr gering, dabei werden Nullen geschrieben |
| SD Card Formatter mit „Overwrite format“ oder Löschen per Erase-Befehl | sehr gering |
| Sony „Vollständig formatieren“ (bei einigen Modellen) | meist verloren |

Die Wiederherstellung klappt am besten bei Dateien, die **am Stück** auf der
Karte liegen. Bei Kameras ist das fast immer so, weil sie Dateien nacheinander
schreiben. Stark zerstückelte Dateien (zum Beispiel nach vielen Lösch- und
Schreibvorgängen am PC) kommen eventuell nur teilweise zurück. Solche Dateien
bekommen den Zusatz `_unvollstaendig` im Namen.

## Installation

Nötig ist Python ab Version 3.9 (<https://www.python.org>, unter Windows beim
Installieren „Add to PATH“ anhaken). Weitere Pakete braucht es nicht.

Den Ordner herunterladen (auf GitHub „Code → Download ZIP“) und entpacken.

## Bedienung

Für den Zugriff auf die Karte als Laufwerk sind Administratorrechte nötig.

- **Windows:** die Eingabeaufforderung per Rechtsklick „Als Administrator ausführen“
- **macOS/Linux:** den Befehl mit `sudo` davor starten

Im entpackten Ordner:

### Grafische Oberfläche

```
python -m sdrescue
```

Karte aus der Liste wählen, Zielordner festlegen, auf „Suche starten“ klicken.

### Kommandozeile

```
python -m sdrescue geraete                          # Laufwerke anzeigen
python -m sdrescue scan QUELLE ZIELORDNER           # suchen und speichern
python -m sdrescue scan QUELLE --nur-auflisten      # nur nachsehen, was da ist
python -m sdrescue scan QUELLE ZIEL -t raw,jpg      # nur RAW und JPEG
```

So heißt die Karte (`QUELLE`) je nach System:

| System | Beispiel | Hinweis |
|---|---|---|
| Windows | `\\.\PhysicalDrive2` | Nummer aus `geraete` oder der Datenträgerverwaltung |
| Windows | `\\.\E:` | Laufwerksbuchstabe, geht nur, solange Windows das Laufwerk noch zeigt |
| macOS | `/dev/rdisk4` | Nummer aus `diskutil list`, vorher `diskutil unmountDisk /dev/disk4` |
| Linux | `/dev/sdb` oder `/dev/mmcblk0` | siehe `lsblk` |

**Wichtig:** Immer die ganze Karte angeben (zum Beispiel `PhysicalDrive2`,
`/dev/sdb`), keine Partition. Beim Formatieren kann sich die Partition
verschieben.

### Empfohlen: erst ein Abbild ziehen

Ist die Karte alt oder wackelig, sichere sie zuerst einmal komplett als Datei
und durchsuche danach die Datei:

```
python -m sdrescue abbild \\.\PhysicalDrive2 D:\karte.img
python -m sdrescue scan D:\karte.img D:\gerettet
```

Unlesbare Sektoren werden dabei mit Nullen gefüllt und gezählt.

## Ergebnis

```
gerettet/
  arw/20260514_153012_0001a2b400.arw    ← Aufnahmedatum aus EXIF + Position
  jpg/20260514_153012_0001c3d000.jpg
  mp4/f0004f00000.mp4                   ← ohne EXIF: nur Position auf der Karte
  bericht.csv                           ← Liste aller Funde (öffnet sich in Excel)
```

Ursprüngliche Dateinamen (wie `DSC01234.ARW`) und Ordner lassen sich mit diesem
Verfahren grundsätzlich nicht zurückholen. Sie standen im Dateisystem, und das
wurde durch das Formatieren ersetzt.

## Alternativen

Wenn SD-Rescue etwas nicht findet, lohnt ein Versuch mit dem bewährten, freien
Programm **PhotoRec** (<https://www.cgsecurity.org>). Es arbeitet nach demselben
Prinzip und kennt deutlich mehr Dateiformate.

## Für Entwickler

```
python -m pytest tests
```

Die Tests bauen ein künstliches „formatiertes“ Karten-Abbild und prüfen, ob alle
Dateien bitgenau zurückkommen.
