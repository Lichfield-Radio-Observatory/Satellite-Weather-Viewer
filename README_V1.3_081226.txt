Satellite Weather Viewer V1.3  (081226)  -  BETA
Andrew Thornett - astronomy.me.uk

Weather-satellite images (NASA GIBS, EUMETSAT Meteosat, NOAA GOES) with all options:
source, layer, area, size, time, animation, enhancement, palettes, colour key, overlays,
home marker, saving, animated GIF, automatic refresh and an offline archive.

NEW IN V1.3: an Info button opening the Satellite & Product Guide (Manuals\Satellite_Guide_V1.3_081226.html):
what each satellite and picture type shows, how to read the colours, real example images explained, and
links to the official guides. Layer list updated: NASA Terra ended 1 Dec 2026 and Suomi NPP 1 Nov 2026,
so the default layer is now NOAA-21 VIIRS true colour; NOAA-20/21, GOES Air Mass and half-hourly IMERG added.

NEW IN V1.2: a colour key beside every image showing what the colours mean (official NASA
legend, RGB product key, or a colour bar of the palette in use), a Blue/Red colour balance
slider, palette start/end brightness, reverse, two new palettes (Blue-White-Red, Blue-Red),
a new Colour Key block, and a fix to the IR enhancement palette.

Satellite_Weather_Viewer_V1.3_GRC\
    Satellite_Weather_Viewer_V1.3_081226.grc
    Complete viewer in one block:  Refresh Timer ==> Viewer ==> Tag Debug
Satellite_Weather_Viewer_V1.3_GRC_blocks\
    Satellite_Weather_Viewer_V1.3_081226_blocks.grc
    9 blocks: Source ==> Region ==> Size ==> Time ==> Fetcher ==> Archiver ==> Enhancer ==> Annotator ==> Display
Satellite_Weather_Viewer_V1.3_GRC_small_blocks\
    Satellite_Weather_Viewer_V1.3_081226_small_blocks.grc
    22 small blocks, one job each, from Refresh Timer to Image Display
Satellite_Weather_Viewer_V1.3_Standalone\
    Satellite_Weather_Viewer_V1.3_081226.py (+ Run, Build_EXE and archive .bat files)
    No GNU Radio needed. Builds offline archives; command-line archive mode.
Manuals\
    One Word manual (and HTML copy) per version - also built into each program (Help / Manual).

Needs Python 3.8+ with pillow and pyqt5 (included in radioconda), GNU Radio 3.9/3.10 for the GRC versions.
Suggested location: D:\Satellite Weather Viewer by A Thornett   Archive: D:\Satellite_Weather_Archive

DISCLAIMER - BETA SOFTWARE
This is amateur-produced software and is permanently in BETA. It is provided as it is, with no
guarantees of any kind, including no guarantee of accuracy or of security. The author accepts no
liability for any loss or damage arising from its use. Use it entirely at your own risk.
Please report any problems to contact@astronomy.me.uk so they can be fixed.
