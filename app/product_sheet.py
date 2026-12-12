"""Read the extra product sheets: features, accessories, and profile drawings.

The main shade rows stay in the indoor and outdoor sheets. These sheets say
what a buyer sees on the product page. Cost is not copied onto the page.
"""

import re
from decimal import Decimal, InvalidOperation

APPLICATIONS = {"indoor", "outdoor", "indoor/outdoor", "indoor / outdoor"}
SKIP_NOTES = ("link", "text only", "sa lahat", "kulang", "optional ang", "http")
PLURALS = {
    "panels": "panel",
    "boards": "board",
    "finishes": "finish",
    "bars": "bar",
    "planks": "plank",
}


def match_key(value: str) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).split()
    if words and words[-1] in PLURALS:
        words[-1] = PLURALS[words[-1]]
    return " ".join(words)


def split_dimensions(value: str) -> dict:
    """Turn '2900 x 160 x 23mm' into height, width, and thickness."""
    numbers = re.findall(r"\d+(?:\.\d+)?", value or "")
    labels = ("Height", "Width", "Thickness")
    parts = {}
    for label, number in zip(labels, numbers):
        shown = number.rstrip("0").rstrip(".") if "." in number else number
        parts[label] = f"{shown} mm"
    return parts


def accessory_label(name: str) -> str:
    """A short name for the product page. The warehouse code stays off the label."""
    text = (name or "").casefold()
    if "nail gun" in text:
        return "Liquid Nail Gun"
    if "liquid nail" in text:
        return "Liquid Nail"
    if "l-corner" in text or "l corner" in text:
        return "L-Corner"
    if "buckle" in text:
        return "Buckle"
    if "screw" in text:
        return "Screw"
    if re.search(r"\btox\b", text):
        return "Tox"
    if "joist" in text:
        return "Joist"
    if "foam" in text:
        return "PE Foam"
    cleaned = re.sub(r"\([^)]*\)", " ", name or "")
    cleaned = re.sub(r"\b[A-Za-z]{1,4}\d+[A-Za-z0-9]*\b", " ", cleaned)
    words = [word for word in cleaned.split() if word.casefold() not in {"m", "mm"}]
    return " ".join(words[:4]).strip(" -") or (name or "").strip()


