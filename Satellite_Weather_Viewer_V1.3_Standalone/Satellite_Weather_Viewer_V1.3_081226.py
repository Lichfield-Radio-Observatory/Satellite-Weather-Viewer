#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ======================================================================
#  Satellite Weather Viewer V1.3  (081226)
#  Andrew Thornett - astronomy.me.uk
#  Downloads weather-satellite images (NASA GIBS, EUMETSAT EUMETView,
#  NOAA STAR GOES) with all options, animation, enhancement, overlays and
#  an offline archive.
#  This ONE file is both the stand-alone program (python <this file>)
#  and the GNU Radio Embedded Python Block (class blk).
#  Needs: Python 3.8+, pillow, pyqt5  (radioconda already has them)
# ======================================================================
# ======================================================================
#  Satellite Weather Viewer 081226  -  core engine
#  Andrew Thornett  -  astronomy.me.uk
#  Pure Python (urllib + Pillow).  No GNU Radio or Qt needed here.
# ======================================================================
import os, io, re, sys, json, math, time, glob, zipfile, threading
import datetime as _dt
import urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as _ET

try:
    from PIL import Image, ImageEnhance, ImageOps, ImageDraw, ImageFont
    HAVE_PIL = True
except Exception:                                  # pragma: no cover
    HAVE_PIL = False

APP_NAME = "Satellite Weather Viewer"
APP_DATE = "081226"
APP_VERSION = "V1.3"
APP_TITLE = APP_NAME + " " + APP_VERSION + " " + APP_DATE + " (BETA)"
APP_DISCLAIMER = ("BETA SOFTWARE - amateur-produced and permanently in BETA. Provided as it is, with no "
                  "guarantees of any kind, including no guarantee of accuracy or of security. The author "
                  "accepts no liability for any loss or damage arising from its use. Use it entirely at your "
                  "own risk. Please report any problems to contact@astronomy.me.uk.")
USER_AGENT = "SatelliteWeatherViewer/1.3 (amateur weather viewer)"

UTC = _dt.timezone.utc


def utcnow():
    return _dt.datetime.now(UTC).replace(microsecond=0)


def default_archive_dir():
    """D:\\ drive on Windows if present, otherwise the home folder."""
    if os.name == "nt" and os.path.isdir("D:\\"):
        return "D:\\Satellite_Weather_Archive"
    return os.path.join(os.path.expanduser("~"), "Satellite_Weather_Archive")


# ----------------------------------------------------------------------
#  Catalogue of sources, layers, regions
# ----------------------------------------------------------------------
GIBS_WMS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
EUMETVIEW_WMS = "https://view.eumetsat.int/geoserver/wms"
GOES_CDN = "https://cdn.star.nesdis.noaa.gov"

# layer tuple: (layer name, description, cadence minutes (0 = daily), latency minutes)
GIBS_LAYERS = [
    ("VIIRS_NOAA21_CorrectedReflectance_TrueColor", "NOAA-21 VIIRS true colour (daily, NOAA primary)", 0, 0),
    ("VIIRS_NOAA20_CorrectedReflectance_TrueColor", "NOAA-20 VIIRS true colour (daily)", 0, 0),
    ("MODIS_Aqua_CorrectedReflectance_TrueColor", "Aqua MODIS true colour (daily; orbit drifting, ends ~2027)", 0, 0),
    ("VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1", "NOAA-21 VIIRS false colour M11-I2-I1 (snow/ice cyan)", 0, 0),
    ("VIIRS_NOAA20_CorrectedReflectance_BandsM11-I2-I1", "NOAA-20 VIIRS false colour M11-I2-I1 (snow/ice cyan)", 0, 0),
    ("MODIS_Aqua_CorrectedReflectance_Bands721", "Aqua MODIS false colour 7-2-1 (snow/ice/burn scars)", 0, 0),
    ("VIIRS_NOAA21_DayNightBand", "NOAA-21 VIIRS Day/Night band (night cloud & city lights)", 0, 0),
    ("VIIRS_NOAA20_DayNightBand", "NOAA-20 VIIRS Day/Night band (night cloud & city lights)", 0, 0),
    ("GOES-East_ABI_GeoColor", "GOES-East ABI GeoColor (latest image only)", 10, 40),
    ("GOES-East_ABI_Band2_Red_Visible_1km", "GOES-East ABI band 2 visible (10 min)", 10, 40),
    ("GOES-East_ABI_Band13_Clean_Infrared", "GOES-East ABI band 13 clean IR (10 min)", 10, 40),
    ("GOES-East_ABI_Air_Mass", "GOES-East ABI Air Mass RGB (10 min)", 10, 40),
    ("GOES-West_ABI_GeoColor", "GOES-West ABI GeoColor (latest image only)", 10, 40),
    ("GOES-West_ABI_Band13_Clean_Infrared", "GOES-West ABI band 13 clean IR (10 min)", 10, 40),
    ("GOES-West_ABI_Air_Mass", "GOES-West ABI Air Mass RGB (10 min)", 10, 40),
    ("Himawari_AHI_Band3_Red_Visible_1km", "Himawari AHI band 3 visible (10 min)", 10, 40),
    ("Himawari_AHI_Band13_Clean_Infrared", "Himawari AHI band 13 clean IR (10 min)", 10, 40),
    ("IMERG_Precipitation_Rate_30min", "GPM IMERG rain/snow rate (half-hourly, ~7 h delay)", 30, 420),
    ("IMERG_Precipitation_Rate", "GPM IMERG rain/snow rate (daily view)", 0, 0),
    ("MODIS_Terra_CorrectedReflectance_TrueColor", "Terra MODIS true colour - ENDED 1 Dec 2026 (archive 2000-2026)", 0, 0),
    ("MODIS_Terra_CorrectedReflectance_Bands721", "Terra MODIS false colour 7-2-1 - ENDED 1 Dec 2026 (archive)", 0, 0),
    ("MODIS_Terra_CorrectedReflectance_Bands367", "Terra MODIS false colour 3-6-7 - ENDED 1 Dec 2026 (archive)", 0, 0),
    ("VIIRS_SNPP_CorrectedReflectance_TrueColor", "Suomi-NPP VIIRS true colour - ENDED Nov 2026 (archive)", 0, 0),
    ("VIIRS_SNPP_CorrectedReflectance_BandsM11-I2-I1", "Suomi-NPP VIIRS false colour - ENDED Nov 2026 (archive)", 0, 0),
    ("VIIRS_SNPP_DayNightBand_ENCC", "Suomi-NPP VIIRS Day/Night band - ENDED Nov 2026 (archive)", 0, 0),
]
GIBS_OVERLAYS = ["Coastlines_15m", "Reference_Features_15m", "Reference_Labels_15m"]

EUMETVIEW_LAYERS = [
    ("mtg_fd:rgb_geocolour", "Meteosat-12 (MTG) FCI GeoColour RGB (10 min)", 10, 30),
    ("mtg_fd:rgb_truecolour", "Meteosat-12 (MTG) FCI true colour RGB (10 min)", 10, 30),
    ("mtg_fd:ir105_hrfi", "Meteosat-12 (MTG) FCI IR 10.5 um (10 min)", 10, 30),
    ("mtg_fd:vis06_hrfi", "Meteosat-12 (MTG) FCI visible 0.6 um (10 min)", 10, 30),
    ("msg_fes:ir108", "Meteosat 0 deg (MSG) SEVIRI IR 10.8 um (15 min)", 15, 30),
    ("msg_fes:vis006", "Meteosat 0 deg (MSG) SEVIRI visible 0.6 um (15 min)", 15, 30),
    ("msg_fes:wv062", "Meteosat 0 deg (MSG) SEVIRI water vapour 6.2 um (15 min)", 15, 30),
    ("msg_fes:rgb_airmass", "Meteosat 0 deg (MSG) Airmass RGB (15 min)", 15, 30),
    ("msg_fes:rgb_dust", "Meteosat 0 deg (MSG) Dust RGB (15 min)", 15, 30),
    ("msg_fes:rgb_naturalenhncd", "Meteosat 0 deg (MSG) Natural colour enhanced RGB (15 min)", 15, 30),
    ("msg_iodc:ir108", "Meteosat Indian Ocean (IODC) IR 10.8 um (15 min)", 15, 30),
    ("mumi:wideareacoverage_rgb_natural", "Multi-mission worldwide natural colour (hourly)", 60, 60),
]

# NOAA STAR GOES CDN  (geostationary images, not lat/lon georeferenced)
GOES_SATS = {
    "GOES-19 (GOES-East, 75.2 W)": ("GOES19", -75.2),
    "GOES-18 (GOES-West, 137.0 W)": ("GOES18", -137.0),
}
GOES_COVERAGES = ["FD", "CONUS", "SECTOR"]
GOES_SECTORS = {
    "GOES19": ["eus", "ne", "se", "cgl", "umv", "smv", "sp", "sr", "pr", "car",
               "gm", "can", "mex", "cam", "taw", "nsa", "ssa", "eep"],
    "GOES18": ["wus", "pnw", "psw", "np", "nr", "sr", "ak", "cak", "sea",
               "hi", "tpw", "tsp", "eep"],
}
GOES_PRODUCTS = ["GEOCOLOR", "AirMass", "Sandwich", "DayCloudPhase", "NightMicrophysics",
                 "DayNightCloudMicroCombo", "FireTemperature", "Dust"] + \
                ["%02d" % b for b in range(1, 17)]
GOES_SIZES = {
    "FD": ["339x339", "678x678", "1808x1808", "5424x5424", "10848x10848"],
    "CONUS": ["416x250", "625x375", "1250x750", "2500x1500", "5000x3000", "10000x6000"],
    "SECTOR": ["300x300", "600x600", "1200x1200", "2400x2400"],
}

SOURCE_GIBS = "NASA GIBS - worldwide (WMS)"
SOURCE_EUM = "EUMETSAT EUMETView - Meteosat (WMS)"
SOURCE_GOES = "NOAA STAR - GOES images (CDN)"
SOURCE_CUSTOM = "Custom WMS server"
SOURCES = [SOURCE_GIBS, SOURCE_EUM, SOURCE_GOES, SOURCE_CUSTOM]

SOURCE_INFO = {
    SOURCE_GIBS: {"kind": "wms", "url": GIBS_WMS, "version": "1.3.0", "layers": GIBS_LAYERS, "short": "GIBS"},
    SOURCE_EUM: {"kind": "wms", "url": EUMETVIEW_WMS, "version": "1.3.0", "layers": EUMETVIEW_LAYERS, "short": "EUMETSAT"},
    SOURCE_GOES: {"kind": "goes", "url": GOES_CDN, "layers": [], "short": "GOES"},
    SOURCE_CUSTOM: {"kind": "wms", "url": "", "version": "1.3.0", "layers": [], "short": "CUSTOM"},
}

# (min lat, min lon, max lat, max lon)
REGIONS = {
    "UK & Ireland": (49.5, -11.5, 61.0, 2.5),
    "English Midlands": (51.6, -3.6, 53.9, 0.2),
    "British Isles & North Sea": (47.0, -16.0, 62.0, 10.0),
    "Western Europe": (40.0, -15.0, 60.0, 15.0),
    "Europe": (34.0, -25.0, 72.0, 45.0),
    "North Atlantic": (30.0, -60.0, 70.0, 10.0),
    "Scandinavia": (54.0, 0.0, 72.0, 32.0),
    "Mediterranean": (29.0, -10.0, 47.0, 37.0),
    "Iceland": (62.5, -25.5, 67.0, -12.5),
    "Africa": (-36.0, -20.0, 38.0, 53.0),
    "Middle East": (12.0, 25.0, 42.0, 63.0),
    "India": (5.0, 66.0, 36.0, 98.0),
    "East Asia": (15.0, 95.0, 55.0, 150.0),
    "Japan": (29.0, 127.0, 46.5, 147.0),
    "Australia": (-45.0, 110.0, -9.0, 156.0),
    "New Zealand": (-48.0, 165.0, -33.0, 179.5),
    "North America": (15.0, -135.0, 62.0, -52.0),
    "USA (CONUS)": (24.0, -126.0, 50.0, -66.0),
    "Gulf of Mexico & Caribbean": (8.0, -100.0, 32.0, -58.0),
    "South America": (-56.0, -84.0, 13.0, -33.0),
    "Arctic": (60.0, -180.0, 90.0, 180.0),
    "Antarctic": (-90.0, -180.0, -60.0, 180.0),
    "Whole world": (-90.0, -180.0, 90.0, 180.0),
}
DEFAULT_REGION = "UK & Ireland"

SIZE_PRESETS = ["512x512", "800x600", "1024x768", "1280x960", "1600x1200",
                "1920x1080", "2048x2048", "2560x1440", "3840x2160", "4096x4096"]

PALETTES = ["None", "Greyscale", "Invert (IR clouds white)", "IR enhancement (cold tops coloured)",
            "Rainbow", "Blue-White-Red (diverging)", "Blue-Red", "Viridis", "Inferno", "Ice", "Sepia"]
KEY_POSITIONS = ["Right margin", "Bottom margin", "Top-right overlay"]


def layer_list(source):
    return list(SOURCE_INFO.get(source, {}).get("layers", []))


def layer_info(source, layer):
    for t in layer_list(source):
        if t[0] == layer:
            return t
    return (layer, layer, 0, 0)


# ----------------------------------------------------------------------
#  HTTP with in-memory cache
# ----------------------------------------------------------------------
_cache = {}
_cache_order = []
_cache_lock = threading.Lock()
CACHE_MAX = 80


def http_get(url, timeout=90, use_cache=True):
    if use_cache:
        with _cache_lock:
            if url in _cache:
                return _cache[url]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
        ctype = r.headers.get("Content-Type", "")
    if "xml" in ctype and b"ServiceException" in data[:4000]:
        msg = re.sub(rb"<[^>]+>", b" ", data).decode("utf-8", "ignore")
        raise RuntimeError("Server error: " + " ".join(msg.split())[:400])
    if use_cache:
        with _cache_lock:
            _cache[url] = data
            _cache_order.append(url)
            while len(_cache_order) > CACHE_MAX:
                _cache.pop(_cache_order.pop(0), None)
    return data


def clear_cache():
    with _cache_lock:
        _cache.clear()
        del _cache_order[:]


# ----------------------------------------------------------------------
#  Time helpers
# ----------------------------------------------------------------------
def floor_time(t, minutes):
    if minutes <= 0:
        return t.replace(hour=0, minute=0, second=0, microsecond=0)
    m = (t.hour * 60 + t.minute) // minutes * minutes
    return t.replace(hour=m // 60, minute=m % 60, second=0, microsecond=0)


def latest_time(cadence, latency):
    if cadence <= 0:
        # daily products: yesterday is normally complete
        return floor_time(utcnow() - _dt.timedelta(days=1), 0)
    return floor_time(utcnow() - _dt.timedelta(minutes=latency), cadence)


def time_series(end_time, frames, step_minutes, cadence):
    """List of datetimes (oldest first) ending at end_time."""
    frames = max(1, int(frames))
    if cadence <= 0:
        step = _dt.timedelta(days=max(1, int(round(step_minutes / 1440.0))))
    else:
        step = _dt.timedelta(minutes=max(cadence, int(step_minutes)))
    return [end_time - step * i for i in range(frames - 1, -1, -1)]


def parse_time(text):
    """Accept 'YYYY-MM-DD', 'YYYY-MM-DD HH:MM', 'YYYY-MM-DDTHH:MM:SSZ'."""
    text = text.strip().replace("T", " ").rstrip("Z")
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(text, f).replace(tzinfo=UTC)
        except ValueError:
            pass
    raise ValueError("Time must look like 2026-11-24 or 2026-11-24 12:30")


def wms_time(t, cadence):
    if cadence <= 0:
        return t.strftime("%Y-%m-%d")
    return t.strftime("%Y-%m-%dT%H:%M:00Z")


# ----------------------------------------------------------------------
#  Geometry / georeferencing
# ----------------------------------------------------------------------
def region_from_centre(lat, lon, span_lat, span_lon):
    return (max(-90.0, lat - span_lat / 2.0), max(-180.0, lon - span_lon / 2.0),
            min(90.0, lat + span_lat / 2.0), min(180.0, lon + span_lon / 2.0))


def auto_height(bbox, width):
    la0, lo0, la1, lo1 = bbox
    dlat = max(0.01, la1 - la0)
    dlon = max(0.01, lo1 - lo0)
    return max(16, int(round(width * dlat / dlon)))


_R_EQ, _R_POL, _H = 6378137.0, 6356752.31414, 42164160.0
_ABI_HALF = 0.151872      # half-angle of ABI full disk in radians


def geos_latlon_to_scan(lat, lon, sat_lon):
    phi = math.radians(lat)
    lam = math.radians(lon - sat_lon)
    e2 = 0.0066943800699785
    phic = math.atan((_R_POL ** 2 / _R_EQ ** 2) * math.tan(phi))
    rc = _R_POL / math.sqrt(1.0 - e2 * math.cos(phic) ** 2)
    sx = _H - rc * math.cos(phic) * math.cos(lam)
    sy = -rc * math.cos(phic) * math.sin(lam)
    sz = rc * math.sin(phic)
    if _H * (_H - sx) < sy * sy + (_R_EQ ** 2 / _R_POL ** 2) * sz * sz:
        return None                                    # behind the Earth
    x = math.asin(-sy / math.sqrt(sx * sx + sy * sy + sz * sz))
    y = math.atan(sz / sx)
    return x, y


def latlon_to_px(lat, lon, georef, w, h):
    """georef: {'type':'latlon','bbox':(...)} or {'type':'geos','sat_lon':..} or None."""
    if not georef:
        return None
    if georef.get("type") == "latlon":
        la0, lo0, la1, lo1 = georef["bbox"]
        if not (la0 <= lat <= la1 and lo0 <= lon <= lo1):
            return None
        return ((lon - lo0) / (lo1 - lo0) * w, (la1 - lat) / (la1 - la0) * h)
    if georef.get("type") == "geos":
        s = geos_latlon_to_scan(lat, lon, georef["sat_lon"])
        if s is None:
            return None
        x, y = s
        return ((x + _ABI_HALF) / (2 * _ABI_HALF) * w, (_ABI_HALF - y) / (2 * _ABI_HALF) * h)
    return None


def px_to_latlon(px, py, georef, w, h):
    if not georef or georef.get("type") != "latlon" or w <= 0 or h <= 0:
        return None
    la0, lo0, la1, lo1 = georef["bbox"]
    return (la1 - py / float(h) * (la1 - la0), lo0 + px / float(w) * (lo1 - lo0))


# ----------------------------------------------------------------------
#  Request building
# ----------------------------------------------------------------------
def wms_getmap_url(base, layers, bbox, width, height, time_str=None, fmt="image/png",
                   version="1.3.0", transparent=False, styles=""):
    la0, lo0, la1, lo1 = bbox
    q = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": version,
         "LAYERS": layers, "STYLES": styles, "FORMAT": fmt,
         "WIDTH": str(int(width)), "HEIGHT": str(int(height))}
    if version == "1.3.0":
        q["CRS"] = "EPSG:4326"
        q["BBOX"] = "%.5f,%.5f,%.5f,%.5f" % (la0, lo0, la1, lo1)
    else:
        q["SRS"] = "EPSG:4326"
        q["BBOX"] = "%.5f,%.5f,%.5f,%.5f" % (lo0, la0, lo1, la1)
    if transparent:
        q["TRANSPARENT"] = "TRUE"
    if time_str:
        q["TIME"] = time_str
    sep = "&" if "?" in base else "?"
    return base + sep + urllib.parse.urlencode(q, safe=":,/")


def goes_dir_url(sat, coverage, sector, product):
    if coverage == "SECTOR":
        return "%s/%s/ABI/SECTOR/%s/%s/" % (GOES_CDN, sat, sector, product)
    return "%s/%s/ABI/%s/%s/" % (GOES_CDN, sat, coverage, product)


def goes_latest_url(sat, coverage, sector, product, size):
    return goes_dir_url(sat, coverage, sector, product) + "%s.jpg" % size


def goes_list_times(sat, coverage, sector, product, size):
    """Parse the CDN directory listing -> [(datetime, url)], oldest first."""
    d = goes_dir_url(sat, coverage, sector, product)
    html = http_get(d, use_cache=False).decode("utf-8", "ignore")
    pat = re.compile(r'href="(\d{11})_(%s-ABI-[^"]*?-%s)\.jpg"' % (sat, re.escape(size)))
    out = {}
    for stamp, rest in pat.findall(html):
        try:
            t = _dt.datetime.strptime(stamp, "%Y%j%H%M").replace(tzinfo=UTC)
        except ValueError:
            continue
        out[t] = d + stamp + "_" + rest + ".jpg"
    return sorted(out.items())


def goes_list_sizes(sat, coverage, sector, product):
    d = goes_dir_url(sat, coverage, sector, product)
    html = http_get(d, use_cache=False).decode("utf-8", "ignore")
    return sorted(set(re.findall(r'href="(\d+x\d+)\.jpg"', html)),
                  key=lambda s: int(s.split("x")[0]))


def list_subdirs(url):
    html = http_get(url, use_cache=False).decode("utf-8", "ignore")
    return sorted(set(re.findall(r'href="([A-Za-z0-9_\-]+)/"', html)))


def wms_capabilities(base, version="1.3.0"):
    """Return list of (name, title, default_time, time_extent)."""
    sep = "&" if "?" in base else "?"
    url = base + sep + "SERVICE=WMS&REQUEST=GetCapabilities&VERSION=" + version
    data = http_get(url, timeout=180, use_cache=False)
    root = _ET.fromstring(data)
    out = []
    for el in root.iter():
        if not el.tag.endswith("Layer"):
            continue
        name = title = dflt = extent = legend = ""
        for ch in el:
            tag = ch.tag.split("}")[-1]
            if tag == "Name":
                name = (ch.text or "").strip()
            elif tag == "Title":
                title = (ch.text or "").strip()
            elif tag in ("Dimension", "Extent") and ch.get("name", "").lower() == "time":
                dflt = ch.get("default", "") or dflt
                if (ch.text or "").strip():
                    extent = ch.text.strip()
            elif tag == "Style":
                for lu in ch:
                    if lu.tag.split("}")[-1] == "LegendURL":
                        for o in lu:
                            href = o.get("{http://www.w3.org/1999/xlink}href", "")
                            if href.endswith(".png") and "legend" in href.lower():
                                legend = href
        if name:
            out.append((name, title, dflt, extent[:300]))
            if legend and name not in LEGEND_URLS:
                LEGEND_URLS[name] = legend
    return out


