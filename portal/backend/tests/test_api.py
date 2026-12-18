from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from rna_portal import search
from rna_portal.api import app, get_session
from rna_portal.models import Molecule, MoleculeFile, SheetCollection

NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)


def f(path, kind, source, size=10):
    return MoleculeFile(path=path, kind=kind, source=source, size=size, mtime=NOW)


@pytest.fixture
def client(engine, typesense, tmp_path, monkeypatch):
    thumbs = tmp_path / "thumbnails"
    thumbs.mkdir()
    (thumbs / "Mol9_gRNAde.png").write_bytes(b"\x89PNG fake")
    (tmp_path / "secret.png").write_bytes(b"outside")
    (thumbs / "notes.txt").write_text("not a png")
    monkeypatch.setenv("CATALOG_THUMBNAIL_DIR", str(thumbs))
    monkeypatch.delenv("CATALOG_SERVE_FILES", raising=False)  # portal/.env sets it for local runs

    with Session(engine) as s:
        s.add_all([
            Molecule(
                id="Mol9_gRNAde", name="gRNAde", pdb_id="10ZT", resolution_a=2.97, nomask_resolution_a=3.5,
                particle_count=479673, fsc05_a=3.88, nomask_fsc05_a=4.84, point_group="C1",
                thumbnail_path="Mol9_gRNAde.png", scanned_at=NOW,
                files=[
                    f("Mol9_gRNAde/PDB_deposit/10ZT.pdb", "model", "deposited"),
                    f("Mol9_gRNAde/Predicted_Models/model_0.cif", "model", "predicted"),
                    f("Mol9_gRNAde/CryoEM/Maps/a b#c%.mrc", "map", "experimental", 300_000_000),
                ],
            ),
            Molecule(id="Mol 9", name="Mol 9", scanned_at=NOW),
            SheetCollection(name="Mol9_gRNAde", fields={"Microscope": "Janelia Krios4", "Movies": "12,345"}),
            SheetCollection(name="Mol9", fields={"Microscope": "Krios4"}),  # not its folder
            SheetCollection(name="Mol2_alpha", fields={"Microscope": "Krios3", "Movies": "5000"}),
            # Two rows: a mistake in the sheet, so the list shows neither.
            SheetCollection(name="Mol 9", fields={"Microscope": "Krios1", "Movies": "1"}),
            SheetCollection(name="Mol 9", fields={"Microscope": "Krios2"}),
            Molecule(
                id="Mol2_alpha", name="alpha", resolution_a=3.5, nomask_resolution_a=4.1, particle_count=200000,
                scanned_at=NOW,
                files=[f("Mol2_alpha/Predicted_Models/a.cif", "model", "predicted"), f("Mol2_alpha/m/b.png", "micrograph", "other")],
            ),
        ])
        s.commit()
    search.reindex(engine)

    def session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = session
    yield TestClient(app)
    app.dependency_overrides.clear()


def file_id(client, name):
    files = client.get("/molecules/Mol9_gRNAde").json()["files"]
    return next(x["id"] for x in files if x["name"] == name)


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def ids(client, **params):
    r = client.get("/molecules", params=params)
    assert r.status_code == 200, r.text
    return [m["id"] for m in r.json()["molecules"]]


def test_list_molecules(client):
    body = client.get("/molecules").json()
    assert (body["found"], body["total"]) == (3, 3)
    # Names A to Z, ignoring case.
    assert [r["id"] for r in body["molecules"]] == ["Mol2_alpha", "Mol9_gRNAde", "Mol 9"]
    mol9 = body["molecules"][1]
    assert (mol9["name"], mol9["pdb_id"], mol9["resolution_a"]) == ("gRNAde", "10ZT", 2.97)
    assert (mol9["nomask_resolution_a"], mol9["particle_count"]) == (3.5, 479673)
    assert (mol9["movies"], mol9["microscope"]) == (12345, "Janelia Krios4")
    assert (body["molecules"][2]["movies"], body["molecules"][2]["microscope"]) == (None, None)
    assert mol9["thumbnail_url"] == "/api/thumbnails/Mol9_gRNAde.png"
    assert mol9["scanned_at"] == "2026-10-01T00:00:00Z"
    assert body["molecules"][2]["thumbnail_url"] is None
    assert body["facets"]["kinds"] == {"model": 2, "map": 1, "micrograph": 1}


