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
    ("Los Baños", 14.1699, 121.2413),
    ("Los Banos", 14.1699, 121.2413),
    ("San Pablo", 14.0686, 121.3256),
    ("Santa Cruz", 14.2814, 121.4156),
    ("Pagsanjan", 14.2726, 121.4536),
    ("Carmona", 14.3167, 121.0583),
    ("General Mariano Alvarez", 14.3031, 120.9297),
    ("Trece Martires", 14.2825, 120.8678),
    ("Tanza", 14.3944, 120.8533),
    ("Naic", 14.3178, 120.7664),
    ("Indang", 14.1953, 120.8769),
    ("Alfonso", 14.1378, 120.8553),
    ("Amadeo", 14.1725, 120.9214),
    ("Rosario", 14.4147, 120.8572),
    ("Noveleta", 14.4281, 120.8803),
    ("Nasugbu", 14.0736, 120.6324),
    ("Tanauan", 14.0863, 121.1497),
    ("Lipa", 13.9411, 121.1631),
    ("Batangas", 13.7565, 121.0583),
    ("Santo Tomas", 14.1079, 121.1414),
    ("Lucena", 13.9373, 121.6170),
    ("Tayabas", 14.0276, 121.5920),
    ("Candelaria", 13.9311, 121.4233),
    ("Sariaya", 13.9624, 121.5265),
    ("Tiaong", 13.9611, 121.3214),
    ("Malolos", 14.8527, 120.8160),
    ("Meycauayan", 14.7351, 120.9608),
    ("San Jose del Monte", 14.8136, 121.0453),
    ("Balanga", 14.6761, 120.5361),
    ("Mariveles", 14.4353, 120.4856),
    ("Olongapo", 14.8386, 120.2842),
    ("Subic", 14.8769, 120.2335),
    ("Angeles", 15.1450, 120.5887),
    ("Mabalacat", 15.2230, 120.5710),
    ("Clark", 15.1859, 120.5600),
    ("San Fernando", 15.0343, 120.6844),
    ("Tarlac", 15.4755, 120.5963),
    ("Capas", 15.3314, 120.5898),
    ("Cabanatuan", 15.4865, 120.9734),
    ("Gapan", 15.3122, 120.9467),
    ("Dagupan", 16.0430, 120.3333),
    ("Urdaneta", 15.9761, 120.5711),
    ("Lingayen", 16.0218, 120.2319),
    ("Alaminos", 16.1553, 119.9808),
    ("Baguio", 16.4023, 120.5960),
    ("La Union", 16.6159, 120.3209),
    ("Vigan", 17.5747, 120.3869),
    ("Laoag", 18.1978, 120.5936),
    ("Tuguegarao", 17.6132, 121.7270),
    ("Santiago", 16.6881, 121.5481),
    ("Cauayan", 16.9347, 121.7719),
    ("Baler", 15.7592, 121.5607),
    ("Infanta", 14.7453, 121.6495),
    ("Calapan", 13.4117, 121.1803),
    ("Puerto Galera", 13.5020, 120.9540),
    ("Naga", 13.6218, 123.1948),
    ("Daet", 14.1122, 122.9553),
    ("Iriga", 13.4233, 123.4172),
    ("Legazpi", 13.1391, 123.7438),
    ("Sorsogon", 12.9742, 124.0056),
    ("Masbate", 12.3697, 123.6249),
    ("Roxas", 11.5853, 122.7511),
    ("Kalibo", 11.7061, 122.3650),
    ("Boracay", 11.9674, 121.9248),
    ("Iloilo", 10.7202, 122.5621),
    ("Bacolod", 10.6770, 122.9503),
    ("Cebu", 10.3157, 123.8854),
    ("Mandaue", 10.3236, 123.9223),
    ("Lapu-Lapu", 10.3103, 123.9494),
    ("Lapu Lapu", 10.3103, 123.9494),
    ("Tagbilaran", 9.6729, 123.8730),
    ("Dumaguete", 9.3068, 123.3054),
    ("Tacloban", 11.2444, 125.0034),
    ("Ormoc", 11.0064, 124.6075),
    ("Catbalogan", 11.7753, 124.8861),
    ("Maasin", 10.1322, 124.8447),
    ("Puerto Princesa", 9.7392, 118.7353),
    ("Cagayan de Oro", 8.4542, 124.6319),
    ("Iligan", 8.2280, 124.2452),
    ("Ozamiz", 8.1458, 123.8448),
    ("Dipolog", 8.5833, 123.3417),
    ("Pagadian", 7.8257, 123.4370),
    ("Butuan", 8.9475, 125.5406),
    ("Surigao", 9.7890, 125.4950),
    ("Davao", 7.1907, 125.4553),
    ("Tagum", 7.4478, 125.8078),
    ("Digos", 6.7497, 125.3572),
    ("General Santos", 6.1164, 125.1716),
    ("Koronadal", 6.5031, 124.8469),
    ("Kidapawan", 7.0086, 125.0894),
    ("Cotabato", 7.2047, 124.2310),
    ("Zamboanga", 6.9214, 122.0790),
]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_km = 6371
    lat_shift = radians(lat2 - lat1)
    lng_shift = radians(lng2 - lng1)
    arc = sin(lat_shift / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(lng_shift / 2) ** 2
    return 2 * earth_km * asin(arc ** 0.5)


# Last resort when the typed place is not in the city list.
# The visitor still gets the nearest branch instead of an empty result.
PHILIPPINES = (12.8797, 121.7740)


def city_point(location: str) -> tuple[float, float] | None:
    folded = location.casefold()
    matches = [city for city in CITIES if city[0].casefold() in folded]
    if not matches:
        return None
    matches.sort(key=lambda city: len(city[0]), reverse=True)
    return matches[0][1], matches[0][2]


def _placed(pages: list[PageName]) -> list[PageName]:
    return [page for page in pages if page.latitude is not None and page.longitude is not None]


def _nearest(pages: list[PageName], point: tuple[float, float]) -> list[PageName]:
    """The closest page, plus any other page within 1 km of that same distance."""
    ranked = sorted(
        pages,
        key=lambda page: haversine_km(point[0], point[1], float(page.latitude), float(page.longitude)),
    )
    nearest = haversine_km(point[0], point[1], float(ranked[0].latitude), float(ranked[0].longitude))
    return [
        page
        for page in ranked
        if haversine_km(point[0], point[1], float(page.latitude), float(page.longitude)) <= nearest + 1
    ]


def _named(pages: list[PageName], location: str) -> list[PageName]:
    needle = location.casefold()
    return [
        page
        for page in pages
        if needle in (page.city or "").casefold()
        or needle in page.name.casefold()
        or (page.city or "").casefold() in needle
    ]


def _rows(pages: list[PageName], point: tuple[float, float] | None) -> list[dict]:
    rows = []
    for page in pages:
        distance = None
        if point is not None and page.latitude is not None and page.longitude is not None:
            distance = round(
                haversine_km(point[0], point[1], float(page.latitude), float(page.longitude)),
                1,
            )
        rows.append({
            "id": page.id,
            "name": page.name,
            "city": page.city or "",
            "messenger_url": page.messenger_url or "",
            "logo_url": page.logo_url or "",
            "distance_km": distance,
        })
    return rows


def suggest_branches(db: Session, location: str) -> dict:
    """The nearest branch for a typed place, even when that branch is far away."""
    pages = list(db.scalars(select(PageName).order_by(PageName.sort_order, PageName.id)))
    placed = _placed(pages)
    point = city_point(location)
    if point and placed:
        return {"recognized": True, "pages": _rows(_nearest(placed, point), point)}
    if point:
        return {"recognized": True, "pages": _rows(pages, None)}

    named = _named(pages, location)
    if named:
        return {"recognized": True, "pages": _rows(named, None)}
    if placed:
        return {"recognized": False, "pages": _rows(_nearest(placed, PHILIPPINES), PHILIPPINES)}
    return {"recognized": False, "pages": _rows(pages, None)}
