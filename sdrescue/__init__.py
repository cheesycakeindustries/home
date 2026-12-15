"""SD-Rescue: stellt Fotos und Videos von formatierten Speicherkarten wieder her.

Arbeitsweise: "File Carving" - die Rohdaten der Karte werden Sektor fuer Sektor
nach bekannten Dateianfaengen (Signaturen) durchsucht. Das Dateisystem wird
dabei ignoriert, deshalb funktioniert es auch nach einem (Schnell-)Formatieren.
Die Quelle wird ausschliesslich lesend geoeffnet.
"""

__version__ = "0.1.0"