@pytest.mark.parametrize("q, expected", [
    ("grna", ["Mol9_gRNAde"]),
    ("RNAde", ["Mol9_gRNAde"]),  # infix
    ("10zt", ["Mol9_gRNAde"]),
    ("Mol2", ["Mol2_alpha"]),
    ("nothing", []),
])
def test_search_text(client, q, expected):
    assert ids(client, q=q) == expected


@pytest.mark.parametrize("params, expected", [
    ({"kind": "map"}, ["Mol9_gRNAde"]),
    ({"kind": ["model", "micrograph"]}, ["Mol2_alpha"]),  # every listed kind
    ({"max_resolution": 3}, ["Mol9_gRNAde"]),  # no resolution: excluded
    ({"kind": "model", "max_resolution": 3}, ["Mol9_gRNAde"]),
    ({"max_nomask_resolution": 3.8}, ["Mol9_gRNAde"]),
    ({"min_particles": 300000}, ["Mol9_gRNAde"]),
    ({"min_particles": 200000}, ["Mol2_alpha", "Mol9_gRNAde"]),  # at least: inclusive
    ({"min_movies": 5000}, ["Mol2_alpha", "Mol9_gRNAde"]),  # sheet counts such as "12,345"
    ({"min_movies": 6000}, ["Mol9_gRNAde"]),
    ({"microscope": "Krios3"}, ["Mol2_alpha"]),
    ({"microscope": ["Krios3", "Janelia Krios4"]}, ["Mol2_alpha", "Mol9_gRNAde"]),  # any listed
])
def test_filters(client, params, expected):
    assert ids(client, **params) == expected


def test_facets_count_within_the_results(client):
    facets = client.get("/molecules", params={"kind": "micrograph"}).json()["facets"]
    assert facets["kinds"] == {"model": 1, "micrograph": 1}


def test_microscope_counts_ignore_the_picked_microscopes(client):
    facets = client.get("/molecules", params={"microscope": "Krios3", "kind": "model"}).json()["facets"]
    assert facets["microscope"] == {"Krios3": 1, "Janelia Krios4": 1}
    assert facets["kinds"] == {"model": 1, "micrograph": 1}  # still within the results


@pytest.mark.parametrize("sort, order, expected", [
    ("resolution_a", "asc", ["Mol9_gRNAde", "Mol2_alpha", "Mol 9"]),
    ("resolution_a", "desc", ["Mol2_alpha", "Mol9_gRNAde", "Mol 9"]),  # blanks stay last
    ("nomask_resolution_a", "asc", ["Mol9_gRNAde", "Mol2_alpha", "Mol 9"]),
    ("particle_count", "desc", ["Mol9_gRNAde", "Mol2_alpha", "Mol 9"]),
    ("pdb_id", "asc", ["Mol9_gRNAde", "Mol2_alpha", "Mol 9"]),
    ("movies", "desc", ["Mol9_gRNAde", "Mol2_alpha", "Mol 9"]),
    ("microscope", "asc", ["Mol9_gRNAde", "Mol2_alpha", "Mol 9"]),
    ("name", "desc", ["Mol 9", "Mol9_gRNAde", "Mol2_alpha"]),
])
def test_sort(client, sort, order, expected):
    assert ids(client, sort=sort, order=order) == expected


def test_pages(client):
    assert ids(client, per_page=2) == ["Mol2_alpha", "Mol9_gRNAde"]
    body = client.get("/molecules", params={"per_page": 2, "page": 2}).json()
    assert ([m["id"] for m in body["molecules"]], body["found"]) == (["Mol 9"], 3)