def _feature_text(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    folded = text.casefold()
    if not text or any(note in folded for note in SKIP_NOTES):
        return ""
    if folded in APPLICATIONS:
        return ""
    return text


def _is_heading(value: str) -> bool:
    """A product or group name is written in capitals. A feature is a sentence."""
    letters = [character for character in value if character.isalpha()]
    if not letters:
        return False
    return all(character.isupper() for character in letters)


def _remember(store: dict, key: tuple, feature: str) -> None:
    if not feature:
        return
    current = store.setdefault(key, [])
    if feature not in current:
        current.append(feature)


def read_features(sheet) -> dict:
    """Features for one application, category, and subcategory, and for a named product when the sheet says so."""
    store = {}
    left = {"application": "", "category": "", "subcategory": "", "name": ""}
    right = {"application": "", "category": "", "subcategory": "", "name": ""}
    for row in sheet.iter_rows(max_col=15, values_only=True):
        cells = list(row) + [None] * 15
        _group_from(left, cells[0], cells[1], cells[2])
        _group_from(right, cells[8], cells[9], cells[10])
        _named_feature(store, left, cells[3], cells[4])
        right_feature = _feature_text(cells[11])
        if right_feature and right["subcategory"]:
            _remember(store, _group_key(right), right_feature)
    return store


def _group_from(group: dict, application, category, subcategory) -> None:
    if application and str(application).strip().casefold() in APPLICATIONS:
        group["application"] = "outdoor" if "outdoor" in str(application).casefold() and "indoor" not in str(application).casefold() else str(application).strip()
        group["category"] = "" if category is None else str(category).strip()
        group["subcategory"] = "" if subcategory is None else str(subcategory).strip()
        group["name"] = ""
    elif subcategory and group["category"]:
        text = str(subcategory).strip()
        if any(note in text.casefold() for note in SKIP_NOTES):
            return
        group["subcategory"] = text
        group["name"] = ""


def _named_feature(store: dict, group: dict, primary, secondary) -> None:
    if not group["subcategory"]:
        return
    primary_text = _feature_text(primary)
    secondary_text = _feature_text(secondary)
    if primary_text and _is_heading(primary_text) and secondary_text:
        group["name"] = primary_text
        _remember(store, _group_key(group), secondary_text)
        return
    if primary_text and _is_heading(primary_text) and not secondary_text:
        group["name"] = primary_text
        return
    feature = secondary_text or primary_text
    if feature and not _is_heading(feature):
        _remember(store, _group_key(group), feature)


def _group_key(group: dict) -> tuple:
    application = group["application"].casefold()
    if "indoor" in application and "outdoor" in application:
        application = "both"
    elif "outdoor" in application:
        application = "outdoor"
    else:
        application = "indoor"
    return (
        application,
        match_key(group["category"]),
        match_key(group["subcategory"]),
        match_key(group["name"]),
    )


def features_for(store: dict, application: str, category: str, subcategory: str, name: str) -> list[str]:
    """The named product's features, or the features of its group when the sheet has no separate list."""
    category_key = match_key(category)
    subcategory_key = match_key(subcategory)
    name_key = match_key(name)
    uses = _uses(application)
    named = []
    for (use, cat, _sub, label), values in store.items():
        if use not in uses or cat != category_key or not label:
            continue
        if label == name_key or name_key in label or label in name_key:
            _extend(named, values)
    if named:
        return named
    found = []
    for (use, cat, sub, label), values in store.items():
        if use not in uses or cat != category_key or label:
            continue
        if _same_group(sub, subcategory_key) or (name_key and name_key in sub.split()):
            _extend(found, values)
    return found


def read_diagrams(sheet) -> dict:
    """A profile drawing for a product name, and a closer one when the sheet names the warehouse."""
    by_name = {}
    by_warehouse = {}
    category = ""
    product = ""
    for row in sheet.iter_rows(max_col=11, values_only=True):
        cells = list(row) + [None] * 11
        if cells[2]:
            category = str(cells[2]).strip()
        if cells[3]:
            product = str(cells[3]).strip()
        link = _drive_image(cells[6])
        if not link or not product:
            continue
        variant = "" if cells[4] is None else str(cells[4]).strip()
        if not variant:
            by_name[(match_key(category), match_key(product))] = link
            continue
        warehouse, variant_name = _variant(variant, product)
        by_warehouse[(match_key(variant_name), warehouse.casefold())] = link
    return {"name": by_name, "warehouse": by_warehouse}


def diagram_for(diagrams: dict, subcategory: str, name: str, warehouse: str) -> str:
    specific = diagrams["warehouse"].get((match_key(name), (warehouse or "").casefold()))
    if specific:
        return specific
    exact = diagrams["name"].get((match_key(subcategory), match_key(name)))
    if exact:
        return exact
    name_key = match_key(name)
    for (_group, product), link in diagrams["name"].items():
        if product == name_key or name_key in product or product in name_key:
            return link
    return ""


def _variant(value: str, product: str) -> tuple[str, str]:
    words = value.split()
    if words and words[0].isalpha() and words[0].isupper() and len(words[0]) <= 6:
        return words[0], " ".join(words[1:]) or product
    return "", product


def _drive_image(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    found = re.search(r"/d/([^/]+)", text)
    if not found:
        return ""
    return f"https://drive.google.com/thumbnail?id={found.group(1)}&sz=w800"


def _sheet_money(value) -> str:
    """Keep a sheet amount as pesos with two decimals. A blank cell stays blank."""
    if value in (None, ""):
        return ""
    text = str(value).replace("₱", "").replace("PHP", "").replace(",", "").strip()
    if not text:
        return ""
    try:
        return f"{Decimal(text).quantize(Decimal('0.01')):.2f}"
    except InvalidOperation:
        return ""


def read_row_accessories(row: tuple) -> list[dict]:
    """Accessory groups start after the selling price. Each group is name, size, cost, and price."""
    accessories = []
    index = 10
    while index < len(row) and row[index] not in (None, ""):
        name = str(row[index]).strip()
        size = ""
        if index + 1 < len(row) and row[index + 1] not in (None, ""):
            size = str(row[index + 1]).strip()
        label = accessory_label(name)
        if label:
            item = {"name": label, "size": size}
            cost = _sheet_money(row[index + 2] if index + 2 < len(row) else None)
            selling = _sheet_money(row[index + 3] if index + 3 < len(row) else None)
            if cost:
                item["cost"] = cost
            if selling:
                item["selling_price"] = selling
            accessories.append(item)
        index += 4
    return _unique(accessories)


def read_shared_accessories(sheet) -> dict:
    """Accessories that belong to every shade in a subcategory, such as screws and liquid nail."""
    store = {}
    group = {"application": "", "category": "", "subcategory": "", "except": ""}
    for row in sheet.iter_rows(max_col=13, values_only=True):
        cells = [cell for cell in row if cell not in (None, "")]
        if not cells:
            continue
        if _looks_like_product(cells):
            continue
        updated = _shared_group(cells)
        if updated:
            updated["except"] = _exception(cells)
            group = updated
            accessory = _shared_accessory(cells[3:])
        else:
            accessory = _shared_accessory(cells)
        if not accessory or not group["subcategory"]:
            continue
        key = (
            group["application"],
            match_key(group["category"]),
            match_key(group["subcategory"]),
            group["except"],
        )
        current = store.setdefault(key, [])
        if accessory not in current:
            current.append(accessory)
    return store


def shared_for(store: dict, application: str, category: str, subcategory: str, name: str = "") -> list[dict]:
    uses = _uses(application)
    category_key = match_key(category)
    subcategory_key = match_key(subcategory)
    name_key = match_key(name)
    found = []
    for (use, cat, sub, skipped), rows in store.items():
        if use not in uses or cat != category_key or not _same_group(sub, subcategory_key):
            continue
        if skipped and name_key and (name_key in skipped or skipped in name_key):
            continue
        for accessory in rows:
            if accessory not in found:
                found.append(accessory)
    return found


def _shared_group(cells: list) -> dict | None:
    labels = [str(cell).strip() for cell in cells[:4]]
    if not labels or labels[0].casefold() not in {"indoor", "outdoor", "outdoor"}:
        return None
    application = "outdoor" if "outdoor" in labels[0].casefold() else "indoor"
    category = labels[1] if len(labels) > 1 else ""
    subcategory = labels[2] if len(labels) > 2 else ""
    if not subcategory:
        return None
    return {"application": application, "category": category, "subcategory": subcategory}


def _uses(application: str) -> list[str]:
    if application == "both":
        return ["indoor", "outdoor", "both"]
    if application:
        return [application, "both"]
    return ["indoor", "both"]


def _same_group(left: str, right: str) -> bool:
    if not left or not right:
        return False
    return left == right or left in right or right in left


def _extend(found: list, values: list) -> None:
    for value in values:
        if value not in found:
            found.append(value)


def _exception(cells: list) -> str:
    for cell in cells:
        text = str(cell).casefold()
        if "except" not in text:
            continue
        return match_key(text.split("except", 1)[1].replace("*", " "))
    return ""


def _is_accessory_name(text: str) -> bool:
    folded = text.casefold()
    words = ("corner", "buckle", "screw", "tox", "nail", "joist", "foam", "clip", "adhesive")
    return any(word in folded for word in words)


def _looks_like_product(cells: list) -> bool:
    tokens = {str(cell).strip().casefold() for cell in cells}
    return "mbzw" in tokens or "ercm" in tokens


def _shared_accessory(cells: list) -> dict | None:
    for cell in cells:
        text = str(cell).strip()
        if not text or text.startswith("("):
            continue
        if text.casefold() in {"indoor", "outdoor", "wall", "ceiling", "flooring", "decking", "divider"}:
            continue
        if re.fullmatch(r"\d+(\.\d+)?", text):
            continue
        size = ""
        position = cells.index(cell)
        if position + 1 < len(cells):
            nxt = str(cells[position + 1]).strip()
            if not re.fullmatch(r"\d+(\.\d+)?", nxt):
                size = nxt
        if not _is_accessory_name(text):
            return None
        label = accessory_label(text)
        if not label:
            return None
        return {"name": label, "size": size}
    return None


def combine_accessories(shade_rows: list[dict], shared_rows: list[dict]) -> list[dict]:
    return _unique(shade_rows + shared_rows)


def _unique(rows: list[dict]) -> list[dict]:
    seen = {}
    order = []
    for row in rows:
        name = row.get("name")
        if not name:
            continue
        key = (name, row.get("size") or "")
        if key not in seen:
            order.append(key)
            seen[key] = {"name": name, "size": key[1]}
        current = seen[key]
        for field in ("selling_price", "cost"):
            if row.get(field) and not current.get(field):
                current[field] = row[field]
    return [seen[key] for key in order]
