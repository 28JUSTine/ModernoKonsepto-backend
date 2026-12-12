"""Match the local icon and close-up folders to each product.

The icon folder replaces the generic feature marks. The close-up folder
replaces the online profile drawing. Files are copied into data/media so the
site can serve them. A saved index is used when the original folders are not
on this computer.
"""

import json
import re
import shutil
from pathlib import Path

from .config import MEDIA_DIR
from .product_sheet import match_key

SOURCE_ROOT = Path(__file__).resolve().parents[2]
ICON_FOLDERS = (
    "ICONS FOR WEBSITE",
    "ICONS FOR WEBSITE-20261205T161805Z-1-001",
)
PROFILE_FOLDERS = (
    "SPECIAL CLOSE UP DIMENSIONS",
    "SPECIAL CLOSE UP DIMENSIONS-20261205T161819Z-1-001",
)
INDEX_PATH = MEDIA_DIR / "product-image-index.json"
WAREHOUSES = {"mbzw", "ercm"}
STOP_WORDS = {"and", "the", "of", "wpc", "series"}
PLACE_WORDS = {"panel", "board", "finish", "cladding", "bar", "plank", "wall", "ceiling", "flooring", "decking", "divider"}
# The close-up folder uses a shorter name than the product sheet.
FOLDER_ALIASES = {
    "wood plank": "wpc outdoor cladding",
}


def pack_features(names: list[str], item: dict, previous: list | None = None) -> list[dict]:
    """Keep each feature name, and the icon when this product already has one."""
    index = _saved_index()
    looked_up = _icons_for(index["icons"], {**item, "features": names}) if index else {}
    earlier = {}
    for feature in previous or []:
        if isinstance(feature, dict):
            earlier[match_key(feature.get("name", ""))] = feature.get("icon") or ""
    packed = []
    seen = set()
    for name in names:
        cleaned = name.strip()
        key = match_key(cleaned)
        if not cleaned or key in seen:
            continue
        seen.add(key)
        packed.append({"name": cleaned, "icon": looked_up.get(key) or earlier.get(key) or ""})
    return packed


def _saved_index() -> dict | None:
    """Read the copied icon list. Saving one material does not copy the folders again."""
    if INDEX_PATH.exists():
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    return load_index()


def attach_local_images(items: list[dict]) -> None:
    """Point each product at its copied icon and close-up, when one exists."""
    index = load_index()
    if not index:
        return
    for item in items:
        icons = _icons_for(index["icons"], item)
        item["features"] = [
            {"name": feature, "icon": icons.get(match_key(feature), "")}
            for feature in item.get("features", [])
        ]
        drawing = _profile_for(index["profiles"], item)
        if drawing:
            item["profile_url"] = drawing


def load_index() -> dict | None:
    """Rebuild the index from the image folders, or read the last saved copy."""
    icons_root = _source_folder(ICON_FOLDERS)
    profiles_root = _source_folder(PROFILE_FOLDERS)
    if icons_root and profiles_root:
        index = _build_index(icons_root, profiles_root)
        INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        INDEX_PATH.write_text(json.dumps(index), encoding="utf-8")
        return index
    if INDEX_PATH.exists():
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    return None


def _source_folder(names: tuple[str, ...]) -> Path | None:
    """Use the current image folder, then the older dated copy if that folder is missing."""
    for name in names:
        found = _inner_root(SOURCE_ROOT / name)
        if found:
            return found
    return None


def _inner_root(folder: Path) -> Path | None:
    if not folder.exists():
        return None
    nested = next(folder.glob("*/INDOOR"), None)
    if nested:
        return nested.parent
    if (folder / "INDOOR").exists():
        return folder
    return None


def _build_index(icons_root: Path, profiles_root: Path) -> dict:
    return {
        "icons": [_copy_icon(icons_root, path) for path in icons_root.rglob("*.png") if not _is_note(path)],
        "profiles": [_copy_profile(profiles_root, path) for path in profiles_root.rglob("*.png") if not _is_note(path)],
    }


def _copy_icon(root: Path, path: Path) -> dict:
    relative = path.relative_to(root)
    application, category, folders = _place(relative.parts)
    return {
        "application": application,
        "category": category,
        "folders": folders,
        "feature": _feature_name(path.stem),
        "url": _copy_file(path, "features", relative),
    }


def _copy_profile(root: Path, path: Path) -> dict:
    relative = path.relative_to(root)
    application, category, folders = _place(relative.parts)
    return {
        "application": application,
        "category": category,
        "folders": folders,
        "stem": _feature_name(path.stem),
        "url": _copy_file(path, "profiles", relative),
    }


def _place(parts: tuple[str, ...]) -> tuple[str, str, list[str]]:
    """The ceiling icons sit in a folder named for both indoor and outdoor."""
    category = match_key(parts[1])
    if "ceiling" in category:
        category = "ceiling"
    folders = [match_key(part) for part in parts[2:-1]]
    return parts[0].casefold(), category, folders


def _feature_name(stem: str) -> str:
    """'Copy of Low Maintenance' is the same feature. '100 _' is '100 %'."""
    text = re.sub(r"^copy of\s+", "", stem.strip(), flags=re.IGNORECASE)
    return text.replace(" _ ", " % ")


def _is_note(path: Path) -> bool:
    text = path.stem.casefold()
    return "lagay" in text or "igitna" in text


def _copy_file(source: Path, kind: str, relative: Path) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", relative.with_suffix("").as_posix().casefold()).strip("-")
    filename = f"{slug[:160]}.png"
    destination = MEDIA_DIR / kind / filename
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return f"/media/{kind}/{filename}"


