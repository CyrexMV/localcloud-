# LocalCloud v2 (Windows 11 ↔ Android-Tablet)

Deine private, lokale Cloud mit **vollem Zugriff in beide Richtungen** (Tablet → PC **und** PC → Tablet) — im Heim-WLAN und unterwegs über **Tailscale**. Läuft nur, solange dein PC eingeschaltet ist.

## Funktionen
- **PC → Tablet & Tablet → PC (Vollzugriff):** Alle Windows-Laufwerke (`C:\`, `D:\`, …) und der gesamte Speicher deines Android-Tablets in einer modernen Dark-Mode-Oberfläche.
- **Direktes Hin- und Herschieben:** Dateien auf dem Tablet markieren → *Kopieren/Ausschneiden* → links auf deinen PC wechseln → *Hier einfügen* (und genauso umgekehrt).
- **Upload, Download & Vorschau:** Drag & Drop mit Fortschrittsbalken, ZIP-Download, direkte Vorschau für Bilder, Videos (Streaming), Audio, PDFs und Text/Code.
- **WLAN & Tailscale:** Funktioniert lokal im Heim-WLAN und verschlüsselt von unterwegs über Tailscale — ohne Port-Freigaben am Router.

---

## Teil 1: Windows-11-PC einrichten

1. **Python installieren** (falls noch nicht vorhanden): [python.org/downloads](https://www.python.org/downloads/) — beim Setup **„Add python.exe to PATH“** anhaken.
2. **`start_windows.bat` doppelklicken:**
   - Richtet automatisch die Python-Umgebung ein und startet den Server auf Port `8420`.
   - Zeigt dir deine **Heim-WLAN-Adresse**, deine **Tailscale-Adresse** und deinen **Tablet-Token** an.
3. **Ersteinrichtung:** Öffne `http://localhost:8420` im Browser und vergib dein Passwort.
4. **Autostart (optional):** Rechtsklick auf `install_autostart.ps1` → **„Mit PowerShell ausführen“**. LocalCloud startet dann automatisch mit Windows und endet, wenn der PC aus ist.

---

## Teil 2: Android-Tablet einrichten (für PC → Tablet Vollzugriff)

1. Kopiere die fertige App **`LocalCloud-Tablet.apk`** auf dein Android-Tablet (z. B. einfach per Browser über LocalCloud herunterladen oder per USB) und installiere sie (*Installation aus unbekannten Quellen* einmalig erlauben).
2. Öffne **LocalCloud Tablet** auf deinem Tablet:
   - Tippe auf **„Zugriff auf alle Dateien erlauben“** und aktiviere den Schalter für LocalCloud.
   - Trage deine **Server-Adresse** (am besten deine **Tailscale-Adresse** wie `http://100.x.x.x:8420`, dann klappt es im WLAN *und* unterwegs automatisch!) und den **Verbindungs-Token** (findest du am PC in LocalCloud unten links unter **„WLAN & Tailscale“**) ein.
   - Tippe auf **„Verbinden“**.
3. **Fertig!** Dein Android-Tablet erscheint jetzt links in der LocalCloud-Seitenleiste mit grünem **Online**-Punkt. Sobald dein PC ausgeschaltet wird, wartet die App leise im Hintergrund und verbindet sich automatisch wieder, sobald der PC an ist.
