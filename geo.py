"""
IP geolocation + distance helpers for impossible-travel detection.

Two backends:
  1. MaxMind GeoLite2-City (real). Used automatically if the `geoip2` package
     is installed and the database file exists at $GEOIP_DB_PATH
     (default: ./GeoLite2-City.mmdb). The database requires a free MaxMind
     account, so it is not bundled with this project.
  2. A small local MOCK table (for development, tests and the demo). It maps
     reserved/documentation IP ranges (RFC 5737 TEST-NET, RFC 1918) to real
     city coordinates so impossible travel can be demonstrated offline and
     deterministically.

IMPORTANT: lookups for private/unknown IPs return None, and the risk engine
treats "no location" as "no evidence" (signal not triggered) rather than as
suspicious.
"""
import ipaddress
import math
import os

_MOCK_TABLE = [
    # (network, city, country, lat, lon)
    ("192.168.1.0/24", "Jacksonville", "US", 30.3322, -81.6557),   # "home"
    ("192.0.2.0/24",   "New York",     "US", 40.7128, -74.0060),
    ("198.51.100.0/24", "London",      "GB", 51.5072, -0.1276),
    ("203.0.113.0/24", "Tokyo",        "JP", 35.6762, 139.6503),
]
_MOCK_NETS = [(ipaddress.ip_network(n), c, cc, la, lo) for n, c, cc, la, lo in _MOCK_TABLE]

_reader = None
_reader_tried = False


def _get_reader():
    global _reader, _reader_tried
    if _reader_tried:
        return _reader
    _reader_tried = True
    path = os.environ.get("GEOIP_DB_PATH", "GeoLite2-City.mmdb")
    if os.path.exists(path):
        try:
            import geoip2.database
            _reader = geoip2.database.Reader(path)
        except Exception:
            _reader = None
    return _reader


def lookup(ip):
    """Return {'city','country','lat','lon'} or None if unknown."""
    try:
        addr = ipaddress.ip_address(ip.split(",")[0].strip())
    except ValueError:
        return None

    reader = _get_reader()
    if reader is not None:
        try:
            r = reader.city(str(addr))
            if r.location.latitude is not None:
                return {"city": r.city.name or "?", "country": r.country.iso_code or "?",
                        "lat": r.location.latitude, "lon": r.location.longitude}
        except Exception:
            pass

    for net, city, cc, la, lo in _MOCK_NETS:
        if addr in net:
            return {"city": city, "country": cc, "lat": la, "lon": lo}
    return None


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
