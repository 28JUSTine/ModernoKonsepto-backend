"""The terms printed on sales documents. Reports do not use this list."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .letterhead import TERMS
from .models import DocumentSetting


def term_lines(db: Session) -> list[str]:
    row = db.scalar(select(DocumentSetting).order_by(DocumentSetting.id))
    text = row.terms if row and row.terms.strip() else "\n".join(TERMS)
    return [line.strip() for line in text.splitlines() if line.strip()]


def terms_text(db: Session) -> str:
    return "\n".join(term_lines(db))


def save_terms(db: Session, text: str) -> str:
    cleaned = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    row = db.scalar(select(DocumentSetting).order_by(DocumentSetting.id))
    if row is None:
        row = DocumentSetting(terms=cleaned)
        db.add(row)
    else:
        row.terms = cleaned
    db.commit()
    return cleaned
