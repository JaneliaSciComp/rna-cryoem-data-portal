"""The team's data collection sheet (one tab of a Google Sheet): one row
per grid collected, with the microscope settings. A row belongs to the molecule whose folder name
is its RNA Portal Name; rows for grids that aren't on the portal are kept but match nothing
(a row with no RNA Portal Name is kept under the name ""). The metrics count over every row.
"""
import csv
import io
import json
from collections.abc import Iterable
from datetime import date, datetime

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from rna_portal.models import Molecule, SheetCollection

# The scope the Drive mount's rclone already uses; the export URL needs no Sheets API.
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
# The column that names the molecule folder. Its row is the header: rows above it are a title.
NAME_COLUMN = "RNA Portal Name"


def fetch_csv(sheet_id: str, gid: str, key_json: str) -> str:
    """One tab of the sheet as CSV, read as the service account the sheet is shared with."""
    creds = service_account.Credentials.from_service_account_info(json.loads(key_json), scopes=SCOPES)
    resp = AuthorizedSession(creds).get(
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/export",
        params={"format": "csv", "gid": gid},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.content.decode("utf-8")


def collections(text: str) -> dict[str, list[dict[str, str]]]:
    """{grid name: [{column: value, ...}, ...]}, one dict per row in sheet order, blank cells
    left out. Rows with no name are under "". Raises ValueError if there's no header row, so a changed layout can't look like an
    empty sheet."""
    rows = list(csv.reader(io.StringIO(text)))
    at = next((i for i, row in enumerate(rows) if NAME_COLUMN in (c.strip() for c in row)), None)
    if at is None:
        raise ValueError(f"no {NAME_COLUMN!r} header row")
    header = [c.strip() for c in rows[at]]
    if dup := {h for h in header if h and header.count(h) > 1}:
        # zip(header, row) would keep only the last column of each.
        raise ValueError(f"duplicate header columns: {sorted(dup)}")
    out: dict[str, list[dict[str, str]]] = {}
    for row in rows[at + 1:]:
        fields = {h: v.strip() for h, v in zip(header, row) if h and v.strip()}
        if fields:
            out.setdefault(fields.pop(NAME_COLUMN, ""), []).append(fields)
    return out


# shortcut: the metrics draft tab's rows share the table under this prefix, which no molecule folder
# has, so browsing ignores them. Remove it, and CATALOG_METRICS_SHEET_GID, once the live tab has
# the split columns. Until then the live tab's RNA Sample cells hold the sample and grid label
# together ("GUK1 b1g1"), so `pipeline` would miscount them.
METRICS_PREFIX = "metrics:"


def _names(cell: str) -> list[str]:
    """The names in a comma-separated cell."""
    return [name for part in cell.split(",") if (name := part.strip())]


def pipeline(rows: Iterable[tuple[str, dict[str, str]]]) -> dict[str, list[str]]:
    """The names each stage of the team's pipeline counts, from (RNA Portal Name, fields) rows:
    {stage: [name, ...]}, sorted. The sheet has a row per grid, so the stages are rolled up per
    unique RNA: an RNA Sample, whatever its Construct, case, or padding, named as its first row
    spells it. A pooled collection lists its RNAs in the cell, comma-separated, and each counts.

    An RNA is prepped when any of its rows has a Prepped? of Yes, else any Failed makes it a
    failed prep, else it's not prepped yet. A prepped RNA is collected when any row has a
    Scientist. Over a collected RNA's rows with a Scientist: any Structure? of Yes makes it a
    structure, else any blank leaves it processing, else it's a no-go.
    `structure` lists RNA Portal Names, not samples: every name on a structure RNA's rows, or
    the sample when it has none yet. `more_states` is each row's portal names after its first: the
    extra structures one dataset gave."""
    out: dict[str, list[str]] = {
        stage: []
        for stage in (
            "unique_rna", "prepped", "failed_prep", "not_prepped", "collected", "not_collected",
            "more_states", "processing", "no_go", "structure",
        )
    }
    rnas: dict[str, tuple[str, list[tuple[list[str], dict[str, str]]]]] = {}  # by casefolded sample
    for cell, row in rows:
        names = _names(cell)
        out["more_states"] += names[1:]
        for sample in _names(row.get("RNA Sample", "")):
            rnas.setdefault(sample.casefold(), (sample, []))[1].append((names, row))
    for label, mine in rnas.values():
        out["unique_rna"].append(label)
        prep = {row.get("Prepped?", "").casefold() for _, row in mine}
        if "yes" not in prep:
            out["failed_prep" if "failed" in prep else "not_prepped"].append(label)
            continue
        out["prepped"].append(label)
        answers = {row.get("Structure?", "").casefold() for _, row in mine if row.get("Scientist")}
        if not answers:
            out["not_collected"].append(label)
            continue
        out["collected"].append(label)
        if "yes" in answers:
            # Not deduplicated across RNAs: a name the sheet gives two RNAs shows twice.
            out["structure"] += list(dict.fromkeys(n for names, _ in mine for n in names)) or [label]
        else:
            out["processing" if "" in answers else "no_go"].append(label)
    return {stage: sorted(names, key=str.casefold) for stage, names in out.items()}


def _day(text: str) -> date | None:
    """A sheet Date cell (2026/01/14), or None when it's blank or written another way."""
    try:
        return datetime.strptime(text.strip(), "%Y/%m/%d").date()
    except ValueError:
        return None


def timeline(rows: Iterable[tuple[str, dict[str, str]]]) -> list[dict[str, str | bool]]:
    """Each unique RNA the team collected (an RNA Sample, as `pipeline` counts `unique_rna`), from
    (RNA Portal Name, fields) rows: [{"label", "date" (ISO), "solved"}, ...], oldest first. An RNA
    is solved when any of its rows has a portal name, whatever the Construct. Its date is that
    of its first row with a portal name, or of its first row when it has none. A row with no
    readable Date can't date an RNA, and an RNA with no dated row is left out."""
    found: dict[str, tuple[bool, date, str]] = {}  # by casefolded sequence; solved sorts last
    solved: set[str] = set()
    for name, row in rows:
        # The draft tab renamed Date; the live tab hasn't.
        day = _day(row.get("Data Collection Date") or row.get("Date", ""))
        for seq in filter(None, (s.strip() for s in row.get("RNA Sample", "").split(","))):
            key = seq.casefold()
            if name:
                solved.add(key)
            if day:
                # A dated named row beats any unnamed row; then the earlier date.
                found[key] = min(found.get(key, (True, date.max, "")), (not name, day, seq))
    entries = sorted((day, label, key in solved) for key, (_, day, label) in found.items())
    return [{"label": label, "date": day.isoformat(), "solved": ok} for day, label, ok in entries]


def sync(engine: Engine, collections: dict[str, list[dict[str, str]]]) -> list[str]:
    """Replace the catalog's copy of the sheet with `collections` (see above). Returns the
    molecule folders no row names."""
    with Session(engine) as session, session.begin():
        session.execute(delete(SheetCollection))
        session.add_all(SheetCollection(name=n, fields=f) for n, rows in collections.items() for f in rows)
        folders = session.scalars(select(Molecule.id).order_by(Molecule.id)).all()
    return [f for f in folders if f not in collections]