def cadence_from_extent(extent):
    """Guess cadence (minutes, 0 = daily) from a WMS time extent like a/b/PT10M."""
    m = re.search(r"/P(T?)(\d+)([DHMS])", extent or "")
    if not m:
        return 0
    t, n, u = m.group(1), int(m.group(2)), m.group(3)
    if not t:
        return 0                 # P1D, P1M (month) ... treat as daily
    return {"H": 60 * n, "M": n, "S": max(1, n // 60), "D": 0}[u]


# ----------------------------------------------------------------------
#  A "request" fully describes one image
# ----------------------------------------------------------------------
def make_request(**kw):
    r = {"source": SOURCE_GIBS, "layer": GIBS_LAYERS[0][0], "region": DEFAULT_REGION,
         "bbox": REGIONS[DEFAULT_REGION], "width": 1024, "height": 0,
         "time": None, "cadence": 0, "latency": 0, "format": "image/jpeg",
         "wms_url": "", "wms_version": "1.3.0",
         "coastlines": True, "borders": False, "labels": False,
         "goes_sat": "GOES19", "goes_sat_lon": -75.2, "goes_coverage": "FD",
         "goes_sector": "eus", "goes_product": "GEOCOLOR", "goes_size": "1808x1808",
         "goes_url": None}
    r.update(kw)
    r["bbox"] = tuple(r["bbox"])
    if not r["height"]:
        r["height"] = auto_height(r["bbox"], r["width"])
    return r


def request_url(req):
    info = SOURCE_INFO.get(req["source"], SOURCE_INFO[SOURCE_CUSTOM])
    if info["kind"] == "goes":
        return req.get("goes_url") or goes_latest_url(req["goes_sat"], req["goes_coverage"],
                                                      req["goes_sector"], req["goes_product"],
                                                      req["goes_size"])
    base = req.get("wms_url") or info["url"]
    t = req.get("time")
    tstr = wms_time(t, req.get("cadence", 0)) if t else None
    return wms_getmap_url(base, req["layer"], req["bbox"], req["width"], req["height"],
                          tstr, req.get("format", "image/jpeg"),
                          req.get("wms_version") or info.get("version", "1.3.0"))


def fetch(req):
    """Download one image. Returns (PIL.Image RGBA, meta dict)."""
    data, url = fetch_bytes(req)
    img, meta = decode_image(data, req, url)
    img = add_overlays(img, req, meta)
    return img, meta


def fetch_bytes(req):
    """Step 1: download the raw image file. Returns (bytes, url)."""
    info = SOURCE_INFO.get(req["source"], SOURCE_INFO[SOURCE_CUSTOM])
    if info["kind"] == "wms" and not (req.get("wms_url") or info["url"]):
        raise RuntimeError("No WMS server URL given")
    url = req.get("url") or request_url(req)
    return http_get(url), url


def decode_image(data, req, url=""):
    """Step 2: decode the file and describe it (time, georeferencing). Returns (img, meta)."""
    if not HAVE_PIL:
        raise RuntimeError("Pillow (PIL) is not installed - run: pip install pillow")
    info = SOURCE_INFO.get(req["source"], SOURCE_INFO[SOURCE_CUSTOM])
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    meta = {"source": req["source"], "layer": req["layer"], "region": req.get("region", ""),
            "fetched_utc": utcnow().isoformat(), "url": url}
    if info["kind"] == "goes":
        t = req.get("time")
        m = re.search(r"/(\d{11})_", url)
        if m:
            t = _dt.datetime.strptime(m.group(1), "%Y%j%H%M").replace(tzinfo=UTC)
        where = req["goes_coverage"] if req["goes_coverage"] != "SECTOR" else req["goes_sector"]
        meta.update({"url": url, "layer": "%s_%s_%s" % (req["goes_sat"], where, req["goes_product"]),
                     "region": where,
                     "time_utc": t.isoformat() if t else utcnow().isoformat(),
                     "georef": {"type": "geos", "sat_lon": req["goes_sat_lon"]}
                     if req["goes_coverage"] == "FD" else None,
                     "width": img.size[0], "height": img.size[1]})
        return img, meta

    t = req.get("time")
    meta.update({"url": url, "time_utc": t.isoformat() if t else utcnow().isoformat(),
                 "time_is_default": not bool(t),
                 "georef": {"type": "latlon", "bbox": list(req["bbox"])},
                 "width": img.size[0], "height": img.size[1]})
    return img, meta


def add_overlays(img, req, meta):
    """Step 3: lay NASA GIBS coastlines / borders / labels over a lat/lon image."""
    if not meta.get("georef") or meta["georef"].get("type") != "latlon":
        return img
    ov = []
    if req.get("coastlines"):
        ov.append("Coastlines_15m")
    if req.get("borders"):
        ov.append("Reference_Features_15m")
    if req.get("labels"):
        ov.append("Reference_Labels_15m")
    for layer in ov:            # GIBS reference overlays work over any EPSG:4326 image
        try:
            ourl = wms_getmap_url(GIBS_WMS, layer, meta["georef"]["bbox"], img.size[0], img.size[1],
                                  None, "image/png", "1.3.0", transparent=True)
            o = Image.open(io.BytesIO(http_get(ourl))).convert("RGBA")
            if o.size != img.size:
                o = o.resize(img.size)
            img = Image.alpha_composite(img, o)
        except Exception as e:
            meta.setdefault("warnings", []).append("%s: %s" % (layer, e))
    return img


# ----------------------------------------------------------------------
#  Image processing and annotation
# ----------------------------------------------------------------------
def _hsv(h, s, v):
    import colorsys
    return tuple(int(255 * x) for x in colorsys.hsv_to_rgb(h, s, v))


def _lut_palette(name):
    lut = []
    cmap = None
    if name in ("Viridis", "Inferno"):
        try:
            import matplotlib
            cmap = matplotlib.colormaps[name.lower()]
        except Exception:
            cmap = None
    for i in range(256):
        f = i / 255.0
        if name.startswith("IR enhancement"):
            if f < 0.55:
                g = int(f / 0.55 * 200)
                c = (g, g, g)
            else:
                stops = [(0.55, (0, 120, 255)), (0.68, (0, 220, 0)), (0.78, (255, 255, 0)),
                         (0.87, (255, 120, 0)), (0.94, (255, 0, 0)), (1.0, (255, 255, 255))]
                c = stops[-1][1]
                for (a, ca), (b, cb) in zip(stops, stops[1:]):
                    if a <= f <= b:
                        k = (f - a) / (b - a)
                        c = tuple(int(ca[j] + (cb[j] - ca[j]) * k) for j in range(3))
                        break
        elif name == "Rainbow":
            c = _hsv((1 - f) * 0.75, 1, 1)
        elif name.startswith("Blue-White-Red"):
            if f < 0.5:
                k = f / 0.5
                c = (int(30 + 225 * k), int(60 + 195 * k), 255)
            else:
                k = (f - 0.5) / 0.5
                c = (255, int(255 - 225 * k), int(255 - 225 * k))
        elif name == "Blue-Red":
            c = (int(255 * f), int(40 * (1 - abs(2 * f - 1))), int(255 * (1 - f)))
        elif name == "Ice":
            c = (int(255 * f ** 2), int(255 * f ** 1.2), int(120 + 135 * f))
        elif name == "Sepia":
            c = (min(255, int(f * 255 * 1.07)), int(f * 255 * 0.86), int(f * 255 * 0.67))
        elif cmap is not None:
            c = tuple(int(255 * v) for v in cmap(f)[:3])
        elif name in ("Viridis", "Inferno"):
            c = _hsv((1 - f) * 0.7, 0.8, 0.3 + 0.7 * f)
        else:
            c = (i, i, i)
        lut.append(c)
    return lut


def palette_lut(palette, low=0, high=255, balance=0, reverse=False):
    """256 RGB colours: the colour given to each grey level 0..255 by this palette and
    colour distribution.  low/high = grey levels at the start (blue end) and end (red end)
    of the palette; balance -100..+100 pushes the colours towards the start (blue) or
    end (red); reverse swaps the ends."""
    if not palette or palette == "None":
        palette = "Greyscale"
    inv = palette.startswith("Invert")
    if palette == "Greyscale" or palette.startswith("Invert"):
        base = [(i, i, i) for i in range(256)]
    else:
        base = _lut_palette(palette)
    low, high = float(low), float(high)
    if high <= low:
        high = low + 1.0
    k = 2.0 ** (-float(balance) / 50.0)          # +100 -> 0.25 (more red), -100 -> 4 (more blue)
    out = []
    for g in range(256):
        t = min(1.0, max(0.0, (g - low) / (high - low)))
        t = t ** k
        if reverse:
            t = 1.0 - t
        if inv:
            t = 1.0 - t
        out.append(base[int(round(t * 255))])
    return out


def enhance(img, brightness=1.0, contrast=1.0, saturation=1.0, sharpness=1.0, gamma=1.0,
            palette="None", autocontrast=False, equalise=False,
            palette_low=0, palette_high=255, palette_balance=0, palette_reverse=False):
    if not HAVE_PIL:
        return img
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    im = img.convert("RGB")
    if autocontrast:
        im = ImageOps.autocontrast(im, cutoff=1)
    if equalise:
        im = ImageOps.equalize(im)
    if abs(gamma - 1.0) > 1e-3:
        g = 1.0 / gamma
        im = im.point([int(255 * ((i / 255.0) ** g)) for i in range(256)] * 3)
    if abs(brightness - 1) > 1e-3:
        im = ImageEnhance.Brightness(im).enhance(brightness)
    if abs(contrast - 1) > 1e-3:
        im = ImageEnhance.Contrast(im).enhance(contrast)
    if abs(saturation - 1) > 1e-3:
        im = ImageEnhance.Color(im).enhance(saturation)
    if abs(sharpness - 1) > 1e-3:
        im = ImageEnhance.Sharpness(im).enhance(sharpness)
    if palette and palette != "None":
        lut = palette_lut(palette, palette_low, palette_high, palette_balance, palette_reverse)
        p = im.convert("L").convert("P")
        p.putpalette([v for c in lut for v in c])
        im = p.convert("RGB")
    im = im.convert("RGBA")
    if alpha is not None:
        im.putalpha(alpha)
    return im


def _font(size):
    for f in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def _polyline(d, pts, colour):
    seg = []
    for p in list(pts) + [None]:
        if p is None or (seg and abs(p[0] - seg[-1][0]) + abs(p[1] - seg[-1][1]) > 200):
            if len(seg) > 1:
                d.line(seg, fill=colour, width=1)
            seg = [] if p is None else [p]
        else:
            seg.append(p)


def annotate(img, meta, graticule=0.0, home=None, home_name="Home", caption=True,
             grid_colour=(255, 255, 0, 150), marker_colour=(255, 40, 40, 255), extra_points=None):
    """graticule = spacing in degrees (0 = off); home = (lat, lon) or None."""
    if not HAVE_PIL:
        return img
    im = img.convert("RGBA")
    w, h = im.size
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    georef = meta.get("georef")
    fs = max(10, min(w, h) // 55)
    font = _font(fs)
    if graticule and graticule > 0 and georef:
        if georef["type"] == "latlon":
            la0, lo0, la1, lo1 = georef["bbox"]
            lat = math.ceil(la0 / graticule) * graticule
            while lat <= la1 + 1e-9:
                p = latlon_to_px(lat, lo0, georef, w, h)
                if p:
                    d.line([(0, p[1]), (w, p[1])], fill=grid_colour, width=1)
                    d.text((3, p[1] + 1), "%g\u00b0" % round(lat, 4), fill=grid_colour, font=font)
                lat += graticule
            lon = math.ceil(lo0 / graticule) * graticule
            while lon <= lo1 + 1e-9:
                p = latlon_to_px(la1, lon, georef, w, h)
                if p:
                    d.line([(p[0], 0), (p[0], h)], fill=grid_colour, width=1)
                    d.text((p[0] + 2, 2), "%g\u00b0" % round(lon, 4), fill=grid_colour, font=font)
                lon += graticule
        elif georef["type"] == "geos":
            g = max(5.0, graticule)
            lat = -90.0 + g
            while lat < 90.0:
                _polyline(d, [latlon_to_px(lat, lo / 2.0, georef, w, h) for lo in range(-360, 361)], grid_colour)
                lat += g
            lon = -180.0
            while lon < 180.0:
                _polyline(d, [latlon_to_px(la / 2.0, lon, georef, w, h) for la in range(-179, 180)], grid_colour)
                lon += g
    points = []
    if home:
        points.append((home[0], home[1], home_name))
    points.extend(extra_points or [])
    for lat, lon, name in points:
        p = latlon_to_px(lat, lon, georef, w, h)
        if p:
            r = max(4, fs // 3)
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], outline=marker_colour, width=2)
            d.line([(p[0] - 2 * r, p[1]), (p[0] + 2 * r, p[1])], fill=marker_colour, width=1)
            d.line([(p[0], p[1] - 2 * r), (p[0], p[1] + 2 * r)], fill=marker_colour, width=1)
            d.text((p[0] + r + 3, p[1] - fs), name, fill=marker_colour, font=font)
    if caption:
        text = "%s | %s | %s UTC" % (str(meta.get("source", "")).split(" - ")[0], meta.get("layer", ""),
                                     str(meta.get("time_utc", ""))[:16].replace("T", " "))
        tb = d.textbbox((0, 0), text, font=font)
        th = tb[3] - tb[1]
        d.rectangle([0, h - th - 10, tb[2] - tb[0] + 12, h], fill=(0, 0, 0, 160))
        d.text((5, h - th - 7), text, fill=(255, 255, 255, 255), font=font)
    return Image.alpha_composite(im, layer)


def save_gif(frames, path, ms_per_frame=500, loop=0):
    pal = [f.convert("RGB").convert("P", palette=Image.ADAPTIVE, colors=255) for f in frames]
    pal[0].save(path, save_all=True, append_images=pal[1:], duration=int(ms_per_frame),
                loop=loop, optimize=False)
    return path


# ----------------------------------------------------------------------
#  Offline archive
# ----------------------------------------------------------------------
def _safe(s):
    return re.sub(r"[^A-Za-z0-9_\-.]+", "_", str(s)).strip("_")[:80] or "x"


class Archive(object):
    """root/<source>/<layer>/<YYYY-MM-DD>/<YYYYmmdd_HHMM>_<region>_<WxH>.png + .json side-car.
       Fully usable with no internet connection."""

    def __init__(self, root=None):
        self.root = root or default_archive_dir()

    def ensure(self):
        os.makedirs(self.root, exist_ok=True)
        return self.root

    def save(self, img, meta):
        self.ensure()
        short = SOURCE_INFO.get(meta.get("source"), {}).get("short", "OTHER")
        try:
            tt = _dt.datetime.fromisoformat(str(meta.get("time_utc")))
        except Exception:
            tt = utcnow()
        folder = os.path.join(self.root, short, _safe(meta.get("layer", "layer")), tt.strftime("%Y-%m-%d"))
        os.makedirs(folder, exist_ok=True)
        base = "%s_%s_%dx%d" % (tt.strftime("%Y%m%d_%H%M"), _safe(meta.get("region", "area")),
                                img.size[0], img.size[1])
        path = os.path.join(folder, base + ".png")
        img.save(path, "PNG")
        m = dict(meta)
        m["file"] = os.path.relpath(path, self.root)
        m["archived_utc"] = utcnow().isoformat()
        with open(os.path.join(folder, base + ".json"), "w") as f:
            json.dump(m, f, indent=1, default=str)
        return path

    def items(self, source_short=None, layer=None, text=None):
        out = []
        for js in glob.glob(os.path.join(self.root, "*", "*", "*", "*.json")):
            try:
                with open(js) as f:
                    m = json.load(f)
            except Exception:
                continue
            m["path"] = os.path.join(self.root, m.get("file", js[:-5] + ".png"))
            if not os.path.exists(m["path"]):
                continue
            if source_short and SOURCE_INFO.get(m.get("source"), {}).get("short") != source_short:
                continue
            if layer and m.get("layer") != layer:
                continue
            if text and text.lower() not in json.dumps(m, default=str).lower():
                continue
            out.append(m)
        out.sort(key=lambda m: (str(m.get("layer", "")), str(m.get("time_utc", ""))))
        return out

    def load(self, m):
        return Image.open(m["path"]).convert("RGBA")

    def find(self, req, t):
        """Offline lookup: stored image for this layer/region closest to time t."""
        best = None
        for m in self.items(layer=req.get("layer")):
            if req.get("region") and m.get("region") != req.get("region"):
                continue
            try:
                mt = _dt.datetime.fromisoformat(str(m.get("time_utc")))
                dt = abs((mt - t).total_seconds()) if t else -mt.timestamp()
            except Exception:
                dt = 1e12
            if best is None or dt < best[0]:
                best = (dt, m)
        return best[1] if best else None

    def size_mb(self):
        tot = 0
        for dp, dn, fn in os.walk(self.root):
            for f in fn:
                try:
                    tot += os.path.getsize(os.path.join(dp, f))
                except OSError:
                    pass
        return tot / 1e6

    def export_html(self):
        """index.html in the archive root: offline browser / animator (any web browser)."""
        self.ensure()
        groups = {}
        for m in self.items():
            k = "%s | %s | %s" % (SOURCE_INFO.get(m.get("source"), {}).get("short", "?"),
                                  m.get("layer"), m.get("region"))
            groups.setdefault(k, []).append({"f": m["file"].replace("\\", "/"),
                                             "t": str(m.get("time_utc", ""))[:16].replace("T", " ")})
        html = _ARCHIVE_HTML.replace("__DATA__", json.dumps(groups, sort_keys=True)).replace("__TITLE__", APP_TITLE)
        path = os.path.join(self.root, "index.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        return path

    def pack_zip(self, dest=None):
        """Bundle the whole archive (with index.html) into one ZIP to copy or share."""
        self.export_html()
        parent = os.path.dirname(os.path.abspath(self.root))
        dest = dest or os.path.join(parent, "Satellite_Weather_Archive_%s.zip" % utcnow().strftime("%d%m%y"))
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for dp, dn, fn in os.walk(self.root):
                for f in fn:
                    p = os.path.join(dp, f)
                    z.write(p, os.path.join("Satellite_Weather_Archive", os.path.relpath(p, self.root)))
        return dest


_ARCHIVE_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>__TITLE__ - offline archive</title>
<style>body{font-family:Arial,sans-serif;background:#111;color:#ddd;margin:0}header{padding:10px 16px;background:#223}
select,button,input{font-size:14px;margin:4px}#v{text-align:center}#v img{max-width:98vw;max-height:78vh;border:1px solid #444}
#t{font-size:15px;margin:6px}</style></head><body><header><b>__TITLE__</b> - offline archive
<select id="g"></select><button onclick="step(-1)">&#9664;</button><button id="pb" onclick="play()">Play</button>
<button onclick="step(1)">&#9654;</button> Speed <input id="sp" type="range" min="50" max="2000" value="500"> ms
<input id="sl" type="range" min="0" max="0" value="0" style="width:300px"></header>
<div id="v"><div id="t"></div><img id="im"></div>
<script>var D=__DATA__,k=Object.keys(D),g=document.getElementById('g'),i=0,tm=null;
k.forEach(function(x){var o=document.createElement('option');o.text=x+' ('+D[x].length+')';o.value=x;g.add(o)});
function cur(){return D[g.value]||[]}
function show(){var c=cur();if(!c.length)return;i=(i+c.length)%c.length;document.getElementById('im').src=c[i].f;
document.getElementById('t').textContent=g.value+'  -  '+c[i].t+' UTC  ('+(i+1)+'/'+c.length+')';
var s=document.getElementById('sl');s.max=c.length-1;s.value=i}
function step(n){i+=n;show()}
function play(){var b=document.getElementById('pb');if(tm){clearTimeout(tm);tm=null;b.textContent='Play';return}
b.textContent='Stop';(function f(){step(1);tm=setTimeout(f,+document.getElementById('sp').value)})()}
g.onchange=function(){i=0;show()};document.getElementById('sl').oninput=function(){i=+this.value;show()};
if(k.length)show();else document.getElementById('t').textContent='Archive is empty';</script></body></html>"""


def plan_requests(s):
    """List of requests (1 or many frames) from a settings snapshot. May use the network (GOES)."""
    base, n, step, mode = s["base"], s["n"], s["step"], s["mode"]
    kind = SOURCE_INFO[base["source"]]["kind"]
    if kind == "goes":
        if n <= 1 and mode != "at":
            return [base]
        if s["offline"]:
            end = s["at"] if mode == "at" else utcnow()
            return [dict(base, time=t) for t in time_series(end, n, step, 10)]
        hist = goes_list_times(base["goes_sat"], base["goes_coverage"], base["goes_sector"],
                               base["goes_product"], base["goes_size"])
        if not hist:
            raise RuntimeError("No time-stamped images found for that GOES product/size")
        if mode == "at":
            hist = [h for h in hist if h[0] <= s["at"]] or hist[:1]
        stride = max(1, int(round(step / 10.0)))
        sel = hist[::-1][::stride][:n][::-1]
        return [dict(base, time=t, goes_url=u) for t, u in sel]
    cad = base["cadence"]
    if mode == "default" and n <= 1:
        return [base]
    if mode == "at":
        end = floor_time(s["at"], cad)
    else:
        li = layer_info(base["source"], base["layer"])
        end = latest_time(cad, li[3] if li[1] != base["layer"] else (40 if cad else 0))
    return [dict(base, time=t) for t in time_series(end, n, step, cad)]


def batch_requests(base_req, layers, start, end, step_minutes):
    """Requests for an archive download job (each layer x each time between start and end)."""
    out = []
    for layer in layers:
        r = dict(base_req)
        r["layer"] = layer
        li = layer_info(r["source"], layer)
        cad = li[2] if li[1] != layer else r.get("cadence", 0)
        r["cadence"] = cad
        if cad <= 0:
            t = floor_time(start, 0)
            step = _dt.timedelta(days=max(1, int(round(step_minutes / 1440.0))))
        else:
            t = floor_time(start, cad)
            step = _dt.timedelta(minutes=max(cad, int(step_minutes)))
        while t <= end:
            rr = dict(r)
            rr["time"] = t
            out.append(rr)
            t += step
    return out


# ======================================================================
#  Colour key  (V1.3)
# ======================================================================
# Official NASA GIBS colour bars (from the GIBS WMS capabilities, Dec 2026).
# More are added automatically when 'Refresh full layer list from server' is used.
LEGEND_URLS = {
    "GOES-East_ABI_Band13_Clean_Infrared": "https://gibs.earthdata.nasa.gov/legends/Clean_Longwave_Infrared_Window_Band_H.png",
    "GOES-West_ABI_Band13_Clean_Infrared": "https://gibs.earthdata.nasa.gov/legends/Clean_Longwave_Infrared_Window_Band_H.png",
    "Himawari_AHI_Band13_Clean_Infrared": "https://gibs.earthdata.nasa.gov/legends/Clean_Longwave_Infrared_Window_Band_H.png",
    "VIIRS_SNPP_DayNightBand_ENCC": "https://gibs.earthdata.nasa.gov/legends/VIIRS_SNPP_DayNightBand_ENCC_H.png",
    "IMERG_Precipitation_Rate": "https://gibs.earthdata.nasa.gov/legends/GPM_Precipitation_Rate_H.png",
    "IMERG_Precipitation_Rate_30min": "https://gibs.earthdata.nasa.gov/legends/GPM_Precipitation_Rate_H.png",
    "VIIRS_NOAA21_DayNightBand": "https://gibs.earthdata.nasa.gov/legends/VIIRS_SNPP_DayNightBand_ENCC_H.png",
    "VIIRS_NOAA20_DayNightBand": "https://gibs.earthdata.nasa.gov/legends/VIIRS_SNPP_DayNightBand_ENCC_H.png",
}

# What the colours of well-known RGB 'recipe' products mean (summaries of the EUMETSAT and
# NOAA/CIRA quick guides - see the manual).  (colour, meaning)
COMPOSITE_KEYS = {
    "Airmass RGB": [((200, 60, 40), "Red/orange: dry sinking air from high up (jet streams)"),
                    ((60, 150, 60), "Green: warm, moist (tropical) air"),
                    ((80, 70, 170), "Blue/violet: cold (polar) air"),
                    ((245, 245, 245), "White: thick high cloud"),
                    ((200, 170, 120), "Light ochre: mid-level cloud")],
    "Dust RGB": [((230, 80, 200), "Magenta/pink: dust"),
                 ((120, 30, 30), "Dark red/brown: thick high ice cloud"),
                 ((15, 15, 15), "Black: thin high cirrus"),
                 ((190, 170, 220), "Light purple: low water cloud"),
                 ((170, 190, 230), "Pale blue: clear desert (day)")],
    "False colour (snow/ice) RGB": [((40, 220, 245), "Bright cyan/blue: snow, sea ice, ice cloud"),
                                    ((230, 235, 235), "White/pale grey: water cloud"),
                                    ((60, 160, 60), "Green: vegetation"),
                                    ((190, 140, 120), "Brown/pink: bare soil, desert"),
                                    ((110, 40, 30), "Dark red-brown: burn scars"),
                                    ((5, 5, 10), "Black: water")],
    "Natural colour RGB": [((60, 230, 240), "Cyan: snow, ice and ice cloud"),
                           ((235, 235, 235), "White/grey: water cloud"),
                           ((60, 150, 60), "Green: vegetation"),
                           ((170, 130, 80), "Brown: bare soil, desert"),
                           ((10, 10, 20), "Black: sea")],
}

KIND_TEXT = {   # (dark end, bright end) of the original image
    "ir": ("Warm: ground, sea, low cloud", "Cold: high cloud tops"),
    "wv": ("Dry upper air", "Moist upper air / high cloud"),
    "vis": ("Dark: sea, land, shadow", "Bright: thick cloud, snow"),
    "night": ("Dark: no light", "Bright: lights, moonlit cloud"),
    "other": ("Dark pixels", "Bright pixels"),
}


def layer_kind(layer):
    """'ir', 'wv', 'vis', 'night', 'precip', 'truecolour', a COMPOSITE_KEYS name, or 'other'."""
    l = str(layer or "").lower()
    m = re.search(r"_(\d\d)$", l)                      # GOES CDN band products, e.g. GOES19_FD_13
    if m:
        b = int(m.group(1))
        return "vis" if b <= 6 else ("wv" if b in (8, 9, 10) else "ir")
    if "imerg" in l or "precip" in l:
        return "precip"
    if "daynight" in l:
        return "night"
    if "airmass" in l or "air_mass" in l:
        return "Airmass RGB"
    if "dust" in l:
        return "Dust RGB"
    if "natural" in l:
        return "Natural colour RGB"
    if "bandsm11" in l or "bands721" in l or "bands367" in l or "bandsm3-i3" in l:
        return "False colour (snow/ice) RGB"
    if "truecolor" in l or "truecolour" in l or "geocolor" in l or "geocolour" in l:
        return "truecolour"
    if "wv" in l or "water_vapor" in l or "water vapour" in l:
        return "wv"
    if "infrared" in l or "band13" in l or re.search(r"(^|[_:])ir\d", l):
        return "ir"
    if "vis" in l or "visible" in l or "band2_" in l or "band3_" in l:
        return "vis"
    return "other"


_legend_mem = {}


def get_legend(layer, cache_dir=None, allow_download=True, vertical=True):
    """Official colour bar for a layer (PIL image) or None.  Cached in <archive>/legends so
    it is also available offline."""
    url = LEGEND_URLS.get(layer)
    if not url:
        return None
    if vertical:
        url = url.replace("_H.png", "_V.png")
    if url in _legend_mem:
        return _legend_mem[url]
    path = None
    if cache_dir:
        path = os.path.join(cache_dir, "legends", os.path.basename(url))
        if os.path.exists(path):
            try:
                im = Image.open(path).convert("RGBA")
                _legend_mem[url] = im
                return im
            except Exception:
                pass
    if not allow_download:
        return None
    try:
        data = http_get(url, timeout=30)
        im = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        _legend_mem[url] = None
        return None
    _legend_mem[url] = im
    if path:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        except Exception:
            pass
    return im


def _wrap(text, font, width, draw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def key_panel(meta, palette="None", low=0, high=255, balance=0, reverse=False,
              height=600, legend_img=None, horizontal=False):
    """Draw the colour key as a separate panel (PIL RGBA) or return None when no key applies."""
    kind = layer_kind(meta.get("layer", ""))
    use_palette = palette and palette != "None"
    if not use_palette and meta.get("source") == SOURCE_GOES and kind in ("ir", "wv"):
        return None              # NOAA STAR infrared pictures are already colour-enhanced by NOAA
    fs = max(11, min(22, height // 38))
    font, small = _font(fs), _font(max(9, fs - 3))
    W = 300 if not horizontal else max(500, height)
    # 1. official server legend (only valid when the colours are untouched)
    if legend_img is not None and not use_palette:
        lg = legend_img
        if horizontal:
            s = min(1.0, (W - 20) / float(lg.size[0]))
        else:
            s = min((W - 20) / float(lg.size[0]), (height - 60) / float(lg.size[1]))
        lg = lg.resize((max(1, int(lg.size[0] * s)), max(1, int(lg.size[1] * s))))
        H = lg.size[1] + 50 if not horizontal else lg.size[1] + 40
        panel = Image.new("RGBA", (W, H if horizontal else max(H, height)), (255, 255, 255, 255))
        d = ImageDraw.Draw(panel)
        d.text((10, 8), "Colour key (official, NASA GIBS)", fill=(0, 0, 0), font=small)
        panel.alpha_composite(lg, (10, 30))
        return panel
    # 2. RGB recipe products: what the colours mean
    if kind in COMPOSITE_KEYS and not use_palette:
        items = COMPOSITE_KEYS[kind]
        panel = Image.new("RGBA", (W, height if not horizontal else 40 + 30 * len(items)), (255, 255, 255, 255))
        d = ImageDraw.Draw(panel)
        d.text((10, 8), "Colour key: " + kind, fill=(0, 0, 0), font=font)
        y = 16 + fs * 2
        for col, text in items:
            d.rectangle([10, y, 10 + fs * 2, y + fs * 2], fill=col, outline=(0, 0, 0))
            lines = _wrap(text, small, W - 30 - fs * 2, d)
            for i, ln in enumerate(lines):
                d.text((18 + fs * 2, y + i * (fs - 1)), ln, fill=(0, 0, 0), font=small)
            y += max(fs * 2, len(lines) * (fs - 1)) + 10
        d.text((10, y + 4), "(approximate - see manual)", fill=(90, 90, 90), font=small)
        return panel
    # 3. computed colour bar: palette mapping of every brightness level 0..255
    if not use_palette and kind not in ("ir", "wv", "vis", "night", "precip"):
        return None                       # true colour / unknown, untouched: no key needed
    lut = palette_lut(palette if use_palette else "Greyscale", low, high, balance, reverse)
    dark, bright = KIND_TEXT.get(kind if kind in KIND_TEXT else "other")
    title = "Colour key: " + (palette if use_palette else "greyscale (as received)")
    sub = []
    if use_palette:
        if int(balance):
            sub.append("balance %+d (%s)" % (int(balance), "more red" if balance > 0 else "more blue"))
        if int(low) > 0 or int(high) < 255:
            sub.append("range %d-%d" % (int(low), int(high)))
        if reverse:
            sub.append("reversed")
    if horizontal:
        H = 40 + 3 * fs + 30
        panel = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        d = ImageDraw.Draw(panel)
        d.text((10, 4), title + ("   [" + ", ".join(sub) + "]" if sub else ""), fill=(0, 0, 0), font=small)
        bx0, bx1, by0, by1 = 10, W - 10, 8 + fs, 8 + fs + 22
        for x in range(bx0, bx1):
            g = int(round((x - bx0) / float(bx1 - bx0 - 1) * 255))
            d.line([(x, by0), (x, by1)], fill=lut[g])
        d.rectangle([bx0, by0, bx1 - 1, by1], outline=(0, 0, 0))
        for g in (0, 64, 128, 192, 255):
            x = bx0 + g / 255.0 * (bx1 - bx0 - 1)
            d.line([(x, by1), (x, by1 + 4)], fill=(0, 0, 0))
            tw = d.textlength(str(g), font=small)
            d.text((min(max(bx0, x - tw / 2), bx1 - tw), by1 + 5), str(g), fill=(0, 0, 0), font=small)
        d.text((bx0, by1 + 6 + fs), dark, fill=(0, 0, 0), font=small)
        tw = d.textlength(bright, font=small)
        d.text((bx1 - tw, by1 + 6 + fs), bright, fill=(0, 0, 0), font=small)
        return panel
    panel = Image.new("RGBA", (W, height), (255, 255, 255, 255))
    d = ImageDraw.Draw(panel)
    y = 8
    for ln in _wrap(title, font, W - 20, d):
        d.text((10, y), ln, fill=(0, 0, 0), font=font)
        y += fs + 2
    for ln in sub:
        d.text((10, y), ln, fill=(60, 60, 60), font=small)
        y += fs
    y += 4
    for ln in _wrap(bright, small, W - 20, d):                            # bright end at top
        d.text((10, y), ln, fill=(0, 0, 0), font=small)
        y += fs
    top = y + fs // 2 + 4
    bot = height - 2 * fs - 30
    bx0, bx1 = 12, 52
    for yy in range(top, bot):
        g = int(round((bot - 1 - yy) / float(bot - top - 1) * 255))
        d.line([(bx0, yy), (bx1, yy)], fill=lut[g])
    d.rectangle([bx0, top, bx1, bot - 1], outline=(0, 0, 0))
    for g in (0, 64, 128, 192, 255):
        yy = bot - 1 - g / 255.0 * (bot - top - 1)
        d.line([(bx1, yy), (bx1 + 6, yy)], fill=(0, 0, 0))
        d.text((bx1 + 10, yy - fs // 2), "%d" % g, fill=(0, 0, 0), font=small)
    for i, ln in enumerate(_wrap(dark, small, W - 20, d)):
        d.text((10, bot + 6 + i * fs), ln, fill=(0, 0, 0), font=small)
    d.text((bx1 + 50, (top + bot) // 2 - fs), "image", fill=(90, 90, 90), font=small)
    d.text((bx1 + 50, (top + bot) // 2), "brightness", fill=(90, 90, 90), font=small)
    d.text((bx1 + 50, (top + bot) // 2 + fs), "0 - 255", fill=(90, 90, 90), font=small)
    return panel


def add_colour_key(img, meta, palette="None", low=0, high=255, balance=0, reverse=False,
                   position="Right margin", use_server_legend=True, cache_dir=None, allow_download=False):
    """Return the image with its colour key added (margin or overlay).  Unchanged if no key applies."""
    if not HAVE_PIL:
        return img
    im = img.convert("RGBA")
    w, h = im.size
    horizontal = position.startswith("Bottom")
    legend = None
    if use_server_legend and (not palette or palette == "None"):
        legend = get_legend(meta.get("layer", ""), cache_dir, allow_download, vertical=not horizontal)
    if position.startswith("Top-right"):
        panel = key_panel(meta, palette, low, high, balance, reverse, max(260, h // 2), legend)
        if panel is None:
            return im
        if panel.size[0] > w // 2:
            s = (w // 2) / float(panel.size[0])
            panel = panel.resize((int(panel.size[0] * s), int(panel.size[1] * s)))
        panel.putalpha(225)
        out = im.copy()
        out.alpha_composite(panel, (w - panel.size[0] - 6, 6))
        return out
    panel = key_panel(meta, palette, low, high, balance, reverse, w if horizontal else h, legend, horizontal)
    if panel is None:
        return im
    if horizontal:
        if panel.size[0] != w:
            s = w / float(panel.size[0])
            panel = panel.resize((w, max(1, int(panel.size[1] * s))))
        out = Image.new("RGBA", (w, h + panel.size[1]), (255, 255, 255, 255))
        out.alpha_composite(im, (0, 0))
        out.alpha_composite(panel, (0, h))
    else:
        if panel.size[1] != h:
            panel = panel.crop((0, 0, panel.size[0], h)) if panel.size[1] > h else \
                Image.alpha_composite(Image.new("RGBA", (panel.size[0], h), (255, 255, 255, 255)),
                                      panel.crop((0, 0, panel.size[0], h)))
        out = Image.new("RGBA", (w + panel.size[0], h), (255, 255, 255, 255))
        out.alpha_composite(im, (0, 0))
        out.alpha_composite(panel, (w, 0))
    return out


# ======================================================================
#  Satellite & product guide  (V1.3) - opened by the Info buttons
#  Facts checked December 2026; see the links in each entry.
# ======================================================================
GUIDE_TITLE = "Satellite & Product Guide - Satellite Weather Viewer V1.3 (081226)"

GUIDE_SATELLITES = [
    {"id": "sat-meteosat12", "name": "Meteosat-12 (MTG-I1) - EUMETSAT",
     "facts": [("Orbit", "Geostationary, about 0 degrees longitude (over the Gulf of Guinea)"),
               ("Status", "Europe's prime geostationary weather satellite since 2025 (Meteosat Third Generation)"),
               ("Instrument", "FCI - Flexible Combined Imager: 16 channels, full disc every 10 minutes; plus a Lightning Imager"),
               ("Best for", "The UK, Europe, Africa and the Atlantic - the sharpest live geostationary view of the UK")],
     "text": "Meteosat-12 sees the same half of the Earth all the time, so it can make an image every 10 minutes. "
             "Because it hovers over the equator, the UK is seen at a slant: features are stretched north-south and "
             "tall clouds appear displaced slightly northwards (parallax).",
     "links": [("EUMETSAT: Meteosat-12 begins prime service", "https://www.eumetsat.int/node/4375"),
               ("WMO OSCAR satellite record", "https://space.oscar.wmo.int/satellites/view/meteosat_12"),
               ("EUMETView (the image server used here)", "https://view.eumetsat.int")]},
    {"id": "sat-msg", "name": "Meteosat Second Generation 0 degree service (SEVIRI) - EUMETSAT",
     "facts": [("Orbit", "Geostationary, 0 degrees longitude"),
               ("Status", "Continuing alongside Meteosat-12 as back-up service (Meteosat-10 at the time of writing)"),
               ("Instrument", "SEVIRI: 12 channels, full disc every 15 minutes, 3 km pixels (1 km for the HRV channel)"),
               ("Best for", "Long-established RGB products (Airmass, Dust, Natural colour) with 20 years of training material")],
     "text": "The 'msg_fes' layers come from this service. Many of the EUMETSAT and EUMeTrain quick guides were written "
             "for SEVIRI, so they match these images exactly.",
     "links": [("EUMETSAT: MSG services", "https://www.eumetsat.int/msg-services")]},
    {"id": "sat-iodc", "name": "Meteosat-9 - Indian Ocean Data Coverage (IODC)",
     "facts": [("Orbit", "Geostationary, 45.5 degrees East"),
               ("Status", "Operational (EUMETSAT plans operation until 2027)"),
               ("Instrument", "SEVIRI (as above)"),
               ("Best for", "Indian Ocean, Middle East, eastern Africa, Central Asia")],
     "text": "The 'msg_iodc' layers come from Meteosat-9. Useful for tropical cyclones in the Indian Ocean.",
     "links": [("EUMETSAT: MSG services (IODC)", "https://www.eumetsat.int/msg-services"),
               ("WMO OSCAR satellite record", "https://space.oscar.wmo.int/satellites/view/meteosat_9_iodc")]},
    {"id": "sat-goes", "name": "GOES-19 (GOES-East) and GOES-18 (GOES-West) - NOAA",
     "facts": [("Orbit", "Geostationary: GOES-East 75.2 degrees West, GOES-West 137.0 degrees West"),
               ("Status", "GOES-19 has been GOES-East since 7 April 2025; GOES-18 GOES-West since 4 January 2023"),
               ("Instrument", "ABI - Advanced Baseline Imager: 16 bands (2 visible, 4 near-infrared, 10 infrared); "
                              "full disk every 10 minutes; band 2 (red visible) at 0.5 km"),
               ("Best for", "The Americas, Atlantic and Pacific. GOES-East sees the UK only at the very edge of its disc")],
     "text": "NOAA STAR makes ready-made images from GOES (the 'GOES images (CDN)' source): GeoColor, RGB products "
             "and all 16 bands, as full disk, CONUS (USA) or regional sectors, kept for about the last day or two. "
             "Note that several of STAR's infrared single-band pictures (such as band 13) are already colour-enhanced by "
             "NOAA, so applying a palette on top mixes two colour scales - use the NASA GIBS band 13 layer for a clean "
             "greyscale infrared with NASA's official temperature key.",
     "links": [("NOAA OSPO: GOES spacecraft status", "https://ospo.noaa.gov/Operations/GOES/status.html"),
               ("NOAA: GOES-19 now operational as GOES-East", "https://www.nesdis.noaa.gov/news/noaas-goes-19-now-operational-goes-east-providing-critical-new-data-forecasters"),
               ("ABI band quick-information guides", "https://goes-r.gov/mission/ABI-bands-quick-info.html"),
               ("CIMSS: GOES ABI quick guides", "https://cimss.ssec.wisc.edu/goes/GOESR_QuickGuides.html"),
               ("CIRA SLIDER - interactive GOES / Himawari / Meteosat viewer", "https://slider.cira.colostate.edu/")]},
    {"id": "sat-himawari", "name": "Himawari-9 - Japan Meteorological Agency",
     "facts": [("Orbit", "Geostationary, 140.7 degrees East"),
               ("Status", "Operational since 13 December 2022 (Himawari-8 stood in during Oct-Nov 2025)"),
               ("Instrument", "AHI - Advanced Himawari Imager: 16 bands, full disk every 10 minutes"),
               ("Best for", "East Asia, Japan, Australia and the western Pacific")],
     "text": "AHI is a near twin of the GOES ABI, so the GOES band guides also describe the Himawari bands.",
     "links": [("JMA: spacecraft operation status", "https://www.data.jma.go.jp/mscweb/en/oper/status.html"),
               ("WMO OSCAR satellite record", "https://space.oscar.wmo.int/satellites/view/himawari_9")]},
    {"id": "sat-jpss", "name": "NOAA-21 and NOAA-20 (JPSS) - VIIRS",
     "facts": [("Orbit", "Polar, sun-synchronous afternoon orbit, about 830 km up"),
               ("Status", "NOAA-21 is NOAA's primary polar satellite, NOAA-20 the secondary"),
               ("Instrument", "VIIRS: 5 imagery bands at 375 m, 16 moderate bands at 750 m and the Day/Night Band at 750 m"),
               ("Best for", "Sharp, detailed daily pictures of anywhere on Earth: snow, fog, smoke, dust, sea ice, city lights")],
     "text": "A polar orbiter sees a strip about 3000 km wide on each pass, so each daily picture is stitched from "
             "several passes - look for curved joins and slight differences in brightness between strips. Each "
             "satellite passes any place about twice a day (once in daylight, once at night). In winter the far north "
             "gets little or no daylight, so true-colour images of northern Scotland and Scandinavia turn dark or black.",
     "links": [("NOAA OSPO: JPSS spacecraft status", "https://ospo.noaa.gov/Operations/JPSS/status.html"),
               ("NOAA VLab: VIIRS imagery explained", "https://vlab.noaa.gov/web/towr-s/viirs-img")]},
    {"id": "sat-aqua", "name": "Aqua - MODIS (NASA)",
     "facts": [("Orbit", "Polar, afternoon orbit - drifting since fuel for orbit control ran low"),
               ("Status", "Still observing; NASA projects end of science around September 2027"),
               ("Instrument", "MODIS: 36 bands, 250 m to 1 km"),
               ("Best for", "Comparison with the 20-year MODIS archive")],
     "text": "MODIS swaths leave wedge-shaped gaps between passes near the equator and at mid-latitudes (black areas "
             "in the daily picture).",
     "links": [("NASA Earthdata: transition from MODIS to VIIRS", "https://www.earthdata.nasa.gov/data/alerts-outages/transition-from-modis-viirs")]},
    {"id": "sat-ended", "name": "Ended missions: Terra (MODIS) and Suomi NPP (VIIRS) - archive only",
     "facts": [("Terra", "NASA ended new science observations on 1 December 2026 after almost 27 years; "
                         "archive images from 2000 to 2026 remain available"),
               ("Suomi NPP", "NOAA ceased delivery of science data on 1 November 2026 (launched 2011); archive remains"),
               ("Replacement", "Use NOAA-21 or NOAA-20 VIIRS layers (Aqua MODIS while it lasts)")],
     "text": "Choose a date before the end date when using these layers - for recent dates they show nothing new.",
     "links": [("NASA: Terra mission to end", "https://science.nasa.gov/blogs/science-news/2026/11/17/nasas-terra-mission-to-end/"),
               ("NOAA: cessation of Suomi NPP data", "https://www.nesdis.noaa.gov/news/cessation-of-suomi-national-polar-orbiting-partnership-s-npp-data-users-onafter-november-2-2026")]},
    {"id": "sat-gpm", "name": "GPM IMERG - global rainfall (NASA / JAXA)",
     "facts": [("What", "Not one satellite: a merged estimate from the GPM Core Observatory and an international "
                        "constellation of microwave and infrared satellites"),
               ("Detail", "0.1 degree grid (about 10 km), half-hourly; 'Early' run about 4 hours after observation"),
               ("Layers", "IMERG_Precipitation_Rate_30min (half-hourly) and IMERG_Precipitation_Rate (daily view)")],
     "text": "IMERG shows estimated rain and snow rates where weather radar cannot reach - over the oceans and in "
             "much of the tropics.",
     "links": [("NASA Earthdata: GPM and IMERG", "https://www.earthdata.nasa.gov/data/projects/gpm")]},
]

# Each product: id, title, sat (ids), layers (layer names / GOES products it covers), shows, read (how to read),
# good, limits, examples [(image file, caption)], links
GUIDE_PRODUCTS = [
    {"id": "truecolour-polar", "title": "True colour - VIIRS and MODIS (polar orbiters, daily)",
     "sats": ["sat-jpss", "sat-aqua", "sat-ended"],
     "layers": ["VIIRS_NOAA21_CorrectedReflectance_TrueColor", "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
                "VIIRS_SNPP_CorrectedReflectance_TrueColor", "MODIS_Aqua_CorrectedReflectance_TrueColor",
                "MODIS_Terra_CorrectedReflectance_TrueColor"],
     "shows": "The Earth as your eye would see it from space: red, green and blue visible bands combined. One picture per "
              "day, taken around early afternoon local time.",
     "read": "White = cloud, snow or ice (they look the same!); blue-black = sea; green = vegetation; brown = bare land; "
             "grey-brown haze = smoke or dust.",
     "good": "Detailed cloud patterns, snow cover, sea ice, smoke plumes, dust storms, sediment in rivers and seas.",
     "limits": "Daylight only - very dark in high-latitude winter. Snow and low cloud cannot be told apart (use false "
               "colour). Daily, so no animation of moving weather.",
     "examples": [("viirs_truecolour.jpg", "NOAA-21 VIIRS, 7 December 2026, British Isles and North Sea. Most of the area is "
                   "under cloud. The top of the picture is dark: in December there is almost no daylight at these latitudes "
                   "when the satellite passes. Curved joins between passes can be seen."),
                  ("viirs_truecolour_alps.jpg", "NOAA-21 VIIRS true colour, 7 December 2026, the Alps. Snow on the mountains and "
                   "the low cloud filling the lowlands to the north are both white - compare with the false-colour version below."),
                  ("aqua_truecolour.jpg", "Aqua MODIS, 7 December 2026, Western Europe. The black wedge is the gap between two "
                   "orbits; the top of the picture is again dark for lack of winter daylight.")],
     "links": [("EUMeTrain: True Colour RGB quick guide", "https://eumetrain.org/sites/default/files/2021-05/TrueColourRGB.pdf"),
               ("NASA Worldview (browse all GIBS layers)", "https://worldview.earthdata.nasa.gov")]},
    {"id": "falsecolour-polar", "title": "False colour (snow / ice) - VIIRS M11-I2-I1, MODIS 7-2-1 and 3-6-7",
     "sats": ["sat-jpss", "sat-aqua", "sat-ended"],
     "layers": ["VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1", "VIIRS_NOAA20_CorrectedReflectance_BandsM11-I2-I1",
                "VIIRS_SNPP_CorrectedReflectance_BandsM11-I2-I1", "MODIS_Aqua_CorrectedReflectance_Bands721",
                "MODIS_Terra_CorrectedReflectance_Bands721", "MODIS_Terra_CorrectedReflectance_Bands367"],
     "shows": "A mix of near-infrared and shortwave-infrared bands in which ice and snow absorb strongly, so they are "
              "coloured differently from water cloud.",
     "read": "Bright cyan / blue = snow, sea ice and ice cloud; white to pale grey = water cloud; green = vegetation; "
             "brown or pink = bare soil and desert; black = water; dark red-brown = recent burn scars.",
     "good": "Separating snow from cloud, mapping snow lines, sea ice, fresh burn scars, flooding (water turns black).",
     "limits": "Daylight only; daily; colours are not natural so need the key.",
     "examples": [("viirs_falsecolour.jpg", "NOAA-21 VIIRS false colour, 7 December 2026, the Alps - the same scene as the "
                   "true-colour Alps picture above. The snow-covered mountains are now bright cyan, while the low cloud "
                   "north of the Alps stays pale; the Po valley is green and the Adriatic black.")],
     "links": [("NASA Worldview (layer descriptions)", "https://worldview.earthdata.nasa.gov")]},
    {"id": "daynight", "title": "VIIRS Day/Night Band - night-time imagery",
     "sats": ["sat-jpss", "sat-ended"],
     "layers": ["VIIRS_NOAA21_DayNightBand", "VIIRS_NOAA20_DayNightBand", "VIIRS_SNPP_DayNightBand_ENCC"],
     "shows": "A very sensitive visible band that works at night using moonlight, airglow, starlight and artificial "
              "light. Processed for near-constant contrast.",
     "read": "Bright points and patches = city lights, gas flares, fires, lit ships and fishing fleets; grey shapes = "
             "cloud lit by the Moon or airglow; black = dark land or sea.",
     "good": "Night-time cloud and fog, city lights, power cuts, fires, aurora, snow and sea ice under moonlight.",
     "limits": "Daily; cloud brightness depends on the phase of the Moon; strips may differ in brightness.",
     "examples": [("viirs_dnb.jpg", "NOAA-21 VIIRS Day/Night Band, night of 6-7 December 2026, Europe, with the official NASA "
                   "colour key. City lights across Britain, the Low Countries, Germany and Italy stand out; cloud appears as "
                   "grey shapes.")],
     "links": [("NASA Earthdata: Black Marble / night lights", "https://www.earthdata.nasa.gov/data/projects/black-marble")]},
    {"id": "geocolor", "title": "GeoColor - GOES (CIRA / NOAA)",
     "sats": ["sat-goes"],
     "layers": ["GOES-East_ABI_GeoColor", "GOES-West_ABI_GeoColor", "GEOCOLOR"],
     "shows": "True colour by day; at night an infrared picture of cloud placed over a fixed map of city lights. The two "
              "blend across the day/night line.",
     "read": "Day: as true colour. Night: light blue = low water cloud and fog; grey to white = higher ice cloud; gold dots "
             "= city lights (a fixed background, not live).",
     "good": "Animations through day and night; quick overall view of the weather over the Americas and oceans.",
     "limits": "Night-time city lights are a static background. NASA GIBS keeps only the latest GeoColor image - for "
               "loops use the NOAA STAR GOES source, which keeps about a day or two of images.",
     "examples": [("goes19_fd_geocolor.jpg", "GOES-19 full disk GeoColor (NOAA STAR) at 16:00 UTC, 8 December 2026, with a 15 "
                   "degree grid. The Americas are in daylight. The UK (red 'Home' cross) sits right at the top-right edge of "
                   "the disc - GOES-East sees it only at a very low angle."),
                  ("goese_geocolor.jpg", "GOES-East GeoColor from NASA GIBS, North America, 8 December 2026.")],
     "links": [("CIRA GeoColor quick guide (2025 update)", "https://rammb2.cira.colostate.edu/wp-content/uploads/2020/01/QuickGuide_CIRA_GeoColor_2025update.pdf"),
               ("CIRA quick guides (all RGBs)", "https://rammb2.cira.colostate.edu/training/visit/quick_reference/")]},
    {"id": "mtg-colour", "title": "Meteosat-12 GeoColour and True Colour",
     "sats": ["sat-meteosat12"],
     "layers": ["mtg_fd:rgb_geocolour", "mtg_fd:rgb_truecolour"],
     "shows": "True colour from FCI's new blue, green and red channels, every 10 minutes. GeoColour adds an infrared "
              "night-time view, like the GOES GeoColor.",
     "read": "As true colour: white = cloud or snow, dark blue = sea, green / brown = land.",
     "good": "A natural-looking live view of the UK and Europe; animations of fronts and lows.",
     "limits": "True colour is blank at night; low winter sun makes northern Europe dark and orange-tinted; northern "
               "areas are seen at a slant.",
     "examples": [("mtg_geocolour.jpg", "Meteosat-12 GeoColour, 12:00 UTC 8 December 2026. A large cloud mass covers the North "
                   "Sea and Scandinavia while Iberia and North Africa are largely clear."),
                  ("mtg_truecolour.jpg", "Meteosat-12 True Colour, same time - almost identical by day.")],
     "links": [("EUMeTrain: True Colour RGB quick guide", "https://eumetrain.org/sites/default/files/2021-05/TrueColourRGB.pdf"),
               ("EUMeTrain RGB quick guides", "https://resources.eumetrain.org/rgb_quick_guides/index.html")]},
    {"id": "visible", "title": "Visible channels (single band, greyscale)",
     "sats": ["sat-meteosat12", "sat-msg", "sat-goes", "sat-himawari"],
     "layers": ["mtg_fd:vis06_hrfi", "msg_fes:vis006", "GOES-East_ABI_Band2_Red_Visible_1km",
                "GOES-West_ABI_Band2_Red_Visible_1km", "Himawari_AHI_Band3_Red_Visible_1km", "01", "02", "03"],
     "shows": "Reflected sunlight in one visible band (around 0.6 micrometres).",
     "read": "Bright = thick cloud, snow, sea ice; grey = thin cloud, land; dark = sea and shadow.",
     "good": "The sharpest detail of cloud texture: convection, fog, cloud streets, wave clouds.",
     "limits": "Daylight only; in winter the low sun makes Europe very dark even at noon.",
     "examples": [("msg_vis006.jpg", "Meteosat 0.6 micrometre visible, 12:00 UTC 8 December 2026 - very dark across northern "
                   "Europe because of the low December sun."),
                  ("himawari_vis.jpg", "Himawari-9 band 3 visible, 03:00 UTC 8 December 2026 (around midday in Japan). "
                   "Streaky lines of cloud lie over the seas west of Japan.")],
     "links": [("NOAA: ABI band 2 quick guide", "https://goes.noaa.gov/documents/ABIQuickGuide_Band02.pdf")]},
    {"id": "infrared", "title": "Infrared window channels (about 10.5-10.8 micrometres)",
     "sats": ["sat-meteosat12", "sat-msg", "sat-iodc", "sat-goes", "sat-himawari"],
     "layers": ["mtg_fd:ir105_hrfi", "msg_fes:ir108", "msg_iodc:ir108", "GOES-East_ABI_Band13_Clean_Infrared",
                "GOES-West_ABI_Band13_Clean_Infrared", "Himawari_AHI_Band13_Clean_Infrared", "13", "14", "15"],
     "shows": "Heat given off by the cloud tops and the surface - works day and night. The colder the cloud top, the higher it is.",
     "read": "In normal greyscale display: bright white = cold, high cloud tops (thunderstorms, fronts); grey = mid and "
             "low cloud; dark = warm ground and sea. The NASA GIBS band 13 layers carry an official colour scale in "
             "degrees Celsius.",
     "good": "24-hour cloud watching and animations; storm intensity (coldest tops); fronts and depressions.",
     "limits": "Low cloud and fog can look almost the same as the ground beneath. Colours are a display choice - always "
               "read them with the key.",
     "examples": [("goese_ir.jpg", "GOES-East band 13 from NASA GIBS, 14:00 UTC 8 December 2026, North Atlantic, with the "
                   "official NASA temperature scale: the coldest tops (green to red, -40 to -60 degrees C) mark the highest "
                   "cloud in the frontal band and around the storm centre. The UK is beyond the edge of the disc."),
                  ("msg_ir108.jpg", "Meteosat 10.8 micrometre infrared, 12:00 UTC 8 December 2026: the bright swirl of high "
                   "cloud belongs to an Atlantic depression near the UK."),
                  ("himawari_ir.jpg", "Himawari-9 band 13, 03:00 UTC 8 December 2026, East Asia, with NASA's temperature scale."),
                  ("iodc_ir108.jpg", "Meteosat-9 (Indian Ocean) 10.8 micrometre infrared, 12:00 UTC 8 December 2026.")],
     "links": [("ABI band quick-information guides (band 13)", "https://goes-r.gov/mission/ABI-bands-quick-info.html")]},
    {"id": "watervapour", "title": "Water vapour channels (about 6.2-7.3 micrometres)",
     "sats": ["sat-msg", "sat-goes", "sat-himawari"],
     "layers": ["msg_fes:wv062", "08", "09", "10"],
     "shows": "Infrared emission from moisture in the middle and upper atmosphere (not the ground). Shows the flow of "
             "air even where there is no cloud.",
     "read": "Bright = moist upper air or high cloud; dark = dry upper air (often sinking air behind a front or near a jet stream).",
     "good": "Jet streams, upper troughs and lows, dry intrusions that can make storms develop.",
     "limits": "Says little about the lowest layers of the atmosphere.",
     "examples": [("msg_wv062.jpg", "Meteosat 6.2 micrometre water vapour, 12:00 UTC 8 December 2026: light swirls of moist air "
                   "and darker dry slots show the circulation of the upper atmosphere over Europe.")],
     "links": [("CIMSS: GOES ABI quick guides", "https://cimss.ssec.wisc.edu/goes/GOESR_QuickGuides.html")]},
    {"id": "airmass", "title": "Airmass RGB",
     "sats": ["sat-msg", "sat-goes"],
     "layers": ["msg_fes:rgb_airmass", "GOES-East_ABI_Air_Mass", "GOES-West_ABI_Air_Mass", "AirMass"],
     "shows": "A recipe of water vapour, ozone and infrared channels that colours different air masses differently. "
              "Works day and night.",
     "read": "Red / orange = dry, sinking air from high up (jet streams, developing storms); green / olive = warm, moist "
             "tropical air; blue / violet = cold polar air; white = thick high cloud; light ochre = mid-level cloud.",
     "good": "Seeing where cold and warm air meet, jet streams and rapidly deepening depressions.",
     "limits": "Very low cloud is hard to see; colours shift towards the edge of the disc; hot dry deserts can look reddish.",
     "examples": [("msg_airmass.jpg", "Meteosat Airmass RGB, 12:00 UTC 8 December 2026, Europe, with the program's key."),
                  ("goese_airmass.jpg", "GOES-East Air Mass from NASA GIBS, 14:00 UTC 8 December 2026, North Atlantic: "
                   "orange-red dry air wraps into the storm, with green warm air to the south and violet cold air to the north.")],
     "links": [("EUMeTrain RGB quick guides (Airmass)", "https://resources.eumetrain.org/rgb_quick_guides/index.html"),
               ("NOAA / CIRA Air Mass RGB quick guide (PDF)", "https://goes.noaa.gov/documents/QuickGuide_GOESR_AirMassRGB_final.pdf"),
               ("EUMeTrain RGB colour guide", "https://www.eumetrain.org/rgb-color-guide")]},
    {"id": "dust", "title": "Dust RGB",
     "sats": ["sat-msg", "sat-goes"],
     "layers": ["msg_fes:rgb_dust", "Dust"],
     "shows": "A recipe of three infrared channels that makes airborne dust stand out from cloud and desert, day and night.",
     "read": "Magenta / pink = dust (sand storms); dark red-brown = thick high ice cloud; black = thin high cirrus; light "
             "purple = low water cloud; pale blue = clear desert by day.",
     "good": "Saharan dust outbreaks heading for Europe and the Atlantic; also high cloud types.",
     "limits": "Colours of the clear desert change between day and night; thin dust can be missed.",
     "examples": [("msg_dust.jpg", "Meteosat Dust RGB, 12:00 UTC 8 December 2026, Africa, with the program's key: bands of "
                   "dark red thick ice cloud over a pale blue clear desert surface.")],
     "links": [("EUMeTrain RGB quick guides (Dust)", "https://resources.eumetrain.org/rgb_quick_guides/index.html")]},
    {"id": "natural", "title": "Natural Colour RGB",
     "sats": ["sat-msg"],
     "layers": ["msg_fes:rgb_naturalenhncd", "mumi:wideareacoverage_rgb_natural"],
     "shows": "A daytime recipe of two visible / near-infrared channels and one shortwave-infrared channel.",
     "read": "Cyan = snow, sea ice and ice cloud; white / grey = water cloud; green = vegetation; brown = bare soil and "
             "desert; black = sea.",
     "good": "Snow versus cloud, ice versus water cloud, from a geostationary satellite every 15 minutes.",
     "limits": "Daylight only.",
     "examples": [("msg_natural.jpg", "Meteosat Natural Colour (enhanced), 12:00 UTC 8 December 2026, Europe."),
                  ("mumi_world.jpg", "EUMETSAT multi-mission worldwide natural-colour mosaic, 12:00 UTC 8 December 2026 - "
                   "the night side of the Earth is dark.")],
     "links": [("EUMeTrain RGB colour guide", "https://www.eumetrain.org/rgb-color-guide")]},
    {"id": "precip", "title": "Rainfall and snowfall - GPM IMERG",
     "sats": ["sat-gpm"],
     "layers": ["IMERG_Precipitation_Rate", "IMERG_Precipitation_Rate_30min"],
     "shows": "Estimated rate of rain and snow at the surface, in millimetres per hour.",
     "read": "Use NASA's official key: green to red = light to heavy rain; pale blue to purple = light to heavy snow; no "
             "colour (black in this program) = no precipitation.",
     "good": "Rain over the oceans and in the tropics; tracking rain bands of depressions and tropical cyclones.",
     "limits": "Estimates, not measurements - coarser than radar; the half-hourly layer appears about 6-7 hours late.",
     "examples": [("imerg.jpg", "IMERG precipitation rate, 7 December 2026, whole world, with NASA's rain and snow scales. "
                   "Rain bands follow the mid-latitude storm tracks and the tropics; snow (blue) appears at high latitudes.")],
     "links": [("NASA Earthdata: GPM and IMERG", "https://www.earthdata.nasa.gov/data/projects/gpm")]},
    {"id": "goes-rgbs", "title": "Other GOES products (NOAA STAR): Sandwich, Day Cloud Phase, Night Microphysics, "
                                 "Fire Temperature and more",
     "sats": ["sat-goes"],
     "layers": ["Sandwich", "DayCloudPhase", "NightMicrophysics", "DayNightCloudMicroCombo", "FireTemperature",
                "04", "05", "06", "07", "11", "12", "16"],
     "shows": "Specialist pictures made by NOAA / CIRA from several ABI bands, and the remaining single bands.",
     "read": "Each product has its own colour meaning - see the CIRA quick guide for that product (one or two pages "
             "with labelled examples).",
     "good": "Sandwich: storm-top detail; Day Cloud Phase: ice versus water cloud; Night Microphysics: fog and low "
             "cloud at night; Fire Temperature: active fires.",
     "limits": "Colours vary with season, time of day and latitude.",
     "examples": [],
     "links": [("CIRA quick guides (all GOES RGBs)", "https://rammb2.cira.colostate.edu/training/visit/quick_reference/"),
               ("CIMSS: GOES ABI quick guides", "https://cimss.ssec.wisc.edu/goes/GOESR_QuickGuides.html")]},
    {"id": "palettes", "title": "Palettes, colour balance and the colour key (this program)",
     "sats": [],
     "layers": [],
     "shows": "Any greyscale picture can be given false colours by the program, and the Blue / Red colour balance "
              "slider moves the colours towards one end of the palette. The colour key always shows the mapping in use.",
     "read": "Read colours against the key beside the picture: it shows which image brightness each colour stands for "
             "and what dark and bright mean for that kind of picture.",
     "good": "Picking out the coldest cloud tops (infrared + Rainbow or IR enhancement, balance towards red) or making "
             "faint features easier to see.",
     "limits": "False colours are a display choice - they add no information that was not in the grey picture.",
     "examples": [("palette_rainbow_0.jpg", "Meteosat-12 10.5 micrometre infrared, 12:00 UTC 8 December 2026, Rainbow palette, balance 0."),
                  ("palette_rainbow_red.jpg", "Same picture, balance +60: more of the picture takes the red end of the palette."),
                  ("palette_rainbow_blue.jpg", "Same picture, balance -60: more of the picture takes the blue end - only the "
                   "highest, coldest cloud remains green to red.")],
     "links": []},
]

GUIDE_COVERAGE = [
    ("UK and Europe, live", "Meteosat-12 (every 10 min) and Meteosat SEVIRI products (every 15 min)"),
    ("UK and Europe, sharpest daily picture", "NOAA-21 / NOAA-20 VIIRS true and false colour (daylight permitting)"),
    ("UK at night", "Meteosat infrared, Airmass or Dust RGB; VIIRS Day/Night Band (daily)"),
    ("North and South America, Atlantic", "GOES-East (GOES-19)"),
    ("Eastern Pacific, western USA, Alaska, Hawaii", "GOES-West (GOES-18)"),
    ("East Asia, Japan, Australia, western Pacific", "Himawari-9"),
    ("Indian Ocean, Middle East", "Meteosat-9 (IODC)"),
    ("Rain anywhere", "GPM IMERG"),
]


def guide_anchor(layer):
    """Guide section for a layer name or GOES product (e.g. 'GOES19_FD_13' or 'AirMass')."""
    l = str(layer or "")
    m = re.search(r"_([A-Za-z0-9]+)$", l)
    tail = m.group(1) if m else l
    for p in GUIDE_PRODUCTS:
        if l in p["layers"] or tail in p["layers"]:
            return p["id"]
    k = layer_kind(l)
    return {"ir": "infrared", "wv": "watervapour", "vis": "visible", "night": "daynight", "precip": "precip",
            "truecolour": "truecolour-polar", "Airmass RGB": "airmass", "Dust RGB": "dust",
            "Natural colour RGB": "natural"}.get(k, "top")


def guide_html(images=None):
    """The guide as one HTML page. images = {file name: data URI} for the illustrated version."""
    import html as _h
    e = _h.escape
    o = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s</title><style>"
         "body{font-family:Arial,sans-serif;max-width:1100px;margin:auto;padding:12px 22px;color:#222;line-height:1.45}"
         "h1{color:#10284e}h2{color:#1f3c6e;border-bottom:2px solid #c8d4e8;padding-bottom:3px;margin-top:34px}"
         "h3{color:#2c5a96;margin-bottom:4px}table{border-collapse:collapse;margin:6px 0}"
         "td,th{border:1px solid #bbb;padding:4px 8px;vertical-align:top}th{background:#e4ebf5;text-align:left}"
         ".prod{background:#f7f9fc;border:1px solid #d6deea;border-radius:6px;padding:10px 16px;margin:18px 0}"
         ".ex img{max-width:100%%;border:1px solid #999}.ex{margin:10px 0 16px}.cap{font-size:0.92em;color:#333}"
         ".disc{background:#fff3cd;border:1px solid #e0b000;padding:8px}.toc a{text-decoration:none}"
         "dt{font-weight:bold;float:left;width:150px}dd{margin-left:160px;margin-bottom:4px}</style></head><body>"
         % e(GUIDE_TITLE)]
    o.append("<a name='top'></a><h1>%s</h1>" % e(GUIDE_TITLE))
    o.append("<p>What each satellite and picture type shows, how to read its colours, and where to find the official "
             "guides. Press <b>Info</b> in the program to jump straight to the entry for the layer you are viewing. "
             "Facts checked December 2026; example images are real images fetched with this program on 7-8 December "
             "2026.</p><p class='disc'>%s</p>" % e(APP_DISCLAIMER))
    o.append("<div class='toc'><b>Contents</b><ul><li><a href='#coverage'>Which satellite for where?</a></li>"
             "<li>Picture types<ul>%s</ul></li><li>Satellites<ul>%s</ul></li></ul></div>" % (
                 "".join("<li><a href='#%s'>%s</a></li>" % (p["id"], e(p["title"])) for p in GUIDE_PRODUCTS),
                 "".join("<li><a href='#%s'>%s</a></li>" % (s["id"], e(s["name"])) for s in GUIDE_SATELLITES)))
    o.append("<h2><a name='coverage'></a>Which satellite for where?</h2><table><tr><th>Wanted</th><th>Use</th></tr>%s"
             "</table>" % "".join("<tr><td>%s</td><td>%s</td></tr>" % (e(a), e(b)) for a, b in GUIDE_COVERAGE))
    o.append("<h2>Picture types</h2>")
    sat_names = {s["id"]: s["name"] for s in GUIDE_SATELLITES}
    for p in GUIDE_PRODUCTS:
        o.append("<div class='prod'><h3><a name='%s'></a>%s</h3>" % (p["id"], e(p["title"])))
        if p["sats"]:
            o.append("<p><b>From:</b> %s</p>" % ", ".join("<a href='#%s'>%s</a>" % (s, e(sat_names[s])) for s in p["sats"]))
        o.append("<dl><dt>What it shows</dt><dd>%s</dd><dt>Reading the colours</dt><dd>%s</dd><dt>Good for</dt><dd>%s</dd>"
                 "<dt>Limitations</dt><dd>%s</dd></dl>" % (e(p["shows"]), e(p["read"]), e(p["good"]), e(p["limits"])))
        if p["layers"]:
            o.append("<p style='font-size:0.85em;color:#555'><b>Layers in this program:</b> %s</p>" % e(", ".join(p["layers"])))
        for img, cap in p["examples"]:
            if images and img in images:
                o.append("<div class='ex'><img src='%s' alt='%s'><div class='cap'><b>Example:</b> %s</div></div>"
                         % (images[img], e(img), e(cap)))
            elif images is None:
                o.append("<p class='cap'><b>Example (see the illustrated guide):</b> %s</p>" % e(cap))
        if p["links"]:
            o.append("<p><b>Official guides:</b></p><ul>%s</ul>" % "".join(
                "<li><a href='%s'>%s</a></li>" % (u, e(t)) for t, u in p["links"]))
        o.append("<p style='font-size:0.85em'><a href='#top'>Back to top</a></p></div>")
    o.append("<h2>Satellites</h2>")
    for s in GUIDE_SATELLITES:
        o.append("<div class='prod'><h3><a name='%s'></a>%s</h3><table>%s</table><p>%s</p><ul>%s</ul>"
                 "<p style='font-size:0.85em'><a href='#top'>Back to top</a></p></div>" % (
                     s["id"], e(s["name"]),
                     "".join("<tr><th>%s</th><td>%s</td></tr>" % (e(a), e(b)) for a, b in s["facts"]),
                     e(s["text"]), "".join("<li><a href='%s'>%s</a></li>" % (u, e(t)) for t, u in s["links"])))
    o.append("<h2>Image credits</h2><p>NASA Global Imagery Browse Services (GIBS) / NASA Worldview; EUMETSAT "
             "(EUMETView) - Meteosat images copyright EUMETSAT; NOAA / NESDIS / STAR (GOES); GeoColor: CIRA / NOAA; "
             "JMA (Himawari-9, via NASA GIBS); NASA / JAXA (GPM IMERG). Guide by Andrew Thornett - astronomy.me.uk.</p>")
    o.append("</body></html>")
    return "".join(o)


GUIDE_FILE = "Satellite_Guide_V1.3_081226.html"


def _find_near(name):
    here = [os.getcwd()]
    for f in (lambda: sys.argv[0], lambda: __file__):
        try:
            here.insert(0, os.path.dirname(os.path.abspath(f())))
        except Exception:
            pass
    for d in here:
        for sub in ("", "Manuals", os.path.join("..", "Manuals")):
            p = os.path.normpath(os.path.join(d, sub, name))
            if os.path.isfile(p):
                return p
    return None


def open_guide(layer=None, archive_dir=None):
    """Open the guide in the web browser at the entry for this layer. Uses the illustrated guide
    (Manuals folder) when it can be found, otherwise writes the built-in text guide."""
    import webbrowser, tempfile
    anchor = guide_anchor(layer) if layer else "top"
    path = _find_near(GUIDE_FILE)
    if not path:
        d = Archive(archive_dir or None).ensure()
        path = os.path.join(d, "Satellite_Guide_text_V1.3_081226.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(guide_html(None))
    url = "file:///" + os.path.abspath(path).replace("\\", "/").lstrip("/") + "#" + anchor
    # Windows drops '#anchor' when opening a file directly, so go through a tiny redirect page
    redirect = os.path.join(tempfile.gettempdir(), "SatWx_guide_open.html")
    with open(redirect, "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html><html><head><meta charset='utf-8'><meta http-equiv='refresh' content='0; url=%s'>"
                "<script>location.replace(%r);</script></head><body><a href='%s'>Open the guide</a></body></html>"
                % (url, url, url))
    webbrowser.open("file:///" + redirect.replace("\\", "/").lstrip("/"))
    return url


# ======================================================================
#  Satellite Weather Viewer 081226  -  Qt (PyQt5) user interface
# ======================================================================
try:
    from PyQt5 import QtCore, QtGui, QtWidgets
    from PyQt5.QtCore import pyqtSignal
    HAVE_QT = True
except Exception:                                   # GRC parser / no Qt installed
    HAVE_QT = False

    class _QtStub(object):
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            return _QtStub

    QtCore = QtGui = QtWidgets = _QtStub()

    def pyqtSignal(*a, **k):
        return None

import os, sys, json, threading, traceback, webbrowser
import datetime as _dt

SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".satellite_weather_viewer.json")


def pil_to_qimage(img):
    im = img.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    q = QtGui.QImage(data, im.size[0], im.size[1], 4 * im.size[0], QtGui.QImage.Format_RGBA8888)
    return q.copy()


class _Bridge(QtCore.QObject):
    """Runs callables on the Qt GUI thread (worker threads / GNU Radio threads emit this)."""
    call = pyqtSignal(object)

    def __init__(self):
        QtCore.QObject.__init__(self)
        self.call.connect(self._run)

    def _run(self, fn):
        try:
            fn()
        except Exception:
            traceback.print_exc()


class ImageView(QtWidgets.QScrollArea):
    moved = pyqtSignal(float, float)          # image pixel x, y

    def __init__(self, parent=None):
        QtWidgets.QScrollArea.__init__(self, parent)
        self.zoom = 0.0                        # 0 = fit to window
        self.qimg = None
        self._drag = None
        self.label = QtWidgets.QLabel()
        self.label.setAlignment(QtCore.Qt.AlignCenter)
        self.label.setMouseTracking(True)
        self.label.setStyleSheet("background:#101418;color:#9ab;")
        self.label.setText("No image yet - choose a source and press  Fetch")
        self.setWidget(self.label)
        self.setWidgetResizable(True)
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.label.installEventFilter(self)

    def set_image(self, qimg):
        self.qimg = qimg
        self.refresh()

    def set_zoom(self, z):
        self.zoom = z
        self.setWidgetResizable(z == 0.0)
        self.refresh()

    def current_scale(self):
        if not self.qimg or self.qimg.width() == 0:
            return 1.0
        if self.zoom > 0:
            return self.zoom
        vw = max(50, self.viewport().width() - 4)
        vh = max(50, self.viewport().height() - 4)
        return min(vw / float(self.qimg.width()), vh / float(self.qimg.height()))

    def refresh(self):
        if not self.qimg:
            return
        s = self.current_scale()
        pm = QtGui.QPixmap.fromImage(self.qimg)
        if abs(s - 1.0) > 1e-3:
            pm = pm.scaled(max(1, int(self.qimg.width() * s)), max(1, int(self.qimg.height() * s)),
                           QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        self.label.setPixmap(pm)
        if self.zoom > 0:
            self.label.resize(pm.size())

    def resizeEvent(self, e):
        QtWidgets.QScrollArea.resizeEvent(self, e)
        if getattr(self, "zoom", 1.0) == 0.0:
            self.refresh()

    def eventFilter(self, obj, ev):
        # QScrollArea also uses eventFilter internally - always hand events on to it
        try:
            self._image_events(obj, ev)
        except Exception:
            pass
        return QtWidgets.QScrollArea.eventFilter(self, obj, ev)

    def _image_events(self, obj, ev):
        if obj is getattr(self, "label", None) and getattr(self, "qimg", None) is not None:
            t = ev.type()
            if t == QtCore.QEvent.MouseMove:
                pm = self.label.pixmap()
                if pm is not None and not pm.isNull():
                    ox = (self.label.width() - pm.width()) / 2.0
                    oy = (self.label.height() - pm.height()) / 2.0
                    s = pm.width() / float(self.qimg.width())
                    x = (ev.pos().x() - ox) / s
                    y = (ev.pos().y() - oy) / s
                    if 0 <= x < self.qimg.width() and 0 <= y < self.qimg.height():
                        self.moved.emit(x, y)
                if self._drag is not None:
                    d = ev.globalPos() - self._drag
                    self._drag = ev.globalPos()
                    self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
                    self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            elif t == QtCore.QEvent.MouseButtonPress:
                self._drag = ev.globalPos()
            elif t == QtCore.QEvent.MouseButtonRelease:
                self._drag = None

    def wheelEvent(self, ev):
        if ev.modifiers() & QtCore.Qt.ControlModifier:
            s = self.current_scale()
            s = s * (1.25 if ev.angleDelta().y() > 0 else 0.8)
            self.set_zoom(max(0.05, min(16.0, s)))
            ev.accept()
        else:
            QtWidgets.QScrollArea.wheelEvent(self, ev)


def _dspin(lo, hi, val, step=0.1, dec=2, suffix=""):
    w = QtWidgets.QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setDecimals(dec)
    w.setSingleStep(step)
    w.setValue(val)
    if suffix:
        w.setSuffix(suffix)
    return w


def _ispin(lo, hi, val, step=1, suffix=""):
    w = QtWidgets.QSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setValue(val)
    if suffix:
        w.setSuffix(suffix)
    return w


def _dt_to_q(t):
    return QtCore.QDateTime(QtCore.QDate(t.year, t.month, t.day), QtCore.QTime(t.hour, t.minute), QtCore.Qt.UTC)


def _q_to_dt(q):
    d, t = q.date(), q.time()
    return _dt.datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), tzinfo=_dt.timezone.utc)


class HelpDialog(QtWidgets.QDialog):
    def __init__(self, html, docx_names=(), parent=None, title="Manual"):
        QtWidgets.QDialog.__init__(self, parent)
        self.setWindowTitle(title)
        self.resize(900, 760)
        lay = QtWidgets.QVBoxLayout(self)
        tb = QtWidgets.QTextBrowser()
        tb.setOpenExternalLinks(True)
        tb.setHtml("<p style='background:#fff3cd;border:1px solid #e0b000;padding:6px'><b>%s</b></p>"
                   % APP_DISCLAIMER + (html or "<p>Manual not found.</p>"))
        lay.addWidget(tb)
        row = QtWidgets.QHBoxLayout()
        self._docx = []
        for n in docx_names:
            p = find_file(n)
            if p:
                b = QtWidgets.QPushButton("Open Word manual: " + os.path.basename(p))
                b.clicked.connect(lambda _=False, p=p: open_path(p))
                row.addWidget(b)
        b = QtWidgets.QPushButton("Save manual as HTML...")
        b.clicked.connect(lambda: self._save(html))
        row.addWidget(b)
        row.addStretch(1)
        c = QtWidgets.QPushButton("Close")
        c.clicked.connect(self.accept)
        row.addWidget(c)
        lay.addLayout(row)

    def _save(self, html):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save manual", "Manual_081226.html", "HTML (*.html)")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(html)
            open_path(p)


def find_file(name):
    """Look for a manual next to the program, in ./Manuals and ../Manuals."""
    here = [os.getcwd()]
    try:
        here.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
    except Exception:
        pass
    try:
        here.insert(0, os.path.dirname(os.path.abspath(__file__)))
    except Exception:
        pass
    for d in here:
        for sub in ("", "Manuals", os.path.join("..", "Manuals")):
            p = os.path.normpath(os.path.join(d, sub, name))
            if os.path.isfile(p):
                return p
    return None


def open_path(p):
    try:
        if os.name == "nt":
            os.startfile(p)
        elif sys.platform == "darwin":
            os.system('open "%s"' % p)
        else:
            os.system('xdg-open "%s" >/dev/null 2>&1 &' % p)
    except Exception:
        webbrowser.open("file://" + os.path.abspath(p))


class SatWxViewer(QtWidgets.QWidget):
    """The complete viewer. Used by the standalone program and by the GNU Radio block."""
    new_frame = pyqtSignal(object)        # (path or '', meta) for GNU Radio output port

    def __init__(self, home_lat=51.48, home_lon=0.0, home_name="Home", archive_dir="",
                 source="", region="", manual_html="", manual_docx=(), parent=None):
        QtWidgets.QWidget.__init__(self, parent)
        self.setWindowTitle(APP_TITLE)
        self.bridge = _Bridge()
        self.archive = Archive(archive_dir or default_archive_dir())
        self.manual_html = manual_html
        self.manual_docx = tuple(manual_docx)
        self.frames = []          # list of [raw PIL image, meta]
        self.cache = {}           # index -> QImage (processed)
        self.idx = 0
        self.busy = False
        self.cancel = threading.Event()
        self.wms_layers = {}      # source -> list from capabilities
        self._dir = 1
        self._incoming = []
        self._arch_items = []
        self.play_timer = QtCore.QTimer(self)
        self.play_timer.timeout.connect(self._play_step)
        self.auto_timer = QtCore.QTimer(self)
        self.auto_timer.timeout.connect(self._auto_tick)
        self._build(home_lat, home_lon, home_name)
        self._load_settings()
        if source in SOURCES:
            self.cb_source.setCurrentText(source)
        if region in REGIONS:
            self.cb_region.setCurrentText(region)
        self.log("%s ready.  Archive folder: %s" % (APP_TITLE, self.archive.root))

    # ------------------------------------------------------------------ UI
    def _build(self, home_lat, home_lon, home_name):
        main = QtWidgets.QHBoxLayout(self)
        main.setContentsMargins(4, 4, 4, 4)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        main.addWidget(split)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setMinimumWidth(370)
        self.tabs.setMaximumWidth(520)
        split.addWidget(self.tabs)
        self._tab_source()
        self._tab_location(home_lat, home_lon, home_name)
        self._tab_time()
        self._tab_enhance()
        self._tab_archive()
        self._tab_auto()
        self._tab_info()

        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        bar = QtWidgets.QHBoxLayout()
        self.b_fetch = QtWidgets.QPushButton("Fetch")
        self.b_fetch.setStyleSheet("font-weight:bold;padding:4px 14px;")
        self.b_fetch.clicked.connect(self.fetch)
        self.b_stop = QtWidgets.QPushButton("Stop")
        self.b_stop.clicked.connect(self.stop)
        self.b_prev = QtWidgets.QPushButton("<")
        self.b_prev.clicked.connect(lambda: self.show_frame(self.idx - 1))
        self.b_play = QtWidgets.QPushButton("Play")
        self.b_play.clicked.connect(self.toggle_play)
        self.b_next = QtWidgets.QPushButton(">")
        self.b_next.clicked.connect(lambda: self.show_frame(self.idx + 1))
        self.sl_frame = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sl_frame.setRange(0, 0)
        self.sl_frame.valueChanged.connect(self.show_frame)
        self.cb_zoom = QtWidgets.QComboBox()
        self.cb_zoom.addItems(["Fit", "25%", "50%", "75%", "100%", "150%", "200%", "300%", "400%"])
        self.cb_zoom.currentTextChanged.connect(self._zoom_changed)
        self.b_save = QtWidgets.QPushButton("Save image")
        self.b_save.clicked.connect(self.save_image)
        self.b_gif = QtWidgets.QPushButton("Save GIF")
        self.b_gif.clicked.connect(self.save_gif)
        self.b_help = QtWidgets.QPushButton("Help / Manual")
        self.b_help.clicked.connect(self.show_help)
        self.b_sinfo = QtWidgets.QPushButton("Satellite info")
        self.b_sinfo.setToolTip("Satellite & Product Guide for the picture on screen")
        self.b_sinfo.clicked.connect(self.show_info)
        for w in (self.b_fetch, self.b_stop, self.b_prev, self.b_play, self.b_next):
            bar.addWidget(w)
        bar.addWidget(self.sl_frame, 1)
        bar.addWidget(QtWidgets.QLabel("Zoom"))
        for w in (self.cb_zoom, self.b_save, self.b_gif, self.b_sinfo, self.b_help):
            bar.addWidget(w)
        rl.addLayout(bar)
        self.view = ImageView()
        self.view.moved.connect(self._mouse_moved)
        rl.addWidget(self.view, 1)
        st = QtWidgets.QHBoxLayout()
        self.lbl_status = QtWidgets.QLabel("Ready")
        self.lbl_pos = QtWidgets.QLabel("")
        self.progress = QtWidgets.QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setValue(0)
        st.addWidget(self.lbl_status, 1)
        st.addWidget(self.lbl_pos)
        st.addWidget(self.progress)
        rl.addLayout(st)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        self.resize(1450, 900)

    def _form_tab(self, title):
        w = QtWidgets.QWidget()
        sa = QtWidgets.QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(w)
        self.tabs.addTab(sa, title)
        v = QtWidgets.QVBoxLayout(w)
        return v

    def _tab_source(self):
        v = self._form_tab("Source")
        g = QtWidgets.QGroupBox("Satellite data source")
        f = QtWidgets.QFormLayout(g)
        self.cb_source = QtWidgets.QComboBox()
        self.cb_source.addItems(SOURCES)
        self.cb_source.currentTextChanged.connect(self._source_changed)
        f.addRow("Source", self.cb_source)
        self.cb_layer = QtWidgets.QComboBox()
        self.cb_layer.setEditable(True)
        self.cb_layer.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.cb_layer.currentIndexChanged.connect(self._layer_changed)
        f.addRow("Layer / product", self.cb_layer)
        self.lbl_layer = QtWidgets.QLabel("")
        self.lbl_layer.setWordWrap(True)
        f.addRow("", self.lbl_layer)
        self.b_info = QtWidgets.QPushButton("Info - what this satellite / layer shows")
        self.b_info.setToolTip("Opens the Satellite & Product Guide in your web browser at the entry for this layer:\n"
                               "satellite, update rate, how to read the colours, example images, official guides")
        self.b_info.clicked.connect(self.show_info)
        f.addRow(self.b_info)
        self.cb_cad = QtWidgets.QComboBox()
        self.cb_cad.addItems(["Daily", "5 min", "10 min", "15 min", "30 min", "60 min"])
        f.addRow("Image cadence", self.cb_cad)
        self.b_caps = QtWidgets.QPushButton("Refresh full layer list from server")
        self.b_caps.clicked.connect(self.refresh_layers)
        f.addRow(self.b_caps)
        self.ed_filter = QtWidgets.QLineEdit()
        self.ed_filter.setPlaceholderText("filter layer list, e.g. infrared, true, precip")
        self.ed_filter.textChanged.connect(lambda *_: self._fill_layers(keep=True))
        f.addRow("Filter", self.ed_filter)
        self.cb_format = QtWidgets.QComboBox()
        self.cb_format.addItems(["image/jpeg", "image/png"])
        f.addRow("Download format", self.cb_format)
        v.addWidget(g)

        g2 = QtWidgets.QGroupBox("Custom WMS server")
        f2 = QtWidgets.QFormLayout(g2)
        self.ed_wms = QtWidgets.QLineEdit()
        self.ed_wms.setPlaceholderText("https://server/wms   (then Refresh layer list)")
        f2.addRow("Server URL", self.ed_wms)
        self.cb_wmsver = QtWidgets.QComboBox()
        self.cb_wmsver.addItems(["1.3.0", "1.1.1"])
        f2.addRow("WMS version", self.cb_wmsver)
        v.addWidget(g2)
        self.grp_wms = g2

        g3 = QtWidgets.QGroupBox("NOAA GOES (STAR CDN)")
        f3 = QtWidgets.QFormLayout(g3)
        self.cb_gsat = QtWidgets.QComboBox()
        self.cb_gsat.addItems(list(GOES_SATS.keys()))
        self.cb_gsat.currentTextChanged.connect(self._goes_sat_changed)
        f3.addRow("Satellite", self.cb_gsat)
        self.cb_gcov = QtWidgets.QComboBox()
        self.cb_gcov.addItems(["FD", "CONUS", "SECTOR"])
        self.cb_gcov.setToolTip("FD = full disk, CONUS = USA, SECTOR = regional sector")
        self.cb_gcov.currentTextChanged.connect(self._goes_cov_changed)
        f3.addRow("Coverage", self.cb_gcov)
        self.cb_gsec = QtWidgets.QComboBox()
        self.cb_gsec.setEditable(True)
        f3.addRow("Sector", self.cb_gsec)
        self.cb_gprod = QtWidgets.QComboBox()
        self.cb_gprod.setEditable(True)
        self.cb_gprod.addItems(GOES_PRODUCTS)
        f3.addRow("Product / band", self.cb_gprod)
        self.cb_gsize = QtWidgets.QComboBox()
        self.cb_gsize.setEditable(True)
        f3.addRow("Image size", self.cb_gsize)
        self.b_gscan = QtWidgets.QPushButton("Scan CDN for real sectors / products / sizes")
        self.b_gscan.clicked.connect(self.goes_scan)
        f3.addRow(self.b_gscan)
        b_ginfo = QtWidgets.QPushButton("Info - what this GOES product shows")
        b_ginfo.clicked.connect(self.show_info)
        f3.addRow(b_ginfo)
        v.addWidget(g3)
        self.grp_goes = g3
        v.addStretch(1)
        self._goes_sat_changed()
        self._goes_cov_changed()

    def _tab_location(self, home_lat, home_lon, home_name):
        v = self._form_tab("Location & size")
        g = QtWidgets.QGroupBox("Area (latitude / longitude box, WMS sources)")
        f = QtWidgets.QFormLayout(g)
        self.cb_region = QtWidgets.QComboBox()
        self.cb_region.addItems(list(REGIONS.keys()) + ["Custom box"])
        self.cb_region.currentTextChanged.connect(self._region_changed)
        f.addRow("Preset region", self.cb_region)
        self.sp_la0 = _dspin(-90, 90, 49.5, 0.5, 3, " °")
        self.sp_la1 = _dspin(-90, 90, 61.0, 0.5, 3, " °")
        self.sp_lo0 = _dspin(-180, 180, -11.5, 0.5, 3, " °")
        self.sp_lo1 = _dspin(-180, 180, 2.5, 0.5, 3, " °")
        f.addRow("South (min lat)", self.sp_la0)
        f.addRow("North (max lat)", self.sp_la1)
        f.addRow("West (min lon)", self.sp_lo0)
        f.addRow("East (max lon)", self.sp_lo1)
        for s in (self.sp_la0, self.sp_la1, self.sp_lo0, self.sp_lo1):
            s.valueChanged.connect(self._box_edited)
        v.addWidget(g)
        g2 = QtWidgets.QGroupBox("Or: centre point and span")
        f2 = QtWidgets.QFormLayout(g2)
        self.sp_clat = _dspin(-90, 90, home_lat, 0.5, 3, " °")
        self.sp_clon = _dspin(-180, 180, home_lon, 0.5, 3, " °")
        self.sp_slat = _dspin(0.1, 180, 8.0, 1, 2, " °")
        self.sp_slon = _dspin(0.1, 360, 12.0, 1, 2, " °")
        f2.addRow("Centre latitude", self.sp_clat)
        f2.addRow("Centre longitude", self.sp_clon)
        f2.addRow("Span north-south", self.sp_slat)
        f2.addRow("Span east-west", self.sp_slon)
        b = QtWidgets.QPushButton("Apply centre && span")
        b.clicked.connect(self._apply_centre)
        b2 = QtWidgets.QPushButton("Centre on home")
        b2.clicked.connect(self._centre_home)
        r = QtWidgets.QHBoxLayout()
        r.addWidget(b)
        r.addWidget(b2)
        f2.addRow(r)
        v.addWidget(g2)
        g3 = QtWidgets.QGroupBox("Image size (pixels)")
        f3 = QtWidgets.QFormLayout(g3)
        self.cb_size = QtWidgets.QComboBox()
        self.cb_size.addItems(["(custom)"] + SIZE_PRESETS)
        self.cb_size.currentTextChanged.connect(self._size_preset)
        f3.addRow("Preset", self.cb_size)
        self.sp_w = _ispin(64, 8192, 1280, 64)
        self.sp_h = _ispin(64, 8192, 960, 64)
        self.ck_auto_h = QtWidgets.QCheckBox("Height follows the box shape (no stretching)")
        self.ck_auto_h.setChecked(True)
        self.ck_auto_h.toggled.connect(lambda on: self.sp_h.setEnabled(not on))
        self.sp_h.setEnabled(False)
        f3.addRow("Width", self.sp_w)
        f3.addRow("Height", self.sp_h)
        f3.addRow(self.ck_auto_h)
        v.addWidget(g3)
        g4 = QtWidgets.QGroupBox("Home / observatory location (marker)")
        f4 = QtWidgets.QFormLayout(g4)
        self.ed_home = QtWidgets.QLineEdit(home_name)
        self.sp_hlat = _dspin(-90, 90, home_lat, 0.01, 4, " °")
        self.sp_hlon = _dspin(-180, 180, home_lon, 0.01, 4, " °")
        f4.addRow("Name", self.ed_home)
        f4.addRow("Latitude (N +)", self.sp_hlat)
        f4.addRow("Longitude (E +, W -)", self.sp_hlon)
        v.addWidget(g4)
        v.addStretch(1)

    def _tab_time(self):
        v = self._form_tab("Time & animation")
        g = QtWidgets.QGroupBox("Image time (UTC)")
        f = QtWidgets.QFormLayout(g)
        self.rb_latest = QtWidgets.QRadioButton("Latest available")
        self.rb_at = QtWidgets.QRadioButton("Specific date / time")
        self.rb_default = QtWidgets.QRadioButton("Server default (no TIME sent)")
        self.rb_latest.setChecked(True)
        f.addRow(self.rb_latest)
        f.addRow(self.rb_default)
        f.addRow(self.rb_at)
        self.dt_at = QtWidgets.QDateTimeEdit(_dt_to_q(utcnow() - _dt.timedelta(hours=1)))
        self.dt_at.setDisplayFormat("yyyy-MM-dd HH:mm 'UTC'")
        self.dt_at.setTimeSpec(QtCore.Qt.UTC)
        self.dt_at.setCalendarPopup(True)
        f.addRow("Date / time", self.dt_at)
        b = QtWidgets.QPushButton("Set to now")
        b.clicked.connect(lambda: self.dt_at.setDateTime(_dt_to_q(utcnow())))
        f.addRow(b)
        v.addWidget(g)
        g2 = QtWidgets.QGroupBox("Animation / time-lapse")
        f2 = QtWidgets.QFormLayout(g2)
        self.sp_frames = _ispin(1, 500, 1)
        self.sp_frames.setToolTip("1 = single image.  More = a loop ending at the chosen time")
        f2.addRow("Number of frames", self.sp_frames)
        self.sp_step = _ispin(5, 525600, 30, 5, " min")
        self.sp_step.setToolTip("Time between frames (daily layers: use 1440 = 1 day)")
        f2.addRow("Step between frames", self.sp_step)
        self.sp_delay = _ispin(30, 5000, 400, 10, " ms")
        self.sp_delay.valueChanged.connect(lambda val: self.play_timer.setInterval(val))
        f2.addRow("Playback speed", self.sp_delay)
        self.ck_rock = QtWidgets.QCheckBox("Rock back and forth instead of looping")
        f2.addRow(self.ck_rock)
        self.sp_pause = _ispin(0, 10000, 1000, 100, " ms")
        f2.addRow("Pause on last frame", self.sp_pause)
        self.ck_skip = QtWidgets.QCheckBox("Skip missing frames instead of stopping")
        self.ck_skip.setChecked(True)
        f2.addRow(self.ck_skip)
        v.addWidget(g2)
        v.addStretch(1)

    def _tab_enhance(self):
        v = self._form_tab("Enhance & overlays")
        g = QtWidgets.QGroupBox("Image enhancement (applied instantly, no re-download)")
        f = QtWidgets.QFormLayout(g)
        self.sp_bri = _dspin(0.1, 4, 1.0, 0.05)
        self.sp_con = _dspin(0.1, 4, 1.0, 0.05)
        self.sp_sat = _dspin(0.0, 4, 1.0, 0.05)
        self.sp_shp = _dspin(0.0, 4, 1.0, 0.1)
        self.sp_gam = _dspin(0.2, 4, 1.0, 0.05)
        f.addRow("Brightness", self.sp_bri)
        f.addRow("Contrast", self.sp_con)
        f.addRow("Colour saturation", self.sp_sat)
        f.addRow("Sharpness", self.sp_shp)
        f.addRow("Gamma", self.sp_gam)
        self.cb_pal = QtWidgets.QComboBox()
        self.cb_pal.addItems(PALETTES)
        f.addRow("Colour palette", self.cb_pal)
        self.ck_autoc = QtWidgets.QCheckBox("Auto contrast")
        self.ck_eq = QtWidgets.QCheckBox("Histogram equalise")
        f.addRow(self.ck_autoc)
        f.addRow(self.ck_eq)
        b = QtWidgets.QPushButton("Reset enhancement")
        b.clicked.connect(self._reset_enh)
        f.addRow(b)
        v.addWidget(g)

        gk = QtWidgets.QGroupBox("Colour distribution && colour key")
        fk = QtWidgets.QFormLayout(gk)
        row = QtWidgets.QHBoxLayout()
        lb = QtWidgets.QLabel("Blue")
        lb.setStyleSheet("color:#1f4fd8;font-weight:bold;")
        lr = QtWidgets.QLabel("Red")
        lr.setStyleSheet("color:#d82020;font-weight:bold;")
        self.sl_bal = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sl_bal.setRange(-100, 100)
        self.sl_bal.setValue(0)
        self.sl_bal.setTickInterval(25)
        self.sl_bal.setTickPosition(QtWidgets.QSlider.TicksBelow)
        self.sl_bal.setToolTip("Moves the colours of the palette towards its blue (start) or red (end).\n"
                               "0 = even spread.  Applied instantly; the colour key follows.")
        self.lbl_bal = QtWidgets.QLabel("0")
        self.lbl_bal.setMinimumWidth(34)
        row.addWidget(lb)
        row.addWidget(self.sl_bal, 1)
        row.addWidget(lr)
        row.addWidget(self.lbl_bal)
        fk.addRow("Colour balance", row)
        self.sp_plow = _ispin(0, 254, 0)
        self.sp_plow.setToolTip("Image brightness that gets the first (blue) palette colour")
        self.sp_phigh = _ispin(1, 255, 255)
        self.sp_phigh.setToolTip("Image brightness that gets the last (red) palette colour")
        fk.addRow("Palette starts at brightness", self.sp_plow)
        fk.addRow("Palette ends at brightness", self.sp_phigh)
        self.ck_prev = QtWidgets.QCheckBox("Reverse palette (swap red and blue)")
        fk.addRow(self.ck_prev)
        b2 = QtWidgets.QPushButton("Even colour spread (reset)")
        b2.clicked.connect(self._reset_dist)
        fk.addRow(b2)
        self.ck_key = QtWidgets.QCheckBox("Show colour key with the image")
        self.ck_key.setChecked(True)
        fk.addRow(self.ck_key)
        self.cb_keypos = QtWidgets.QComboBox()
        self.cb_keypos.addItems(KEY_POSITIONS)
        fk.addRow("Key position", self.cb_keypos)
        self.ck_keysrv = QtWidgets.QCheckBox("Use official NASA legend when available")
        self.ck_keysrv.setChecked(True)
        self.ck_keysrv.setToolTip("Shown only while the palette is 'None' (colours as received)")
        fk.addRow(self.ck_keysrv)
        v.addWidget(gk)
        self._bal_timer = QtCore.QTimer(self)
        self._bal_timer.setSingleShot(True)
        self._bal_timer.timeout.connect(self._reprocess)
        self.sl_bal.valueChanged.connect(self._bal_changed)

        g2 = QtWidgets.QGroupBox("Overlays")
        f2 = QtWidgets.QFormLayout(g2)
        self.ck_coast = QtWidgets.QCheckBox("Coastlines (downloaded with image)")
        self.ck_coast.setChecked(True)
        self.ck_border = QtWidgets.QCheckBox("Borders, roads && rivers (downloaded)")
        self.ck_labels = QtWidgets.QCheckBox("Place-name labels (downloaded)")
        f2.addRow(self.ck_coast)
        f2.addRow(self.ck_border)
        f2.addRow(self.ck_labels)
        self.sp_grid = _dspin(0, 90, 5, 0.5, 1, " °")
        self.sp_grid.setToolTip("Latitude/longitude grid spacing, 0 = off")
        f2.addRow("Lat/lon grid", self.sp_grid)
        self.ck_home = QtWidgets.QCheckBox("Home marker")
        self.ck_home.setChecked(True)
        self.ck_caption = QtWidgets.QCheckBox("Caption (source, layer, time)")
        self.ck_caption.setChecked(True)
        f2.addRow(self.ck_home)
        f2.addRow(self.ck_caption)
        self.b_gcol = QtWidgets.QPushButton("Grid colour")
        self.b_gcol.clicked.connect(lambda: self._pick_colour("grid"))
        self.b_mcol = QtWidgets.QPushButton("Marker colour")
        self.b_mcol.clicked.connect(lambda: self._pick_colour("marker"))
        r = QtWidgets.QHBoxLayout()
        r.addWidget(self.b_gcol)
        r.addWidget(self.b_mcol)
        f2.addRow(r)
        v.addWidget(g2)
        v.addStretch(1)
        self.grid_colour = (255, 255, 0, 150)
        self.marker_colour = (255, 40, 40, 255)
        for w in (self.sp_bri, self.sp_con, self.sp_sat, self.sp_shp, self.sp_gam, self.sp_grid,
                  self.sp_plow, self.sp_phigh):
            w.valueChanged.connect(self._reprocess)
        for w in (self.ck_autoc, self.ck_eq, self.ck_home, self.ck_caption, self.ck_prev, self.ck_key,
                  self.ck_keysrv):
            w.toggled.connect(self._reprocess)
        self.cb_pal.currentTextChanged.connect(self._reprocess)
        self.cb_keypos.currentTextChanged.connect(self._reprocess)

    def _bal_changed(self, v):
        self.lbl_bal.setText("%+d" % v if v else "0")
        self._bal_timer.start(120)          # redraw shortly after the slider stops moving

    def _reset_dist(self):
        self.sl_bal.setValue(0)
        self.sp_plow.setValue(0)
        self.sp_phigh.setValue(255)
        self.ck_prev.setChecked(False)

    def _tab_archive(self):
        v = self._form_tab("Archive (offline)")
        g = QtWidgets.QGroupBox("Archive folder")
        f = QtWidgets.QFormLayout(g)
        r = QtWidgets.QHBoxLayout()
        self.ed_arch = QtWidgets.QLineEdit(self.archive.root)
        self.ed_arch.editingFinished.connect(self._arch_dir_changed)
        b = QtWidgets.QPushButton("...")
        b.setMaximumWidth(30)
        b.clicked.connect(self._browse_arch)
        r.addWidget(self.ed_arch)
        r.addWidget(b)
        f.addRow("Folder", r)
        self.ck_autosave = QtWidgets.QCheckBox("Save every downloaded image into the archive")
        self.ck_offline = QtWidgets.QCheckBox("OFFLINE mode - use archive only, no internet")
        self.ck_offline.setStyleSheet("color:#c60;")
        f.addRow(self.ck_autosave)
        f.addRow(self.ck_offline)
        v.addWidget(g)

        g2 = QtWidgets.QGroupBox("Build an offline archive (bulk download)")
        f2 = QtWidgets.QFormLayout(g2)
        self.lst_batch = QtWidgets.QListWidget()
        self.lst_batch.setMaximumHeight(140)
        f2.addRow(QtWidgets.QLabel("Tick the layers to download (current source):"))
        f2.addRow(self.lst_batch)
        self.dt_b0 = QtWidgets.QDateTimeEdit(_dt_to_q(utcnow() - _dt.timedelta(hours=12)))
        self.dt_b1 = QtWidgets.QDateTimeEdit(_dt_to_q(utcnow() - _dt.timedelta(hours=1)))
        for d in (self.dt_b0, self.dt_b1):
            d.setDisplayFormat("yyyy-MM-dd HH:mm 'UTC'")
            d.setTimeSpec(QtCore.Qt.UTC)
            d.setCalendarPopup(True)
        f2.addRow("From", self.dt_b0)
        f2.addRow("To", self.dt_b1)
        self.sp_bstep = _ispin(5, 525600, 60, 5, " min")
        f2.addRow("Every", self.sp_bstep)
        self.lbl_bcount = QtWidgets.QLabel("")
        f2.addRow(self.lbl_bcount)
        r2 = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Count images")
        b.clicked.connect(self._batch_count)
        b2 = QtWidgets.QPushButton("Start download to archive")
        b2.setStyleSheet("font-weight:bold;")
        b2.clicked.connect(self.batch_download)
        r2.addWidget(b)
        r2.addWidget(b2)
        f2.addRow(r2)
        v.addWidget(g2)

        g3 = QtWidgets.QGroupBox("Browse the archive (works offline)")
        f3 = QtWidgets.QVBoxLayout(g3)
        r3 = QtWidgets.QHBoxLayout()
        self.ed_afilter = QtWidgets.QLineEdit()
        self.ed_afilter.setPlaceholderText("filter: layer, region, date ...")
        b = QtWidgets.QPushButton("Refresh")
        b.clicked.connect(self.archive_refresh)
        self.ed_afilter.returnPressed.connect(self.archive_refresh)
        r3.addWidget(self.ed_afilter)
        r3.addWidget(b)
        f3.addLayout(r3)
        self.lst_arch = QtWidgets.QListWidget()
        self.lst_arch.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.lst_arch.itemDoubleClicked.connect(lambda _: self.archive_show())
        f3.addWidget(self.lst_arch, 1)
        r4 = QtWidgets.QGridLayout()
        bs = [("Show / animate selected", self.archive_show), ("Select all", self.lst_arch.selectAll),
              ("Export HTML viewer", self.archive_html), ("Pack archive to ZIP", self.archive_zip),
              ("Open archive folder", lambda: open_path(self.archive.ensure())),
              ("Archive size", self._arch_size)]
        for i, (t, fn) in enumerate(bs):
            bb = QtWidgets.QPushButton(t)
            bb.clicked.connect(fn)
            r4.addWidget(bb, i // 2, i % 2)
        f3.addLayout(r4)
        v.addWidget(g3, 1)

    def _tab_auto(self):
        v = self._form_tab("Auto")
        g = QtWidgets.QGroupBox("Automatic refresh")
        f = QtWidgets.QFormLayout(g)
        self.ck_auto = QtWidgets.QCheckBox("Re-fetch automatically")
        self.ck_auto.toggled.connect(self._auto_toggled)
        f.addRow(self.ck_auto)
        self.sp_auto = _ispin(1, 1440, 15, 1, " min")
        self.sp_auto.valueChanged.connect(lambda *_: self._auto_toggled(self.ck_auto.isChecked()))
        f.addRow("Every", self.sp_auto)
        self.ck_latest_copy = QtWidgets.QCheckBox("Also write the newest image to a fixed file")
        f.addRow(self.ck_latest_copy)
        r = QtWidgets.QHBoxLayout()
        self.ed_latest = QtWidgets.QLineEdit(os.path.join(self.archive.root, "latest.png"))
        b = QtWidgets.QPushButton("...")
        b.setMaximumWidth(30)
        b.clicked.connect(self._browse_latest)
        r.addWidget(self.ed_latest)
        r.addWidget(b)
        f.addRow("Fixed file", r)
        f.addRow(QtWidgets.QLabel("Tip: the fixed file can be picked up by a web page,\n"
                                  "OBS overlay or another program."))
        v.addWidget(g)
        g2 = QtWidgets.QGroupBox("Settings")
        f2 = QtWidgets.QVBoxLayout(g2)
        b1 = QtWidgets.QPushButton("Save settings now")
        b1.clicked.connect(self._save_settings)
        b2 = QtWidgets.QPushButton("Clear download cache")
        b2.clicked.connect(lambda: (clear_cache(), self.log("Download cache cleared")))
        f2.addWidget(b1)
        f2.addWidget(b2)
        v.addWidget(g2)
        v.addStretch(1)

    def _tab_info(self):
        v = self._form_tab("Info / log")
        self.ed_url = QtWidgets.QLineEdit()
        self.ed_url.setReadOnly(True)
        v.addWidget(QtWidgets.QLabel("Last request URL:"))
        v.addWidget(self.ed_url)
        r = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Copy URL")
        b.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(self.ed_url.text()))
        b2 = QtWidgets.QPushButton("Open URL in browser")
        b2.clicked.connect(lambda: self.ed_url.text() and webbrowser.open(self.ed_url.text()))
        r.addWidget(b)
        r.addWidget(b2)
        v.addLayout(r)
        self.txt_meta = QtWidgets.QPlainTextEdit()
        self.txt_meta.setReadOnly(True)
        self.txt_meta.setMaximumHeight(170)
        v.addWidget(QtWidgets.QLabel("Current frame details:"))
        v.addWidget(self.txt_meta)
        v.addWidget(QtWidgets.QLabel("Log:"))
        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(2000)
        v.addWidget(self.txt_log, 1)

    # --------------------------------------------------------- UI events
    def log(self, msg):
        line = "%s  %s" % (utcnow().strftime("%H:%M:%S"), msg)
        self.txt_log.appendPlainText(line)
        self.lbl_status.setText(msg[:160])

    def _source_changed(self, *_):
        src = self.cb_source.currentText()
        kind = SOURCE_INFO[src]["kind"]
        self.grp_goes.setVisible(kind == "goes")
        self.grp_wms.setVisible(src == SOURCE_CUSTOM)
        for w in (self.cb_layer, self.b_caps, self.ed_filter, self.cb_cad, self.cb_format):
            w.setEnabled(kind == "wms")
        self._fill_layers()

    def _fill_layers(self, keep=False):
        src = self.cb_source.currentText()
        old = self.cb_layer.currentData() or self.cb_layer.currentText()
        items = [(n, d, c) for (n, d, c, lat) in layer_list(src)]
        names = set(n for n, d, c in items)
        for n, title, dflt, ext in self.wms_layers.get(src, []):
            if n not in names:
                items.append((n, title, cadence_from_extent(ext)))
        flt = self.ed_filter.text().strip().lower()
        if flt:
            items = [x for x in items if flt in (x[0] + " " + x[1]).lower()]
        self.cb_layer.blockSignals(True)
        self.cb_layer.clear()
        self._layer_cad = {}
        for n, d, c in items:
            self.cb_layer.addItem("%s  -  %s" % (d, n) if d and d != n else n, n)
            self._layer_cad[n] = c
        self.cb_layer.blockSignals(False)
        if keep and old:
            i = self.cb_layer.findData(old)
            if i >= 0:
                self.cb_layer.setCurrentIndex(i)
        self._layer_changed()
        self.lst_batch.clear()
        for n, d, c in items:
            it = QtWidgets.QListWidgetItem(n)
            it.setToolTip(d)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Unchecked)
            self.lst_batch.addItem(it)

    def current_layer(self):
        d = self.cb_layer.currentData()
        if d and self.cb_layer.currentText() == self.cb_layer.itemText(self.cb_layer.currentIndex()):
            return d
        return self.cb_layer.currentText().split("  -  ")[-1].strip()

    def _layer_changed(self, *_):
        n = self.current_layer()
        c = getattr(self, "_layer_cad", {}).get(n, 0)
        self.cb_cad.setCurrentText({0: "Daily", 5: "5 min", 10: "10 min", 15: "15 min",
                                    30: "30 min", 60: "60 min"}.get(c, "Daily"))
        li = layer_info(self.cb_source.currentText(), n)
        self.lbl_layer.setText(li[1] if li[1] != n else "")
        if c == 0:
            self.sp_step.setValue(1440)
        elif self.sp_step.value() < c or self.sp_step.value() == 1440:
            self.sp_step.setValue(max(c, 30))

    def _cadence(self):
        t = self.cb_cad.currentText()
        return 0 if t == "Daily" else int(t.split()[0])

    def _goes_sat_changed(self, *_):
        sat = GOES_SATS[self.cb_gsat.currentText()][0]
        self.cb_gsec.clear()
        self.cb_gsec.addItems(GOES_SECTORS.get(sat, []))

    def _goes_cov_changed(self, *_):
        cov = self.cb_gcov.currentText()
        self.cb_gsize.clear()
        self.cb_gsize.addItems(GOES_SIZES[cov])
        self.cb_gsize.setCurrentIndex(min(2, self.cb_gsize.count() - 1))
        self.cb_gsec.setEnabled(cov == "SECTOR")

    def _region_changed(self, name):
        if name in REGIONS:
            la0, lo0, la1, lo1 = REGIONS[name]
            self._set_box(la0, lo0, la1, lo1, keep_name=True)

    def _set_box(self, la0, lo0, la1, lo1, keep_name=False):
        for s, val in ((self.sp_la0, la0), (self.sp_lo0, lo0), (self.sp_la1, la1), (self.sp_lo1, lo1)):
            s.blockSignals(True)
            s.setValue(val)
            s.blockSignals(False)
        if not keep_name:
            self.cb_region.blockSignals(True)
            self.cb_region.setCurrentText("Custom box")
            self.cb_region.blockSignals(False)

    def _box_edited(self, *_):
        self.cb_region.blockSignals(True)
        self.cb_region.setCurrentText("Custom box")
        self.cb_region.blockSignals(False)

    def _apply_centre(self):
        self._set_box(*region_from_centre(self.sp_clat.value(), self.sp_clon.value(),
                                          self.sp_slat.value(), self.sp_slon.value()))

    def _centre_home(self):
        self.sp_clat.setValue(self.sp_hlat.value())
        self.sp_clon.setValue(self.sp_hlon.value())
        self._apply_centre()

    def _size_preset(self, t):
        if "x" in t:
            w, h = [int(x) for x in t.split("x")]
            self.sp_w.setValue(w)
            self.sp_h.setValue(h)
            self.ck_auto_h.setChecked(False)

    def _zoom_changed(self, t):
        self.view.set_zoom(0.0 if t == "Fit" else float(t.rstrip("%")) / 100.0)

    def _reset_enh(self):
        for s in (self.sp_bri, self.sp_con, self.sp_sat, self.sp_shp, self.sp_gam):
            s.setValue(1.0)
        self.cb_pal.setCurrentIndex(0)
        self.ck_autoc.setChecked(False)
        self.ck_eq.setChecked(False)

    def _pick_colour(self, which):
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(*(self.grid_colour if which == "grid"
                                                           else self.marker_colour)), self,
                                            "Choose colour", QtWidgets.QColorDialog.ShowAlphaChannel)
        if c.isValid():
            v = (c.red(), c.green(), c.blue(), c.alpha())
            if which == "grid":
                self.grid_colour = v
            else:
                self.marker_colour = v
            self._reprocess()

    def _browse_arch(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Archive folder", self.ed_arch.text())
        if d:
            self.ed_arch.setText(d)
            self._arch_dir_changed()

    def _arch_dir_changed(self):
        self.archive = Archive(self.ed_arch.text().strip() or default_archive_dir())
        self.log("Archive folder: " + self.archive.root)

    def _browse_latest(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Fixed output file", self.ed_latest.text(),
                                                     "Images (*.png *.jpg)")
        if p:
            self.ed_latest.setText(p)

    def _mouse_moved(self, x, y):
        if not self.frames:
            return
        img, meta = self.frames[self.idx]
        ll = px_to_latlon(x, y, meta.get("georef"), img.size[0], img.size[1])
        if ll:
            self.lbl_pos.setText("Lat %.3f°  Lon %.3f°   (x %d, y %d)" % (ll[0], ll[1], x, y))
        else:
            self.lbl_pos.setText("x %d, y %d" % (x, y))

    # ------------------------------------------------------- requests
    def build_request(self, t=None):
        src = self.cb_source.currentText()
        bbox = (self.sp_la0.value(), self.sp_lo0.value(), self.sp_la1.value(), self.sp_lo1.value())
        if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
            raise ValueError("South must be less than North and West less than East")
        h = 0 if self.ck_auto_h.isChecked() else self.sp_h.value()
        gname = self.cb_gsat.currentText()
        reg = self.cb_region.currentText()
        if reg == "Custom box":
            reg = "box_%.1f_%.1f_%.1f_%.1f" % bbox
        return make_request(source=src, layer=self.current_layer(), region=reg, bbox=bbox,
                            width=self.sp_w.value(), height=h, time=t, cadence=self._cadence(),
                            format=self.cb_format.currentText(),
                            wms_url=self.ed_wms.text().strip() if src == SOURCE_CUSTOM else "",
                            wms_version=self.cb_wmsver.currentText() if src == SOURCE_CUSTOM else "1.3.0",
                            coastlines=self.ck_coast.isChecked(), borders=self.ck_border.isChecked(),
                            labels=self.ck_labels.isChecked(),
                            goes_sat=GOES_SATS[gname][0], goes_sat_lon=GOES_SATS[gname][1],
                            goes_coverage=self.cb_gcov.currentText(), goes_sector=self.cb_gsec.currentText(),
                            goes_product=self.cb_gprod.currentText(), goes_size=self.cb_gsize.currentText())

    def _snapshot(self):
        """Read every setting on the GUI thread; the worker thread uses only this dict."""
        mode = "at" if self.rb_at.isChecked() else ("default" if self.rb_default.isChecked() else "latest")
        return {"base": self.build_request(), "n": self.sp_frames.value(), "step": self.sp_step.value(),
                "mode": mode, "at": _q_to_dt(self.dt_at.dateTime()), "offline": self.ck_offline.isChecked()}


    # --------------------------------------------------------- actions
    def fetch(self):
        if self.busy:
            self.log("Busy - press Stop first")
            return
        try:
            self.ed_url.setText(request_url(self.build_request()))
        except Exception as e:
            self.log("Settings error: %s" % e)
            return
        self._save_settings()
        self.stop_play()
        self.cancel.clear()
        self._set_busy(True)
        snap = self._snapshot()
        offline = snap["offline"]
        autosave = self.ck_autosave.isChecked()
        skip = self.ck_skip.isChecked()

        def work():
            got = []
            try:
                reqs = plan_requests(snap)
                total = len(reqs)
                self.bridge.call.emit(lambda: self.log("Fetching %d image(s)..." % total))
                for i, r in enumerate(reqs):
                    if self.cancel.is_set():
                        break
                    try:
                        if offline:
                            m = self.archive.find(r, r.get("time"))
                            if not m:
                                raise RuntimeError("not in archive")
                            img, meta = self.archive.load(m), m
                        else:
                            img, meta = fetch(r)
                            try:                    # fetch the official legend now (cached)
                                get_legend(meta.get("layer", ""), self.archive.root, True)
                            except Exception:
                                pass
                            if autosave:
                                meta["archived_path"] = self.archive.save(img, meta)
                        got.append([img, meta])
                        self.bridge.call.emit(lambda i=i, img=img, meta=meta, n=total:
                                              self._frame_arrived(i, img, meta, n))
                    except Exception as e:
                        msg = "Frame %d/%d (%s): %s" % (i + 1, total, str(r.get("time"))[:16], e)
                        self.bridge.call.emit(lambda msg=msg: self.log(msg))
                        if not skip:
                            break
            except Exception as e:
                msg = "Fetch failed: %s" % e
                self.bridge.call.emit(lambda: self.log(msg))
            self.bridge.call.emit(lambda: self._fetch_done(got))

        self._incoming = []
        threading.Thread(target=work, daemon=True).start()

    def _frame_arrived(self, i, img, meta, total):
        self._incoming.append([img, meta])
        self.progress.setValue(int(100 * (i + 1) / max(1, total)))
        if len(self._incoming) == 1:          # show the first one immediately
            self.frames = list(self._incoming)
            self.cache = {}
            self.sl_frame.setRange(0, 0)
            self.show_frame(0)
        if meta.get("warnings"):
            self.log("; ".join(meta["warnings"]))
        try:
            self.new_frame.emit((meta.get("archived_path", ""), meta))
        except Exception:
            pass

    def _fetch_done(self, got):
        try:
            self._show_batch(got)
        finally:
            self._set_busy(False)

    def _show_batch(self, got):
        if not got:
            self.log("No images received - see Info / log tab")
            return
        self.frames = got
        self.cache = {}
        self.sl_frame.blockSignals(True)
        self.sl_frame.setRange(0, len(got) - 1)
        self.sl_frame.blockSignals(False)
        self.show_frame(len(got) - 1)
        self.log("Received %d image(s)" % len(got))
        if self.ck_latest_copy.isChecked() and self.ed_latest.text().strip():
            try:
                self.processed(len(got) - 1).convert("RGB").save(self.ed_latest.text().strip())
            except Exception as e:
                self.log("Fixed-file save failed: %s" % e)
        if len(got) > 1:
            self.toggle_play(True)

    def _set_busy(self, on):
        self.busy = on
        self.b_fetch.setEnabled(not on)
        if not on:
            self.progress.setValue(100)
        else:
            self.progress.setValue(0)

    def stop(self):
        self.cancel.set()
        self.stop_play()
        self.log("Stopped")

    def processed(self, i):
        img, meta = self.frames[i]
        pal = self.cb_pal.currentText()
        low, high = self.sp_plow.value(), max(self.sp_plow.value() + 1, self.sp_phigh.value())
        im = enhance(img, self.sp_bri.value(), self.sp_con.value(), self.sp_sat.value(),
                     self.sp_shp.value(), self.sp_gam.value(), pal,
                     self.ck_autoc.isChecked(), self.ck_eq.isChecked(),
                     low, high, self.sl_bal.value(), self.ck_prev.isChecked())
        home = (self.sp_hlat.value(), self.sp_hlon.value()) if self.ck_home.isChecked() else None
        im = annotate(im, meta, self.sp_grid.value(), home, self.ed_home.text() or "Home",
                      self.ck_caption.isChecked(), self.grid_colour, self.marker_colour)
        if self.ck_key.isChecked():
            im = add_colour_key(im, meta, pal, low, high, self.sl_bal.value(), self.ck_prev.isChecked(),
                                self.cb_keypos.currentText(), self.ck_keysrv.isChecked(),
                                self.archive.root, allow_download=False)
        return im

    def show_frame(self, i):
        if not self.frames:
            return
        i = i % len(self.frames)
        self.idx = i
        if i not in self.cache:
            try:
                self.cache[i] = pil_to_qimage(self.processed(i))
            except Exception as e:
                self.log("Display error: %s" % e)
                return
        self.view.set_image(self.cache[i])
        self.sl_frame.blockSignals(True)
        self.sl_frame.setValue(i)
        self.sl_frame.blockSignals(False)
        meta = self.frames[i][1]
        self.txt_meta.setPlainText(json.dumps({k: v for k, v in meta.items() if k != "path"},
                                              indent=1, default=str))
        if meta.get("url"):
            self.ed_url.setText(meta["url"])
        self.lbl_status.setText("Frame %d/%d   %s   %s UTC" % (i + 1, len(self.frames), meta.get("layer", ""),
                                                           str(meta.get("time_utc", ""))[:16].replace("T", " ")))

    def _reprocess(self, *_):
        self.cache = {}
        if self.frames:
            self.show_frame(self.idx)

    def toggle_play(self, force=None):
        # button click passes False (Qt 'checked'); explicit start passes True
        on = True if force is True else (not self.play_timer.isActive())
        if on and len(self.frames) > 1:
            self.play_timer.start(self.sp_delay.value())
            self.b_play.setText("Pause")
        else:
            self.stop_play()

    def stop_play(self):
        self.play_timer.stop()
        self.b_play.setText("Play")

    def _play_step(self):
        n = len(self.frames)
        if n < 2:
            return self.stop_play()
        if self.ck_rock.isChecked():
            j = self.idx + self._dir
            if j >= n or j < 0:
                self._dir = -self._dir
                j = self.idx + self._dir
        else:
            j = (self.idx + 1) % n
        self.show_frame(j)
        last = (j == n - 1) or (self.ck_rock.isChecked() and j == 0)
        self.play_timer.setInterval(self.sp_delay.value() + (self.sp_pause.value() if last else 0))

    def save_image(self):
        if not self.frames:
            return
        meta = self.frames[self.idx][1]
        t = str(meta.get("time_utc", ""))[:16].replace(":", "").replace("-", "").replace("T", "_")
        name = "SatWx_%s_%s_%s.png" % (str(meta.get("layer", "img"))[:40], t, utcnow().strftime("%d%m%y"))
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save image", os.path.join(self.archive.ensure(), name),
                                                     "PNG (*.png);;JPEG (*.jpg)")
        if p:
            im = self.processed(self.idx)
            (im.convert("RGB") if p.lower().endswith((".jpg", ".jpeg")) else im).save(p)
            self.log("Saved " + p)

    def save_gif(self):
        if len(self.frames) < 1:
            return
        p, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save animation", os.path.join(self.archive.ensure(), "SatWx_loop_%s.gif" % utcnow().strftime("%d%m%y_%H%M")),
            "Animated GIF (*.gif)")
        if p:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                save_gif([self.processed(i) for i in range(len(self.frames))], p, self.sp_delay.value())
                self.log("Saved animation " + p)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

    def info_layer(self):
        """Layer of the picture on screen, else of the current selection."""
        if self.frames:
            return self.frames[self.idx][1].get("layer", "")
        if SOURCE_INFO[self.cb_source.currentText()]["kind"] == "goes":
            cov = self.cb_gcov.currentText()
            return "%s_%s_%s" % (GOES_SATS[self.cb_gsat.currentText()][0],
                                 cov if cov != "SECTOR" else self.cb_gsec.currentText(), self.cb_gprod.currentText())
        return self.current_layer()

    def show_info(self, *_):
        try:
            url = open_guide(self.info_layer(), self.archive.root)
            self.log("Satellite guide opened: " + url)
        except Exception as e:
            self.log("Could not open the satellite guide: %s" % e)

    def show_help(self):
        HelpDialog(self.manual_html, self.manual_docx, self, APP_TITLE + " - Manual").exec_()

    # ------------------------------------------------------------- server queries
    def refresh_layers(self):
        src = self.cb_source.currentText()
        url = self.ed_wms.text().strip() if src == SOURCE_CUSTOM else SOURCE_INFO[src]["url"]
        ver = self.cb_wmsver.currentText() if src == SOURCE_CUSTOM else "1.3.0"
        if not url:
            self.log("Enter the custom WMS server URL first")
            return
        if self.ck_offline.isChecked():
            self.log("Offline mode - cannot query server")
            return
        self.log("Asking %s for its layer list (large for NASA GIBS - please wait)..." % url)

        def work():
            try:
                caps = wms_capabilities(url, ver)

                def done():
                    self.wms_layers[src] = caps
                    self._fill_layers(keep=True)
                    self.log("%d layers available from server" % len(caps))
                self.bridge.call.emit(done)
            except Exception as e:
                msg = "Layer list failed: %s" % e
                self.bridge.call.emit(lambda: self.log(msg))
        threading.Thread(target=work, daemon=True).start()

    def goes_scan(self):
        sat = GOES_SATS[self.cb_gsat.currentText()][0]
        cov = self.cb_gcov.currentText()
        sec = self.cb_gsec.currentText()
        prod = self.cb_gprod.currentText()
        self.log("Scanning NOAA CDN for %s..." % sat)

        def work():
            res = {}
            try:
                if cov == "SECTOR":
                    res["sectors"] = list_subdirs("%s/%s/ABI/SECTOR/" % (GOES_CDN, sat))
                    base = "%s/%s/ABI/SECTOR/%s/" % (GOES_CDN, sat, sec)
                else:
                    base = "%s/%s/ABI/%s/" % (GOES_CDN, sat, cov)
                res["products"] = list_subdirs(base)
                res["sizes"] = goes_list_sizes(sat, cov, sec, prod)
            except Exception as e:
                res["error"] = str(e)

            def done():
                if "error" in res:
                    self.log("Scan failed: " + res["error"])
                for key, cb in (("sectors", self.cb_gsec), ("products", self.cb_gprod), ("sizes", self.cb_gsize)):
                    if res.get(key):
                        cur = cb.currentText()
                        cb.clear()
                        cb.addItems(res[key])
                        if cur in res[key]:
                            cb.setCurrentText(cur)
                self.log("Scan: %d sectors, %d products, %d sizes" % (len(res.get("sectors", [])),
                                                                     len(res.get("products", [])),
                                                                     len(res.get("sizes", []))))
            self.bridge.call.emit(done)
        threading.Thread(target=work, daemon=True).start()

    # -------------------------------------------------------------- archive
    def _batch_reqs(self):
        base = self.build_request()
        if SOURCE_INFO[base["source"]]["kind"] == "goes":
            return None
        layers = [self.lst_batch.item(i).text() for i in range(self.lst_batch.count())
                  if self.lst_batch.item(i).checkState() == QtCore.Qt.Checked]
        if not layers:
            layers = [base["layer"]]
        reqs = batch_requests(base, layers, _q_to_dt(self.dt_b0.dateTime()), _q_to_dt(self.dt_b1.dateTime()),
                              self.sp_bstep.value())
        for r in reqs:
            if r["cadence"] == 0 and r["layer"] in getattr(self, "_layer_cad", {}):
                r["cadence"] = self._layer_cad[r["layer"]]
        return reqs

    def _batch_count(self):
        try:
            reqs = self._batch_reqs()
            if reqs is None:
                self.lbl_bcount.setText("GOES: all time-stamped images on the CDN for the chosen product")
            else:
                self.lbl_bcount.setText("%d images will be downloaded" % len(reqs))
        except Exception as e:
            self.lbl_bcount.setText(str(e))

    def batch_download(self):
        if self.busy:
            self.log("Busy - press Stop first")
            return
        if self.ck_offline.isChecked():
            self.log("Untick OFFLINE mode to download")
            return
        try:
            reqs = self._batch_reqs()
            if reqs is None:                       # GOES: everything on the CDN in range
                base = self.build_request()
                t0, t1 = _q_to_dt(self.dt_b0.dateTime()), _q_to_dt(self.dt_b1.dateTime())
                hist = goes_list_times(base["goes_sat"], base["goes_coverage"], base["goes_sector"],
                                       base["goes_product"], base["goes_size"])
                stride = max(1, int(round(self.sp_bstep.value() / 10.0)))
                reqs = [dict(base, time=t, goes_url=u) for t, u in hist if t0 <= t <= t1][::stride]
        except Exception as e:
            self.log("Archive job error: %s" % e)
            return
        if not reqs:
            self.log("Nothing to download in that range")
            return
        if len(reqs) > 300 and QtWidgets.QMessageBox.question(
                self, "Large download", "%d images - continue?" % len(reqs)) != QtWidgets.QMessageBox.Yes:
            return
        self.cancel.clear()
        self._set_busy(True)
        arch = self.archive
        self.log("Archive job: %d images to %s" % (len(reqs), arch.root))

        def work():
            ok = bad = 0
            for i, r in enumerate(reqs):
                if self.cancel.is_set():
                    break
                try:
                    img, meta = fetch(r)
                    arch.save(img, meta)
                    ok += 1
                except Exception as e:
                    bad += 1
                    msg = "  %s %s: %s" % (r.get("layer"), str(r.get("time"))[:16], e)
                    self.bridge.call.emit(lambda msg=msg: self.log(msg))
                pct = int(100 * (i + 1) / len(reqs))
                self.bridge.call.emit(lambda pct=pct: self.progress.setValue(pct))
            try:
                arch.export_html()
            except Exception:
                pass

            def done():
                self._set_busy(False)
                self.log("Archive job finished: %d saved, %d failed. index.html updated." % (ok, bad))
                self.archive_refresh()
            self.bridge.call.emit(done)
        threading.Thread(target=work, daemon=True).start()

    def archive_refresh(self):
        self.lst_arch.clear()
        self._arch_items = self.archive.items(text=self.ed_afilter.text().strip() or None)
        for m in self._arch_items:
            it = QtWidgets.QListWidgetItem("%s  %s  %s  %sx%s" % (str(m.get("time_utc", ""))[:16].replace("T", " "),
                                                                 m.get("layer"), m.get("region"),
                                                                 m.get("width"), m.get("height")))
            it.setToolTip(m["path"])
            self.lst_arch.addItem(it)
        self.log("Archive: %d images" % len(self._arch_items))

    def archive_show(self):
        rows = sorted(set(i.row() for i in self.lst_arch.selectedIndexes()))
        if not rows:
            return
        items = getattr(self, "_arch_items", [])
        frames = []
        for r in rows:
            try:
                frames.append([self.archive.load(items[r]), items[r]])
            except Exception as e:
                self.log("Cannot open %s: %s" % (items[r].get("path"), e))
        if frames:
            self.stop_play()
            self.frames = frames
            self.cache = {}
            self.sl_frame.setRange(0, len(frames) - 1)
            self.show_frame(0)
            if len(frames) > 1:
                self.toggle_play(True)

    def archive_html(self):
        try:
            p = self.archive.export_html()
            self.log("Offline HTML viewer written: " + p)
            open_path(p)
        except Exception as e:
            self.log("HTML export failed: %s" % e)

    def archive_zip(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            p = self.archive.pack_zip()
            self.log("Archive packed: " + p)
        except Exception as e:
            self.log("ZIP failed: %s" % e)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _arch_size(self):
        self.log("Archive %s: %d images, %.1f MB" % (self.archive.root, len(self.archive.items()),
                                                    self.archive.size_mb()))

    # -------------------------------------------------------------- auto
    def _auto_toggled(self, on):
        if on:
            self.auto_timer.start(self.sp_auto.value() * 60000)
            self.log("Auto refresh every %d min" % self.sp_auto.value())
        else:
            self.auto_timer.stop()

    def _auto_tick(self):
        if not self.busy:
            self.fetch()

    def external_command(self, cmd):
        """From GNU Radio message port (any thread)."""
        cmd = str(cmd).strip().lower()

        def run():
            if cmd in ("fetch", "refresh", "update"):
                self.fetch()
            elif cmd == "play":
                self.toggle_play(True)
            elif cmd == "stop":
                self.stop()
            elif cmd.startswith("region:"):
                self.cb_region.setCurrentText(cmd.split(":", 1)[1].strip().title())
        self.bridge.call.emit(run)

    # ------------------------------------------------------------ settings
    def _widgets(self):
        return {"source": self.cb_source, "layer": self.cb_layer, "region": self.cb_region,
                "la0": self.sp_la0, "la1": self.sp_la1, "lo0": self.sp_lo0, "lo1": self.sp_lo1,
                "w": self.sp_w, "h": self.sp_h, "autoh": self.ck_auto_h, "home": self.ed_home,
                "hlat": self.sp_hlat, "hlon": self.sp_hlon, "frames": self.sp_frames, "step": self.sp_step,
                "delay": self.sp_delay, "bri": self.sp_bri, "con": self.sp_con, "sat": self.sp_sat,
                "shp": self.sp_shp, "gam": self.sp_gam, "pal": self.cb_pal, "bal": self.sl_bal,
                "plow": self.sp_plow, "phigh": self.sp_phigh, "prev": self.ck_prev, "key": self.ck_key,
                "keypos": self.cb_keypos, "keysrv": self.ck_keysrv, "coast": self.ck_coast,
                "border": self.ck_border, "labels": self.ck_labels, "grid": self.sp_grid,
                "homemark": self.ck_home, "caption": self.ck_caption, "arch": self.ed_arch,
                "autosave": self.ck_autosave, "wms": self.ed_wms, "gsat": self.cb_gsat,
                "gcov": self.cb_gcov, "gsec": self.cb_gsec, "gprod": self.cb_gprod, "gsize": self.cb_gsize,
                "fmt": self.cb_format, "latest": self.ed_latest}

    def _save_settings(self):
        d = {}
        for k, w in self._widgets().items():
            if isinstance(w, QtWidgets.QComboBox):
                d[k] = w.currentData() if k == "layer" else w.currentText()
            elif isinstance(w, QtWidgets.QCheckBox):
                d[k] = w.isChecked()
            elif isinstance(w, QtWidgets.QLineEdit):
                d[k] = w.text()
            else:
                d[k] = w.value()
        try:
            with open(SETTINGS_FILE, "w") as f:
                json.dump(d, f, indent=1)
        except Exception:
            pass

    def _load_settings(self):
        self._source_changed()
        try:
            with open(SETTINGS_FILE) as f:
                d = json.load(f)
        except Exception:
            return
        ws = self._widgets()
        order = ["source", "gsat", "gcov"] + [k for k in ws if k not in ("source", "gsat", "gcov", "region",
                                                                        "la0", "la1", "lo0", "lo1")] + \
                ["region", "la0", "la1", "lo0", "lo1"]
        for k in order:
            if k not in d:
                continue
            w, v = ws[k], d[k]
            try:
                if isinstance(w, QtWidgets.QComboBox):
                    if k == "layer":
                        i = w.findData(v)
                        if i >= 0:
                            w.setCurrentIndex(i)
                    elif w.findText(v) >= 0 or w.isEditable():
                        w.setCurrentText(v)
                elif isinstance(w, QtWidgets.QCheckBox):
                    w.setChecked(bool(v))
                elif isinstance(w, QtWidgets.QLineEdit):
                    w.setText(v)
                else:
                    w.setValue(v)
            except Exception:
                pass
        if d.get("region") == "Custom box":
            self._set_box(d.get("la0", 49.5), d.get("lo0", -11.5), d.get("la1", 61), d.get("lo1", 2.5))
        self._arch_dir_changed()

    def closeEvent(self, e):
        self._save_settings()
        self.cancel.set()
        QtWidgets.QWidget.closeEvent(self, e)


# ---------------------------------------------------------------- manual
MANUAL_HTML = "<html><head><meta charset='utf-8'><style>body{font-family:Arial,sans-serif;font-size:10.5pt;}h1{color:#1f3c6e;font-size:15pt;margin-top:16px}h2{color:#2c5a96;font-size:12.5pt}table{border-collapse:collapse;margin:6px 0}td,th{border:1px solid #999;padding:3px 6px;vertical-align:top}th{background:#dce6f2}.note{background:#fff6d5;padding:6px;border:1px solid #e0c060}pre{background:#f0f0f0;padding:6px;white-space:pre-wrap}</style></head><body><h1 style='font-size:22pt;color:#10284e'>Satellite Weather Viewer V1.3</h1><h2>Stand-alone version - User manual</h2><p><i>Andrew Thornett - astronomy.me.uk  |  Version 1.3 - 8 December 2026 (081226)</i></p><p><b>Contents</b></p><ol><li><a href='#s1'>Introduction</a></li><li><a href='#s2'>What is new</a></li><li><a href='#s3'>Requirements</a></li><li><a href='#s4'>Starting the stand-alone version</a></li><li><a href='#s5'>The window</a></li><li><a href='#s6'>Data sources</a></li><li><a href='#s7'>Location and image size</a></li><li><a href='#s8'>Time and animation</a></li><li><a href='#s9'>Enhancement and overlays</a></li><li><a href='#s10'>Offline archive</a></li><li><a href='#s11'>Automatic refresh</a></li><li><a href='#s12'>Troubleshooting</a></li><li><a href='#s13'>Disclaimer - BETA software</a></li><li><a href='#s14'>Credits and terms of use</a></li></ol><h1><a name='s1'></a>Introduction</h1><p>The Satellite Weather Viewer downloads current and past weather-satellite images from free public servers and shows them with every option the servers offer: choice of satellite and product, area of the Earth, image size, date and time, animation loops, image enhancement, false-colour palettes with a Blue/Red colour balance slider, a colour key showing what the colours mean, coastlines, borders, a latitude/longitude grid and a marker for your own location. Images can be saved singly, as animated GIFs, or collected into an offline archive that can be browsed and animated with no internet connection.</p><p>It comes in four versions in one ZIP file:</p><ul><li>GNU Radio version (_GRC) - the complete viewer as one block inside a GNU Radio Companion (GRC) flowgraph, fed by a Refresh Timer block.</li><li>Stand-alone version (_Standalone) - the same program run directly with Python (no GNU Radio needed), with menus, an archive builder and a command-line mode for unattended archiving.</li><li>GNU Radio blocks version (_blocks) - the viewer split into nine blocks (source, region, size, time, fetch, archive, enhance, annotate, display).</li><li>GNU Radio small blocks version (_small_blocks) - the work divided into twenty-two small Python blocks, each with one distinct job.</li></ul><p>In every GNU Radio version the blocks are joined by normal stream connections (solid, bold lines), so the flow of data through the flowgraph can be followed from block to block.</p><h1><a name='s2'></a>What is new</h1><h2>V1.3 (8 December 2026, later the same day)</h2><ul><li>Info button: opens the new Satellite &amp; Product Guide at the entry for the layer being viewed - satellite, instrument, update rate, what the picture shows, how to read its colours, real example images explained and links to the official guides.</li><li>Layer list brought up to date: NASA&#x27;s Terra satellite ended on 1 December 2026 and Suomi NPP on 1 November 2026, so the default layer is now NOAA-21 VIIRS true colour. Added NOAA-20/NOAA-21 false colour and Day/Night band, Aqua MODIS 7-2-1, GOES-East/West Air Mass and half-hourly IMERG rainfall. Ended layers stay in the list, marked ENDED, for archive dates.</li><li>Colour key: new key for false-colour (snow/ice) pictures; official NASA legends for the NOAA-20/21 night band and half-hourly IMERG; GOES Air Mass now gets the Airmass key; no misleading greyscale key on NOAA STAR&#x27;s already-coloured infrared band pictures.</li><li>GNU Radio block versions: Info button on the Image Display block.</li></ul><h2>V1.2 (8 December 2026)</h2><ul><li>Colour key beside the image showing what the colours represent: the official NASA legend where one exists, a key for RGB products (Airmass, Dust, Natural colour), or a colour bar of the palette in use. Included in saved images and GIFs.</li><li>Colour balance slider from Blue to Red, plus palette start and end brightness and reverse.</li><li>New palettes: Blue-White-Red (diverging) and Blue-Red.</li><li>Fix: the IR enhancement palette now colours the cold (bright) cloud tops of normal infrared images.</li><li>GNU Radio block versions: new Colour Key block; the small blocks version now has 22 blocks; new &#x27;Colour balance&#x27; slider and &#x27;Show colour key&#x27; tick box in the GNU Radio window.</li><li>BETA disclaimer added to the software and manuals.</li></ul><h2>V1.1 (24 November 2026)</h2><ul><li>New GNU Radio small blocks version (_small_blocks): single-purpose Python blocks.</li><li>All GNU Radio versions now join their blocks with stream connections (bold lines) instead of message connections (dashed lines), using GNU Radio stream tags to carry the data.</li><li>GNU Radio version: new Refresh Timer block and &#x27;Fetch now&#x27; button; the viewer block now has a stream input and output; a Tag Debug block shows each new image.</li><li>Download, decoding and overlays are now separate steps inside the engine.</li><li>Settings file renamed .satellite_weather_viewer.json so settings carry over between versions.</li></ul><h1><a name='s3'></a>Requirements</h1><ul><li>Windows, Linux or macOS with Python 3.8 or newer.</li><li>Pillow (PIL) and PyQt5. Both are included with radioconda / GNU Radio 3.10 on Windows. Otherwise:  pip install pillow pyqt5</li><li>matplotlib (optional) - for the Viridis and Inferno palettes.</li><li>GNU Radio 3.9 or 3.10 for the two GNU Radio versions.</li><li>An internet connection, except in OFFLINE mode.</li></ul><p>No account, password or API key is needed: every source used is an open public service.</p><h1><a name='s4'></a>Starting the stand-alone version</h1><ul><li>Windows: double-click Satellite_Weather_Viewer_V1.3_Standalone\\Run_Satellite_Weather_Viewer_V1.3_081226.bat. It looks for radioconda / conda Python first, then the normal &#x27;python&#x27; / &#x27;py&#x27;.</li><li>Any system: python Satellite_Weather_Viewer_V1.3_081226.py</li><li>Optional: Build_EXE_V1.3_081226.bat makes a single Windows .exe with PyInstaller (pip install pyinstaller first).</li></ul><h2>Menus</h2><table width='100%'><tr><th>Menu</th><th>Items</th></tr><tr><td>File</td><td>Fetch (F5), Save image (Ctrl+S), Save animated GIF, Exit</td></tr><tr><td>Archive</td><td>Start bulk download, Browse archive, Export offline HTML viewer, Pack archive to ZIP, Open archive folder, OFFLINE mode</td></tr><tr><td>Help</td><td>Manual (F1), Satellite &amp; product guide (F2), About</td></tr></table><h1><a name='s5'></a>The window</h1><p>The left side has seven tabs of settings; the right side shows the image with a toolbar:</p><table width='100%'><tr><th>Control</th><th>Action</th></tr><tr><td>Fetch</td><td>Download the image(s) for the current settings</td></tr><tr><td>Stop</td><td>Cancel downloads and stop playback</td></tr><tr><td>&lt;  Play  &gt;</td><td>Step back, play/pause the loop, step forward</td></tr><tr><td>Frame slider</td><td>Jump to any frame</td></tr><tr><td>Zoom</td><td>Fit to window or 25-400 %. Ctrl + mouse wheel also zooms; drag to pan</td></tr><tr><td>Save image</td><td>Save the displayed frame (with enhancement and overlays) as PNG or JPEG</td></tr><tr><td>Save GIF</td><td>Save all frames as an animated GIF at the playback speed</td></tr><tr><td>Satellite info</td><td>Opens the Satellite &amp; Product Guide at the entry for the current layer</td></tr><tr><td>Help / Manual</td><td>This manual, with buttons to open the Word copy and save it as HTML</td></tr></table><p>Moving the mouse over a lat/lon image shows the latitude and longitude under the pointer at the bottom right. The status line shows the frame number, layer and time.</p><table width='100%'><tr><th>Tab</th><th>Contents</th></tr><tr><td>Source</td><td>Source, layer with Info button (satellite guide), cadence, layer filter and refresh, download format, custom WMS server, GOES satellite/coverage/sector/product/size and CDN scan</td></tr><tr><td>Location &amp; size</td><td>Preset region, custom box, centre and span, image size, home location</td></tr><tr><td>Time &amp; animation</td><td>Latest / server default / specific time, frames, step, speed, rock, pause</td></tr><tr><td>Enhance &amp; overlays</td><td>Brightness, contrast, saturation, sharpness, gamma, palette, colour balance slider, palette range and reverse, colour key, overlays, grid, marker, caption, colours</td></tr><tr><td>Archive (offline)</td><td>Archive folder, auto-save, OFFLINE mode, bulk download, browser, HTML export, ZIP</td></tr><tr><td>Auto</td><td>Automatic refresh, fixed output file, save settings, clear cache</td></tr><tr><td>Info / log</td><td>Last URL (copy / open), details of the current frame, log of messages</td></tr></table><p>Settings are remembered between sessions (in .satellite_weather_viewer.json in your home folder).</p><h2>Quick start</h2><ol><li>Source tab: leave NASA GIBS and the first layer (NOAA-21 VIIRS true colour), or choose EUMETSAT and &#x27;Meteosat-12 (MTG) FCI GeoColour&#x27;.</li><li>Location &amp; size tab: choose &#x27;UK &amp; Ireland&#x27; and a width of 1280.</li><li>Press Fetch. The image appears in a few seconds.</li><li>For a loop: Time &amp; animation tab, Number of frames 12, Step 30 min, Fetch, then Play.</li><li>Try the Enhance tab: palette &#x27;IR enhancement&#x27; on an IR layer.</li></ol><h1><a name='s6'></a>Data sources</h1><table width='100%'><tr><th>Source</th><th>What it gives</th><th>Area</th></tr><tr><td>NASA GIBS (WMS)</td><td>Polar-orbiter true and false colour (VIIRS on NOAA-21 and NOAA-20, MODIS on Aqua; Terra and Suomi NPP for archive dates only) and the VIIRS night band once a day; geostationary GOES-East, GOES-West and Himawari every 10 minutes; GPM IMERG rainfall every 30 minutes. Also supplies the coastline, border and label overlays.</td><td>Any latitude/longitude box, worldwide</td></tr><tr><td>EUMETSAT EUMETView (WMS)</td><td>Meteosat Third Generation (Meteosat-12 FCI) every 10 minutes and Meteosat Second Generation SEVIRI (0 degree and Indian Ocean) every 15 minutes: IR, visible, water vapour, Airmass, Dust, Natural colour, GeoColour RGBs. Best source for the UK and Europe.</td><td>Europe, Africa, Atlantic, Indian Ocean</td></tr><tr><td>NOAA STAR (CDN)</td><td>Ready-made GOES-19 (East) and GOES-18 (West) images: full disk, CONUS and regional sectors, GeoColor, Airmass, Sandwich, Day Cloud Phase, Night Microphysics, Fire Temperature, Dust and all 16 ABI bands, in several fixed sizes. About the last 1-2 days of time-stamped images are kept, so loops are possible.</td><td>The Americas and Atlantic / Pacific</td></tr><tr><td>Custom WMS server</td><td>Any other Web Map Service that offers EPSG:4326. Type its address, press Refresh full layer list and pick a layer.</td><td>Depends on server</td></tr></table><p class='note'><b>Note:</b> Layer names are built in for quick use, but servers add and rename layers. Press &#x27;Refresh full layer list from server&#x27; to load the real, complete list - for NASA GIBS this is over a thousand layers, so use the Filter box (e.g. &#x27;infrared&#x27;, &#x27;true&#x27;, &#x27;precip&#x27;).</p><p>Which layer for the UK? For a live picture use EUMETSAT Meteosat-12 GeoColour or MSG IR 10.8 (day and night). For the sharpest daytime picture use NASA GIBS NOAA-21 VIIRS true colour (one picture per day around early afternoon; yesterday&#x27;s is always complete; dark in the far north in winter). GOES-East sees the UK only at the very edge of its disk.</p><p class='note'><b>Note:</b> Terra (MODIS) ended new observations on 1 December 2026 and Suomi NPP (VIIRS) on 1 November 2026. Their layers are kept, marked ENDED, for archive dates only. Use NOAA-21 or NOAA-20 VIIRS instead.</p><h2>Satellite &amp; Product Guide (Info button)</h2><p>Press Info beside the layer list (or Satellite info on the toolbar, or Help &gt; Satellite &amp; product guide) to open the Satellite &amp; Product Guide in your web browser at the entry for the layer you are viewing. Each entry says which satellite and instrument made the picture, how often it updates, what it shows, how to read its colours, what it is good for and its limitations, with real example images explained and links to the official EUMETSAT, NOAA, CIRA, JMA and NASA guides. The illustrated guide is the file Satellite_Guide_V1.3_081226.html in the Manuals folder; if it cannot be found, a text version built into the program is opened instead. The guide works offline except for the external links.</p><h1><a name='s7'></a>Location and image size</h1><p>WMS sources (NASA GIBS, EUMETSAT, custom) can produce any rectangle of latitude and longitude:</p><ul><li>Preset region - UK &amp; Ireland, English Midlands, British Isles &amp; North Sea, Europe, North Atlantic, Scandinavia, Mediterranean, the other continents, Arctic, Antarctic, Whole world.</li><li>Custom box - type South, North, West and East limits in degrees (West is negative).</li><li>Centre and span - type a centre point and the height and width of the area in degrees, or press &#x27;Centre on home&#x27;.</li></ul><p>Width and height are in pixels (64 to 8192). With &#x27;Height follows the box shape&#x27; ticked the height is calculated so the map is not stretched. Large images (e.g. 4096 wide) take longer and some servers limit the maximum size.</p><p>GOES images from NOAA STAR come in fixed sizes (e.g. full disk 339, 678, 1808, 5424, 10848 pixels). Press &#x27;Scan CDN&#x27; to read the real list of sectors, products and sizes from the server.</p><p>Home location: name, latitude (north positive) and longitude (east positive, west negative). It is drawn as a red cross on lat/lon images and on GOES full-disk images.</p><h1><a name='s8'></a>Time and animation</h1><ul><li>Latest available - the newest image allowing for the usual delay before it appears on the server (about 30-40 minutes for geostationary layers; daily layers use yesterday).</li><li>Server default - no time is sent; the server chooses (usually its newest).</li><li>Specific date / time - any past time in UTC. NASA GIBS keeps many years of daily images; EUMETView and NOAA STAR keep a shorter history.</li></ul><p>Number of frames &gt; 1 makes an animation that ends at the chosen time. &#x27;Step between frames&#x27; is the time between frames (10 or 15 minutes for geostationary layers, 1440 minutes = 1 day for daily layers). Playback speed, rock back-and-forth and a pause on the last frame can be set. Missing frames are skipped.</p><p>All times are UTC (GMT), which is the same as UK winter time.</p><h1><a name='s9'></a>Enhancement and overlays</h1><p>Brightness, contrast, colour saturation, sharpness and gamma (1.0 = unchanged), auto contrast and histogram equalise act at once on the images already downloaded - nothing is downloaded again.</p><table width='100%'><tr><th>Palette</th><th>Use</th></tr><tr><td>Greyscale</td><td>Remove colour</td></tr><tr><td>Invert (IR clouds white)</td><td>Use on infrared bands that show cold cloud dark</td></tr><tr><td>IR enhancement (cold tops coloured)</td><td>Classic storm enhancement for infrared images where cold cloud is bright: the coldest, highest cloud tops go blue-green-yellow-red-white, the rest stays grey</td></tr><tr><td>Rainbow</td><td>Blue (dark) through cyan, green, yellow to red (bright)</td></tr><tr><td>Blue-White-Red (diverging)</td><td>Blue for dark, white in the middle, red for bright</td></tr><tr><td>Blue-Red</td><td>Straight blend from blue (dark) to red (bright)</td></tr><tr><td>Viridis, Inferno, Ice, Sepia</td><td>Other false colour scales of brightness</td></tr></table><h2>Colour distribution (Blue / Red balance)</h2><p>When a palette is in use, the Colour distribution controls decide which parts of the picture get which colours. They act at once on the images already downloaded.</p><table width='100%'><tr><th>Control</th><th>Effect</th></tr><tr><td>Colour balance slider (Blue ... Red, -100 to +100)</td><td>0 spreads the palette evenly over the image brightness. Moving towards Red gives more of the picture the red (end) colours; moving towards Blue gives more of it the blue (start) colours. Useful for picking out the coldest cloud tops or the heaviest rain.</td></tr><tr><td>Palette starts at / ends at brightness (0-255)</td><td>Image brightness that receives the first (blue) and last (red) palette colour. Everything darker or brighter keeps the end colour. Narrow the range to stretch the colours over the part of the picture that matters.</td></tr><tr><td>Reverse palette</td><td>Swaps the ends, so red becomes blue and blue becomes red.</td></tr><tr><td>Even colour spread (reset)</td><td>Back to balance 0, range 0-255, not reversed.</td></tr></table><h2>Colour key</h2><p>With &#x27;Show colour key with the image&#x27; ticked, a key is drawn beside the picture (right margin, bottom margin or as an overlay in the top-right corner) and is included in saved images and animated GIFs. The program chooses the right kind of key automatically:</p><ul><li>Official NASA legend - for NASA GIBS layers that publish one (GOES-East/West and Himawari band 13 infrared with its brightness temperature scale, the VIIRS Day/Night band and GPM IMERG rainfall), shown while the palette is &#x27;None&#x27; so the colours are exactly as NASA made them. It is downloaded once and kept in the archive folder (legends), so it also works offline. Refresh the full layer list to add legends for any other GIBS layer that has one.</li><li>RGB product key - for Airmass, Dust and Natural colour RGB products (EUMETSAT, GOES), a short list of what each colour means, summarised from the EUMETSAT and NOAA/CIRA quick guides. Real scenes vary, so treat it as a guide.</li><li>Colour bar - in every other case where a palette is chosen, or for infrared, water vapour, visible and night images shown in grey, a bar showing the colour given to each image brightness from 0 to 255, with what dark and bright mean for that kind of image (for infrared: warm ground, sea and low cloud at the dark end, cold high cloud tops at the bright end). The bar is calculated from the palette, range, balance and reverse settings, so it always matches the picture.</li><li>True-colour and GeoColour pictures with no palette need no key, so none is drawn.</li></ul><p class='note'><b>Note:</b> A NASA legend describes NASA&#x27;s own colours. As soon as you choose a palette the colours change, so the program shows its own colour bar instead.</p><p>Overlays: coastlines, borders/roads/rivers and place-name labels are fetched from NASA GIBS for exactly the same area and laid over any lat/lon image (also EUMETSAT ones). The lat/lon grid (spacing in degrees, 0 = off), the home marker and the caption (source, layer and time) are drawn by the program and can be changed at any time. Grid and marker colours can be chosen.</p><h1><a name='s10'></a>Offline archive</h1><p>The archive is a folder (default D:\\Satellite_Weather_Archive on Windows when a D: drive exists, otherwise Satellite_Weather_Archive in your home folder). Images are stored as &lt;source&gt;\\&lt;layer&gt;\\&lt;date&gt;\\&lt;YYYYMMDD_HHMM&gt;_&lt;region&gt;_&lt;WxH&gt;.png, each with a .json file holding all its details (source, layer, time, area, URL), so the archive is readable without this program.</p><ul><li>Save every downloaded image into the archive - tick to archive as you view.</li><li>Build an offline archive - tick the layers, choose From, To and Every, press &#x27;Count images&#x27; then &#x27;Start download to archive&#x27;. Progress is shown at the bottom; Stop cancels.</li><li>Browse the archive - Refresh lists everything; filter by layer, region or date; select one or many images and press &#x27;Show / animate selected&#x27;.</li><li>OFFLINE mode - Fetch then takes the nearest matching image from the archive instead of the internet (same layer and region), so loops can be replayed anywhere.</li><li>Export HTML viewer - writes index.html into the archive: open it in any web browser for an offline image browser with play, step and speed controls.</li><li>Pack archive to ZIP - one file containing the whole archive and index.html, to copy to another computer, a memory stick or to share.</li></ul><h2>Producing an offline archive - step by step</h2><ol><li>Archive tab: choose the folder (D:\\Satellite_Weather_Archive is suggested).</li><li>Source tab: choose the source; Location tab: choose the region and size.</li><li>Archive tab: tick one or more layers in the list (none ticked = the current layer).</li><li>Set From, To and Every (e.g. last 24 hours every 30 min), press Count images, then Start download.</li><li>When finished, index.html is updated automatically. Press &#x27;Export HTML viewer&#x27; to open it, or &#x27;Pack archive to ZIP&#x27; to make one file for another computer.</li><li>Anywhere without internet: tick OFFLINE mode, or open index.html in a browser.</li></ol><h2>Unattended archiving (command line)</h2><p>The stand-alone program can build an archive with no window, e.g. from Windows Task Scheduler every hour:</p><pre>python Satellite_Weather_Viewer_V1.3_081226.py --archive-only --source &quot;EUMETSAT EUMETView - Meteosat (WMS)&quot; --layers msg_fes:ir108,mtg_fd:rgb_geocolour --region &quot;UK &amp; Ireland&quot; --width 1280 --hours 2 --step 15 --archive D:\\Satellite_Weather_Archive</pre><table width='100%'><tr><th>Option</th><th>Meaning</th></tr><tr><td>--archive-only</td><td>Download then exit (no window)</td></tr><tr><td>--source</td><td>Source name exactly as in the Source list (default NASA GIBS)</td></tr><tr><td>--layers</td><td>Comma separated layer names (default: first layer of the source)</td></tr><tr><td>--region</td><td>Preset region name</td></tr><tr><td>--width</td><td>Image width in pixels (height follows the area)</td></tr><tr><td>--hours, --step</td><td>How far back to fetch and minutes between images</td></tr><tr><td>--archive</td><td>Archive folder</td></tr></table><h1><a name='s11'></a>Automatic refresh</h1><p>Tick &#x27;Re-fetch automatically&#x27; and set the interval (e.g. 15 minutes). With &#x27;Also write the newest image to a fixed file&#x27; the latest picture is always saved under the same name, for a web page, OBS overlay or another program. Combine with &#x27;Save every downloaded image into the archive&#x27; to build a long-term archive while the program runs.</p><h1><a name='s12'></a>Troubleshooting</h1><table width='100%'><tr><th>Message / symptom</th><th>Cause and cure</th></tr><tr><td>Server error: LayerNotDefined</td><td>The server has renamed the layer. Press &#x27;Refresh full layer list&#x27;.</td></tr><tr><td>Black or blank image</td><td>No data for that time (night for visible bands, or not yet processed). Try &#x27;Latest&#x27; or an earlier time, or an IR layer.</td></tr><tr><td>HTTP Error 404 (GOES)</td><td>That sector/product/size does not exist. Press &#x27;Scan CDN&#x27;.</td></tr><tr><td>Timed out / URLError</td><td>No internet, a firewall or proxy, or the server is busy. Try again or use OFFLINE mode.</td></tr><tr><td>No module named PIL / PyQt5</td><td>pip install pillow pyqt5 (radioconda already has them).</td></tr><tr><td>Daily image has gaps (diagonal stripes)</td><td>Normal for polar orbiters: the gaps between satellite passes. Use yesterday or NOAA-20 / NOAA-21 which fill some gaps.</td></tr></table><p>The Info / log tab shows each request URL; &#x27;Open URL in browser&#x27; lets you check a request directly.</p><h1><a name='s13'></a>Disclaimer - BETA software</h1><p class='note'><b>Note:</b> This is amateur-produced software and is permanently in BETA. It is provided as it is, with no guarantees of any kind, including no guarantee that it is accurate, complete or secure. The author accepts no liability for any loss or damage of any kind arising from its use or from reliance on the images or keys it displays. Use it entirely at your own risk. Weather-satellite images shown here are for interest and education, not for safety-critical decisions. Please report any problems to contact@astronomy.me.uk so that they can be fixed.</p><h1><a name='s14'></a>Credits and terms of use</h1><p>Imagery courtesy of NASA Global Imagery Browse Services (GIBS), part of NASA&#x27;s Earth Science Data and Information System (ESDIS); EUMETSAT (EUMETView) - Meteosat images are copyright EUMETSAT, free for non-commercial use with acknowledgement; NOAA / NESDIS / STAR (GOES). Please credit the source when publishing images. Use sensible refresh intervals so as not to overload the free servers.</p><p>Software: Andrew Thornett - astronomy.me.uk. Version Version 1.3 - 8 December 2026 (081226).</p></body></html>"
MANUAL_DOCX = ('Satellite_Weather_Viewer_V1.3_Standalone_Manual_081226.docx', 'Satellite_Weather_Viewer_V1.3_GRC_Manual_081226.docx', 'Satellite_Weather_Viewer_V1.3_Standalone_Manual_081226.docx')


# ======================================================================
#  GNU Radio block wrapper  (used when this file is the GRC embedded block)
# ======================================================================
try:
    import numpy as np
    from gnuradio import gr
    import pmt
    HAVE_GR = True
except Exception:
    HAVE_GR = False

if HAVE_GR:
    import json as _json
    _TAG = pmt.intern("satwx")

    class blk(gr.sync_block):
        """Satellite Weather Viewer V1.3 - complete viewer in one block.

        Stream input  (byte, bold line): stream tags 'satwx' = {"cmd": "fetch" | "play" | "stop"
                      | "region:<preset name>"}  - e.g. from the Refresh Timer block.
        Stream output (byte, bold line): one tagged item per new image, tag 'satwx' =
                      {"file", "layer", "time_utc", "url", "region"} - e.g. to a Tag Debug block.
        embed = True puts the viewer inside the GNU Radio window, False = own window.
        """

        def __init__(self, home_lat=51.48, home_lon=0.0, home_name="Home",
                     archive_dir="", source="NASA GIBS - worldwide (WMS)",
                     region="UK & Ireland", embed=True, fetch_on_start=True):
            gr.sync_block.__init__(self, name="Satellite Weather Viewer V1.3",
                                   in_sig=[np.uint8], out_sig=[np.uint8])
            try:
                self.set_tag_propagation_policy(gr.TPP_DONT)
            except Exception:
                pass
            self._outq = []
            self._lock = threading.Lock()
            self.viewer = None
            app = QtWidgets.QApplication.instance() if HAVE_QT else None
            if app is None:          # GRC is only inspecting the block - no GUI
                return
            self.viewer = SatWxViewer(home_lat, home_lon, home_name, archive_dir, source, region,
                                      MANUAL_HTML, MANUAL_DOCX)
            self.viewer.new_frame.connect(self._publish)
            placed = False
            if embed:
                for w in app.topLevelWidgets():
                    lay = getattr(w, "top_layout", None)
                    if lay is not None:
                        lay.addWidget(self.viewer)
                        try:
                            w.resize(max(w.width(), 1450), max(w.height(), 950))
                        except Exception:
                            pass
                        placed = True
                        break
            if not placed:
                self.viewer.show()
            if fetch_on_start:
                QtCore.QTimer.singleShot(1500, self.viewer.fetch)

        def _publish(self, item):
            path, meta = item
            d = {"file": str(path or ""), "layer": str(meta.get("layer", "")),
                 "time_utc": str(meta.get("time_utc", "")), "url": str(meta.get("url", "")),
                 "region": str(meta.get("region", ""))}
            with self._lock:
                self._outq.append(d)

        def work(self, input_items, output_items):
            n = len(input_items[0])
            for t in self.get_tags_in_window(0, 0, n, _TAG):
                try:
                    cmd = _json.loads(pmt.symbol_to_string(t.value)).get("cmd", "")
                except Exception:
                    cmd = ""
                if cmd and self.viewer is not None:
                    self.viewer.external_command(cmd)
            out = output_items[0]
            out[:n] = 0
            w = self.nitems_written(0)
            k = 0
            with self._lock:
                while self._outq and k < n:
                    self.add_item_tag(0, w + k, _TAG, pmt.intern(_json.dumps(self._outq.pop(0))))
                    out[k] = 1
                    k += 1
            return n


# ======================================================================
#  Stand-alone program
# ======================================================================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        QtWidgets.QMainWindow.__init__(self)
        self.setWindowTitle(APP_TITLE + "  -  stand-alone")
        self.v = SatWxViewer(manual_html=MANUAL_HTML, manual_docx=MANUAL_DOCX)
        self.setCentralWidget(self.v)
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addAction("&Fetch", self.v.fetch, "F5")
        m.addAction("Save &image...", self.v.save_image, "Ctrl+S")
        m.addAction("Save animated &GIF...", self.v.save_gif)
        m.addSeparator()
        m.addAction("E&xit", self.close)
        a = mb.addMenu("&Archive")
        a.addAction("Start bulk download to archive", self.v.batch_download)
        a.addAction("Browse archive", lambda: (self.v.tabs.setCurrentIndex(4), self.v.archive_refresh()))
        a.addAction("Export offline HTML viewer", self.v.archive_html)
        a.addAction("Pack archive to ZIP", self.v.archive_zip)
        a.addAction("Open archive folder", lambda: open_path(self.v.archive.ensure()))
        o = a.addAction("OFFLINE mode")
        o.setCheckable(True)
        o.toggled.connect(self.v.ck_offline.setChecked)
        self.v.ck_offline.toggled.connect(o.setChecked)
        h = mb.addMenu("&Help")
        h.addAction("&Manual", self.v.show_help, "F1")
        h.addAction("&Satellite && product guide", self.v.show_info, "F2")
        h.addAction("&About", lambda: QtWidgets.QMessageBox.about(
            self, "About", "<b>%s</b><br>Stand-alone version<br>Andrew Thornett - astronomy.me.uk<br><br>"
            "Data: NASA GIBS, EUMETSAT EUMETView, NOAA STAR.<br><br><i>%s</i>" % (APP_TITLE, APP_DISCLAIMER)))
        self.resize(1480, 940)

    def closeEvent(self, e):
        self.v.closeEvent(e)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=APP_TITLE)
    ap.add_argument("--archive-only", action="store_true",
                    help="no window: download an archive job then exit (for Task Scheduler / cron)")
    ap.add_argument("--source", default=SOURCE_GIBS)
    ap.add_argument("--layers", default="", help="comma separated layer names")
    ap.add_argument("--region", default=DEFAULT_REGION)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--hours", type=float, default=6, help="how far back to fetch")
    ap.add_argument("--step", type=int, default=60, help="minutes between images")
    ap.add_argument("--archive", default="", help="archive folder")
    a = ap.parse_args(argv)
    if a.archive_only:
        arch = Archive(a.archive or default_archive_dir())
        layers = [x.strip() for x in a.layers.split(",") if x.strip()] or [layer_list(a.source)[0][0]]
        base = make_request(source=a.source, region=a.region, bbox=REGIONS.get(a.region, REGIONS[DEFAULT_REGION]),
                            width=a.width)
        end = utcnow() - _dt.timedelta(minutes=40)      # allow for server latency
        reqs = batch_requests(base, layers, end - _dt.timedelta(hours=a.hours), end, a.step)
        ok = 0
        for r in reqs:
            try:
                img, meta = fetch(r)
                print("saved", arch.save(img, meta))
                ok += 1
            except Exception as e:
                print("failed", r["layer"], r["time"], e)
        arch.export_html()
        print("%d/%d images archived in %s" % (ok, len(reqs), arch.root))
        return 0
    if not HAVE_QT:
        print("PyQt5 is needed for the window:  pip install pyqt5 pillow")
        return 1
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    w = MainWindow()
    w.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