def test_total_ignores_the_search(client):
    body = client.get("/molecules", params={"min_particles": 300000}).json()
    assert (body["found"], body["total"]) == (1, 3)


@pytest.mark.parametrize("params", [
    {"kind": "nope"}, {"sort": "path"}, {"max_resolution": "inf"}, {"max_resolution": 0},
    {"max_nomask_resolution": 0}, {"min_particles": 0}, {"min_particles": 1.5},
    {"per_page": 251}, {"page": 0}, {"q": "x" * 201}, {"min_movies": 0}, {"microscope": "a`b"},
])
def test_bad_params_are_422(client, params):
    assert client.get("/molecules", params=params).status_code == 422


def test_search_unavailable_is_503(client, monkeypatch):
    monkeypatch.setenv("CATALOG_TYPESENSE_URL", "http://127.0.0.1:9")
    search.client.cache_clear()
    assert client.get("/molecules").status_code == 503


def test_molecule_detail(client):
    body = client.get("/molecules/Mol9_gRNAde").json()
    assert body["nomask_resolution_a"] == 3.5
    assert body["particle_count"] == 479673
    assert (body["nomask_fsc05_a"], body["fsc05_a"], body["point_group"]) == (4.84, 3.88, "C1")
    assert body["collections"] == [{"Microscope": "Janelia Krios4", "Movies": "12,345"}]
    by_name = {x["name"]: x for x in body["files"]}
    pdb = by_name["10ZT.pdb"]
    assert (pdb["kind"], pdb["source"], pdb["path"]) == ("model", "deposited", "Mol9_gRNAde/PDB_deposit/10ZT.pdb")
    assert pdb["url"] == f"/api/files/{pdb['id']}"
    assert by_name["a b#c%.mrc"]["size"] == 300_000_000


def test_molecule_id_with_space(client):
    r = client.get("/molecules/Mol%209")
    assert r.status_code == 200 and r.json()["files"] == [] and len(r.json()["collections"]) == 2


def test_unknown_molecule_is_404(client):
    assert client.get("/molecules/Nope").status_code == 404


def test_file_redirect_encodes_path(client):
    r = client.get(f"/files/{file_id(client, 'a b#c%.mrc')}")
    assert r.status_code == 200
    assert r.headers["x-accel-redirect"] == "/internal/data/Mol9_gRNAde/CryoEM/Maps/a%20b%23c%25.mrc"
    assert r.headers["content-disposition"].startswith("attachment;")  # maps download
    assert r.content == b""


def test_model_file_is_inline(client):
    r = client.get(f"/files/{file_id(client, '10ZT.pdb')}")
    assert r.headers["x-accel-redirect"] == "/internal/data/Mol9_gRNAde/PDB_deposit/10ZT.pdb"
    assert r.headers["content-disposition"].startswith("inline;")
    assert r.headers["content-type"].startswith("chemical/x-pdb")


