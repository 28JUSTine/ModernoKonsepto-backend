"""Pick the shop page closest to a city the visitor typed."""

from math import asin, cos, radians, sin, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PageName

# City centers used when a visitor types a place instead of a map point.
CITIES = [
    ("Bacoor", 14.4594, 120.9365),
    ("Imus", 14.4297, 120.9367),
    ("Dasmariñas", 14.3294, 120.9367),
    ("Dasmarinas", 14.3294, 120.9367),
    ("General Trias", 14.3869, 120.8817),
    ("Kawit", 14.4442, 120.9014),
    ("Cavite", 14.4791, 120.8969),
    ("Tagaytay", 14.1153, 120.9621),
    ("Silang", 14.2306, 120.9753),
    ("Las Piñas", 14.4445, 120.9939),
    ("Las Pinas", 14.4445, 120.9939),
    ("Muntinlupa", 14.4081, 121.0415),
    ("Parañaque", 14.4793, 121.0198),
    ("Paranaque", 14.4793, 121.0198),
    ("Pasay", 14.5378, 121.0014),
    ("Manila", 14.5995, 120.9842),
    ("Makati", 14.5547, 121.0244),
    ("Pasig", 14.5764, 121.0851),
    ("Quezon City", 14.6760, 121.0437),
    ("San Juan", 14.6019, 121.0355),
    ("Mandaluyong", 14.5794, 121.0359),
    ("Taguig", 14.5176, 121.0509),
    ("Marikina", 14.6507, 121.1029),
    ("Caloocan", 14.7566, 121.0450),
    ("Valenzuela", 14.7011, 120.9830),
    ("Malabon", 14.6681, 120.9567),
    ("Navotas", 14.6667, 120.9417),
    ("Antipolo", 14.6255, 121.1245),
    ("San Mateo", 14.6969, 121.1219),
    ("Rodriguez", 14.7601, 121.2000),
    ("Cainta", 14.5786, 121.1222),
    ("Taytay", 14.5588, 121.1328),
    ("Angono", 14.5234, 121.1536),
    ("Binangonan", 14.4647, 121.1929),
    ("Tanay", 14.4972, 121.2864),
    ("Santa Rosa", 14.3122, 121.1114),
    ("Biñan", 14.3386, 121.0856),
    ("Binan", 14.3386, 121.0856),
    ("San Pedro", 14.3589, 121.0576),
    ("Calamba", 14.2117, 121.1653),
    ("Cabuyao", 14.2783, 121.1239),
]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_km = 6371
    lat_shift = radians(lat2 - lat1)
    lng_shift = radians(lng2 - lng1)
    arc = sin(lat_shift / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(lng_shift / 2) ** 2
    return 2 * earth_km * asin(arc ** 0.5)


def city_point(location: str) -> tuple[float, float] | None:
    folded = location.casefold()
    matches = [city for city in CITIES if city[0].casefold() in folded or folded in city[0].casefold()]
    if not matches:
        return None
    matches.sort(key=lambda city: len(city[0]), reverse=True)
    return matches[0][1], matches[0][2]


def nearest_pages(db: Session, location: str) -> list[PageName]:
    pages = list(db.scalars(select(PageName).order_by(PageName.sort_order, PageName.id)))
    point = city_point(location)
    placed = [page for page in pages if page.latitude is not None and page.longitude is not None]
    if point and placed:
        ranked = sorted(
            placed,
            key=lambda page: haversine_km(point[0], point[1], float(page.latitude), float(page.longitude)),
        )
        nearest = haversine_km(point[0], point[1], float(ranked[0].latitude), float(ranked[0].longitude))
        return [
            page
            for page in ranked
            if haversine_km(point[0], point[1], float(page.latitude), float(page.longitude)) <= nearest + 1
        ]

    needle = location.casefold()
    named = [
        page
        for page in pages
        if needle in (page.city or "").casefold() or needle in page.name.casefold() or (page.city or "").casefold() in needle
    ]
    return named
