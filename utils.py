# utils.py — shared helper functions used across multiple route files
from models import User, ContactInfo


def generate_uid(db) -> str:
    """
    Generate the next sequential user ID in the format U{NNN}.
    Reads current max from DB so it's always consistent regardless of
    which route is called. Named accounts (ADMIN001, STAFF001, HOSP001)
    don't start with 'U' so they are safely ignored by the filter.
    Thread-safety note: for SQLite single-writer mode this is fine.
    A production multi-writer DB should use an auto-increment sequence instead.
    """
    ids = db.query(User.userId).all()
    max_num = max(
        (int(u[0][1:]) for u in ids if u[0].startswith('U') and u[0][1:].isdigit()),
        default=0
    )
    next_num = max_num + 1
    # Pad to at least 3 digits to match seeded ID format (U001, U002, etc.)
    # For values > 999 this naturally produces U1000, U1001, etc. which is fine
    # as SQLite stores them as variable-length strings.
    return f"U{next_num:03d}"


def generate_cid(db) -> str:
    """
    Generate the next sequential contact ID in the format C{NNN}.
    Named contact IDs (CA001, CS001, CH001) have a letter after 'C'
    so isdigit() skips them — no collision risk.
    """
    ids = db.query(ContactInfo.contactId).all()
    max_num = max(
        (int(c[0][1:]) for c in ids if c[0].startswith('C') and c[0][1:].isdigit()),
        default=0
    )
    next_num = max_num + 1
    return f"C{next_num:03d}"
