# Satellite Weather Viewer V1.3 (081226) - BETA

**Andrew Thornett - Lichfield Radio Observatory - [astronomy.me.uk](https://astronomy.me.uk)**

Downloads and displays weather-satellite images from NASA GIBS, EUMETSAT Meteosat and NOAA GOES, with all their options: source, layer, area, size, time, animation, enhancement, palettes, colour key, overlays, home marker, saving, animated GIF, automatic refresh and an offline archive.

No account, password or API key is needed: every source used is an open public service.

## What is in this repository

| Folder | Contents |
| --- | --- |
| `Satellite_Weather_Viewer_V1.3_GRC` | GNU Radio version. Complete viewer in one block: Refresh Timer ==> Viewer ==> Tag Debug |
| `Satellite_Weather_Viewer_V1.3_GRC_blocks` | GNU Radio blocks version. 9 blocks: Source ==> Region ==> Size ==> Time ==> Fetcher ==> Archiver ==> Enhancer ==> Annotator ==> Display |
| `Satellite_Weather_Viewer_V1.3_GRC_small_blocks` | GNU Radio small blocks version. 22 small blocks, one job each, from Refresh Timer to Image Display |
| `Satellite_Weather_Viewer_V1.3_Standalone` | Stand-alone Python program (no GNU Radio needed) with Run, Build_EXE and hourly archive `.bat` files. Builds offline archives and has a command-line archive mode |
| `Manuals` | One Word manual (and HTML copy) per version, plus the Satellite & Product Guide. The manuals are also built into each program (Help / Manual) |

All Python is embedded in the `.grc` files, so each GNU Radio version is a single file.

## Requirements

- Python 3.8 or later with `pillow` and `pyqt5` (both included in radioconda)
- GNU Radio 3.9 or 3.10 for the GRC versions
- An internet connection, except in OFFLINE (archive) mode

## Quick start

**Stand-alone:** double-click `Run_Satellite_Weather_Viewer_V1.3_081226.bat` in the Standalone folder, or run `python Satellite_Weather_Viewer_V1.3_081226.py`.

**GNU Radio:** open one of the `.grc` files in GNU Radio Companion and press Run.

The home marker defaults to Greenwich (51.48, 0.0). Set your own latitude, longitude and place name in the Location tab, or in the `home_lat` and `home_lon` variables of the GRC versions.

## New in V1.3

- An Info button opening the Satellite & Product Guide (`Manuals/Satellite_Guide_V1.3_081226.html`): what each satellite and picture type shows, how to read the colours, real example images explained, and links to the official guides.
- Layer list updated: NASA Terra ended 1 Dec 2026 and Suomi NPP 1 Nov 2026, so the default layer is now NOAA-21 VIIRS true colour. NOAA-20/21, GOES Air Mass and half-hourly IMERG added.

## Disclaimer - BETA software

This is amateur-produced software and is permanently in BETA. It is provided as it is, with no guarantees of any kind, including no guarantee of accuracy or of security. The author accepts no liability for any loss or damage arising from its use. Use it entirely at your own risk. Do not use it for safety-critical decisions.

## Licence

Released under the GNU Affero General Public License v3.0. See [LICENSE](LICENSE).

Satellite imagery remains the property of its providers (NASA GIBS, EUMETSAT, NOAA, NASA / JAXA GPM IMERG) and is subject to their terms of use.

## Contact

Please report any problems, so they can be fixed, to **contact@astronomy.me.uk**