def _icons_for(records: list[dict], item: dict) -> dict[str, str]:
    chosen = {}
    ranks = {}
    for feature in item.get("features", []):
        feature_key = match_key(feature if isinstance(feature, str) else feature.get("name", ""))
        best_url = ""
        best_rank = (0, 0)
        for record in records:
            rank = _icon_rank(record, item, feature_key)
            if rank > best_rank:
                best_rank = rank
                best_url = record["url"]
        if best_rank[0] >= 7 and best_url:
            chosen[feature_key] = best_url
            ranks[feature_key] = best_rank
    return chosen


def _icon_rank(record: dict, item: dict, feature_key: str) -> tuple[int, int]:
    if match_key(record["feature"]) != feature_key:
        return (0, 0)
    if not _same_place(record, item):
        return (0, 0)
    name = item.get("name", "")
    subcategory = item.get("subcategory", "")
    deepest = record["folders"][-1] if record["folders"] else ""
    if len(record["folders"]) > 1 and deepest and not _folder_is_this_product(deepest, name, subcategory):
        return (0, 0)
    score = 3
    direct = 0
    for folder in record["folders"]:
        if _overlaps(folder, subcategory):
            score += 4
            direct = 1
        elif _alias_overlaps(folder, subcategory):
            score += 4
    group_folder = len(record["folders"]) == 1 and _overlaps(deepest, name)
    if deepest and (_folder_is_this_product(deepest, name, subcategory) or group_folder):
        score += 6
        direct = 1
    return (score, direct)


def _profile_for(records: list[dict], item: dict) -> str:
    best_url = ""
    best_rank = (0, 0)
    for record in records:
        rank = _profile_rank(record, item)
        if rank > best_rank:
            best_rank = rank
            best_url = record["url"]
    if best_rank[0] >= 15:
        return best_url
    return ""


def _profile_rank(record: dict, item: dict) -> tuple[int, int]:
    if not _same_place(record, item):
        return (0, 0)
    stem = record["stem"]
    name = item.get("name", "")
    shade = item.get("shade") or ""
    warehouse = (item.get("warehouse") or "").casefold()
    stem_warehouse = _leading_warehouse(stem)
    if stem_warehouse and stem_warehouse != warehouse:
        return (0, 0)
    score = 3
    direct = 0
    product_folder = record["folders"][-1] if record["folders"] else ""
    if product_folder and (_overlaps(product_folder, item.get("subcategory", "")) or _overlaps(product_folder, name)):
        direct = 1
    if stem_warehouse and _same_label(stem, f"{warehouse} {name}"):
        score += 20
    elif not stem_warehouse and _same_label(stem, name):
        score += 15
    elif product_folder and _overlaps(product_folder, name) and _same_label(stem, shade):
        score += 18
        direct = 1
    elif _flat_variant(stem, item):
        score += 16
    elif product_folder and _folder_is_this_product(product_folder, name, item.get("subcategory", "")) and _stem_inside_name(stem, name):
        score += 14
        direct = 1
    elif match_key(name) == "1 0" and match_key(stem).split()[:1] == ["1"]:
        score += 15
    if direct:
        score += 1
    return (score, direct)


def _same_place(record: dict, item: dict) -> bool:
    application = (item.get("application") or "").casefold()
    if application not in {record["application"], "both"}:
        return False
    return record["category"] == match_key(item.get("category", ""))


def _same_label(left: str, right: str) -> bool:
    first = match_key(left)
    second = match_key(right)
    if not first or not second:
        return False
    if first == second or first.replace(" ", "") == second.replace(" ", ""):
        return True
    return _numbered_copy(first, second) or _numbered_copy(second, first)


def _numbered_copy(longer: str, shorter: str) -> bool:
    """'acoustic 1' is the drawing for Acoustic."""
    if not longer.startswith(shorter + " "):
        return False
    extra = longer[len(shorter) + 1 :].replace(" ", "")
    return extra.isdigit()


def _leading_warehouse(stem: str) -> str:
    words = match_key(stem).split()
    if words and words[0] in WAREHOUSES:
        return words[0]
    return ""


def _flat_variant(stem: str, item: dict) -> bool:
    if "flat" not in match_key(item.get("name", "")) or "flat" not in match_key(stem):
        return False
    numbers = re.findall(r"\d+", stem)
    dimensions = re.findall(r"\d+", item.get("dimensions") or "")
    return any(number in dimensions for number in numbers)


def _stem_inside_name(stem: str, name: str) -> bool:
    """'Big Wave' is the drawing for Big Wave Cladding. 'Slat' is Bamboo Slat."""
    phrase = match_key(stem)
    full = match_key(name)
    if len(phrase.replace(" ", "")) < 4 or not full:
        return False
    return f" {phrase} " in f" {full} "


def _folder_is_this_product(folder: str, name: str, subcategory: str) -> bool:
    """A nested folder belongs to this product when its extra words are general labels."""
    folder_words = _words(folder, False)
    name_words = _words(name, False) | _words(subcategory, False)
    if not folder_words or not name_words:
        return False
    if folder_words <= name_words:
        return True
    extra = folder_words - name_words - PLACE_WORDS
    return not extra and bool(folder_words & name_words)


def _words(value: str, aliases: bool) -> set[str]:
    key = match_key(value)
    words = set(key.split())
    if aliases and key in FOLDER_ALIASES:
        words |= set(match_key(FOLDER_ALIASES[key]).split())
    return {word for word in words if word not in STOP_WORDS}


def _overlaps(left: str, right: str) -> bool:
    return _word_overlap(_words(left, False), _words(right, False))


def _alias_overlaps(left: str, right: str) -> bool:
    return _word_overlap(_words(left, True), _words(right, False))


def _word_overlap(left: set[str], right: set[str]) -> bool:
    if not left or not right:
        return False
    return left <= right or right <= left or len(left & right) >= 2
