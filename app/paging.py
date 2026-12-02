"""Ten rows at a time, newest first. The next page is loaded when it is opened."""

PAGE_SIZE = 10


def clean_page(page: int) -> int:
    return page if page >= 1 else 1


def page_result(items: list, total: int, page: int) -> dict:
    return {
        "items": items,
        "page": page,
        "page_size": PAGE_SIZE,
        "total": total,
    }
