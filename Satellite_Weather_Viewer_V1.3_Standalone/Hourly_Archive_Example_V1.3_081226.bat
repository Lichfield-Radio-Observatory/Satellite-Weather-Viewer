@echo off
rem Example: add the last 2 hours of Meteosat images over the UK to the archive, then exit.
rem Schedule with Windows Task Scheduler (e.g. every hour) for an unattended archive.
cd /d "%~dp0"
python Satellite_Weather_Viewer_V1.3_081226.py --archive-only --source "EUMETSAT EUMETView - Meteosat (WMS)" --layers msg_fes:ir108,mtg_fd:rgb_geocolour --region "UK & Ireland" --width 1280 --hours 2 --step 15 --archive D:\Satellite_Weather_Archive