def test_serve_files_sends_the_body(client, tmp_path, monkeypatch):
    model = tmp_path / "data/Mol9_gRNAde/PDB_deposit/10ZT.pdb"
    model.parent.mkdir(parents=True)
    model.write_text("HEADER\n")
    monkeypatch.setenv("CATALOG_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("CATALOG_SERVE_FILES", "1")
    r = client.get(f"/files/{file_id(client, '10ZT.pdb')}")
    assert r.content == b"HEADER\n"
    assert "x-accel-redirect" not in r.headers
    assert r.headers["content-disposition"].startswith("inline;")


def test_unknown_file_is_404(client):
    assert client.get("/files/999999").status_code == 404


def test_thumbnail(client):
    r = client.get("/thumbnails/Mol9_gRNAde.png")
    assert r.status_code == 200 and r.content == b"\x89PNG fake"
    assert r.headers["content-type"] == "image/png"


@pytest.mark.parametrize("path", ["../secret.png", "notes.txt", "missing.png"])
def test_thumbnail_rejects_other_paths(client, path):
    assert client.get(f"/thumbnails/{path}").status_code == 404


def test_metrics_without_split_columns(client):
    body = client.get("/metrics").json()
    # The sheet rows have no RNA Sample column, so no stage counts anything, and no Date.
    assert not any(body.values())
    assert "unique_rna" in body and "not_modeled" in body


def test_metrics_lists_the_names_each_stage_counts(client, engine):
    seen = {"Prepped?": "Yes", "Scientist": "Nick"}
    with Session(engine) as s, s.begin():
        s.add_all(Molecule(id=f"M{r}", name="m", resolution_a=r, scanned_at=NOW) for r in (3.49, 4.99, 5.0))
        s.add_all([
            SheetCollection(name="", fields={"RNA Sample": "Mol110"}),
            SheetCollection(name="", fields={"RNA Sample": "INFG", **seen, "Structure?": "No"}),
            SheetCollection(name="", fields={"RNA Sample": "Bcl1", **seen}),
            # Mol9_gRNAde has a deposited model; Mol2_alpha only a predicted one, at 3.5 Å.
            SheetCollection(name="Mol9_gRNAde, Mol2_alpha", fields={"RNA Sample": "Mol9", **seen, "Structure?": "Yes"}),
            SheetCollection(name="M3.49, M4.99", fields={"RNA Sample": "A", **seen, "Structure?": "Yes"}),
            SheetCollection(name="M5.0", fields={"RNA Sample": "B", **seen, "Structure?": "Yes", "Date": "2025/10/04"}),
            SheetCollection(name="Mol 9", fields={"RNA Sample": "C", **seen, "Structure?": "Yes"}),  # no log
            SheetCollection(name="Pli", fields={"RNA Sample": "Pli", **seen, "Structure?": "Yes"}),  # no folder
        ])
    assert client.get("/metrics").json() == {
        "unique_rna": ["A", "B", "Bcl1", "C", "INFG", "Mol110", "Mol9", "Pli"],
        "prepped": ["A", "B", "Bcl1", "C", "INFG", "Mol9", "Pli"],
        "failed_prep": [],
        "not_prepped": ["Mol110"],
        "collected": ["A", "B", "Bcl1", "C", "INFG", "Mol9", "Pli"],
        "not_collected": [],
        "processing": ["Bcl1"],
        "no_go": ["INFG"],
        "more_states": ["M4.99", "Mol2_alpha"],
        "structure": ["M3.49", "M4.99", "M5.0", "Mol 9", "Mol2_alpha", "Mol9_gRNAde", "Pli"],
        "high_res": ["M3.49", "Mol9_gRNAde"],
        "med_res": ["M4.99", "Mol2_alpha"],  # 3.5 is the first medium value
        "low_res": ["M5.0"],
        "resolution_pending": ["Mol 9", "Pli"],
        "modeled": ["Mol9_gRNAde"],
        "not_modeled": ["M3.49", "M4.99", "M5.0", "Mol2_alpha"],
        "timeline": [{"label": "B", "date": "2025-10-04", "solved": True}],
    }
    # Unnamed rows belong to no molecule.
    assert client.get("/molecules/Mol9_gRNAde").json()["collections"] == [
        {"Microscope": "Janelia Krios4", "Movies": "12,345"}
    ]


def test_metrics_counts_only_the_draft_tab_when_the_scanner_read_one(client, engine):
    with Session(engine) as s, s.begin():
        s.add_all([
            SheetCollection(name="metrics:Pli", fields={"RNA Sample": "Pli", "Date": "2025/10/04"}),
            SheetCollection(name="metrics:", fields={"RNA Sample": "INFG"}),
        ])
    body = client.get("/metrics").json()
    assert body["unique_rna"] == ["INFG", "Pli"]
    assert body["timeline"] == [{"label": "Pli", "date": "2025-10-04", "solved": True}]
    # Browsing still reads the live tab's rows.
    assert client.get("/molecules/Mol9_gRNAde").json()["collections"] == [
        {"Microscope": "Janelia Krios4", "Movies": "12,345"}
    ]
