import json
import os
import shutil
import socketserver
import threading
from http.server import BaseHTTPRequestHandler

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from rna_portal import parsers
from rna_portal.models import Molecule, MoleculeFile, SheetCollection
from rna_portal.scanner import RootUnavailable, refresh_listings, scan, warm
from rna_portal.sheet import sync as sync_sheet
from samples import cryosparc_log, header_line

TREE = {
    "Mol9_gRNAde/PDB_deposit/10ZT.pdb": header_line("13-FEB-26", "10ZT") + "END\n",
    "Mol9_gRNAde/PDB_deposit/emd_75574.map": "map",
    "Mol9_gRNAde/Predicted_Models/fold_p20_grnade2_model_0.cif": "data_x\n",
    "Mol9_gRNAde/Predicted_Models/terms_of_use.md": "terms",
    "Mol9_gRNAde/CryoEM/Maps/cryosparc_P93_J300_json.log": cryosparc_log(2.97),
    "Mol9_gRNAde/CryoEM/Maps/J300_fsc_iteration_009.png": "png",
    "Mol9_gRNAde/CryoEM/Micrographs/J1_raw_data_001.png": "png",
    "Mol9_gRNAde/Sequence/mol9_oi.fasta": ">mol9\nGGAC\n",
    "Mol23_TrpHolo/PDB_entry/D_1000307649_model-annotate_P1.pdb": header_line("29-APR-26", "13CQ"),
    "Mol23_TrpHolo/CryoEM/Maps/cryosparc_P106_J77_json.log": cryosparc_log(2.77),
}


@pytest.fixture
def root(tmp_path):
    data = tmp_path / "data"
    for rel, content in TREE.items():
        (data / rel).parent.mkdir(parents=True, exist_ok=True)
        (data / rel).write_text(content)
    return data


@pytest.fixture
def thumbs(tmp_path):
    return tmp_path / "thumbnails"


class FakeRender:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, model, out):
        self.calls.append(model)
        if self.fail:
            raise RuntimeError("OVITO crashed")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"png")


def molecule(engine, mol_id):
    with Session(engine) as s:
        m = s.get(Molecule, mol_id)
        if m is not None:
            m.files  # load before the session closes
        return m


def touch_later(path, content):
    path.write_text(content)
    t = path.stat().st_mtime + 10
    os.utime(path, (t, t))


def test_first_scan_catalogs_molecules(engine, root, thumbs):
    render = FakeRender()
    result = scan(engine, root, thumbs, render)

    assert result.added == ["Mol23_TrpHolo", "Mol9_gRNAde"]
    m = molecule(engine, "Mol9_gRNAde")
    assert (m.name, m.pdb_id, m.resolution_a) == ("gRNAde", "10ZT", pytest.approx(2.97))
    assert m.nomask_resolution_a == 3.5
    assert m.particle_count == 479673
    assert (m.nomask_fsc05_a, m.fsc05_a, m.point_group) == (4.84, 3.88, "C1")
    assert m.thumbnail_path == "Mol9_gRNAde.png" and (thumbs / "Mol9_gRNAde.png").is_file()
    assert {(f.path.split("/")[-1], f.kind, f.source) for f in m.files} == {
        ("10ZT.pdb", "model", "deposited"),
        ("emd_75574.map", "map", "deposited"),
        ("fold_p20_grnade2_model_0.cif", "model", "predicted"),
        ("cryosparc_P93_J300_json.log", "log", "experimental"),
        ("J300_fsc_iteration_009.png", "plot", "experimental"),
        ("J1_raw_data_001.png", "micrograph", "experimental"),
        ("mol9_oi.fasta", "sequence", "other"),
    }
    assert root / "Mol9_gRNAde/PDB_deposit/10ZT.pdb" in render.calls  # deposited model first
    assert molecule(engine, "Mol23_TrpHolo").pdb_id == "13CQ"


def test_unchanged_rescan_writes_nothing(engine, root, thumbs):
    scan(engine, root, thumbs, FakeRender())
    before = molecule(engine, "Mol9_gRNAde").scanned_at
    render = FakeRender()

    result = scan(engine, root, thumbs, render)

    assert result.unchanged == ["Mol23_TrpHolo", "Mol9_gRNAde"]
    assert result.added == result.updated == result.deleted == []
    assert render.calls == []
    assert molecule(engine, "Mol9_gRNAde").scanned_at == before


def test_changed_file_updates_the_molecule(engine, root, thumbs):
    scan(engine, root, thumbs, FakeRender())
    touch_later(root / "Mol9_gRNAde/CryoEM/Maps/cryosparc_P93_J300_json.log", cryosparc_log(2.5))

    result = scan(engine, root, thumbs, FakeRender())

    assert result.updated == ["Mol9_gRNAde"]
    assert molecule(engine, "Mol9_gRNAde").resolution_a == pytest.approx(2.5)


def test_newer_parser_rereads_unchanged_molecules(engine, root, thumbs, monkeypatch):
    scan(engine, root, thumbs, FakeRender())
    monkeypatch.setattr(parsers, "PARSER_VERSION", parsers.PARSER_VERSION + 1)
    render = FakeRender()

    result = scan(engine, root, thumbs, render)

    assert result.updated == ["Mol23_TrpHolo", "Mol9_gRNAde"]
    assert molecule(engine, "Mol9_gRNAde").parsed_version == parsers.PARSER_VERSION
    assert render.calls == []  # the thumbnails don't depend on the parsers
    assert scan(engine, root, thumbs, FakeRender()).unchanged == ["Mol23_TrpHolo", "Mol9_gRNAde"]


def test_deleted_file_removes_its_row(engine, root, thumbs):
    scan(engine, root, thumbs, FakeRender())
    (root / "Mol9_gRNAde/PDB_deposit/emd_75574.map").unlink()

    result = scan(engine, root, thumbs, FakeRender())

    assert result.updated == ["Mol9_gRNAde"]
    assert not any(f.path.endswith(".map") for f in molecule(engine, "Mol9_gRNAde").files)


def test_deleted_molecule_removes_its_rows(engine, root, thumbs):
    scan(engine, root, thumbs, FakeRender())
    shutil.rmtree(root / "Mol23_TrpHolo")

    result = scan(engine, root, thumbs, FakeRender())

    assert result.deleted == ["Mol23_TrpHolo"]
    with Session(engine) as s:
        assert s.scalars(select(MoleculeFile).where(MoleculeFile.molecule_id == "Mol23_TrpHolo")).all() == []


@pytest.mark.parametrize("break_root", ["empty", "missing"])
def test_unavailable_root_changes_nothing(engine, root, thumbs, break_root):
    scan(engine, root, thumbs, FakeRender())
    shutil.rmtree(root)
    if break_root == "empty":
        root.mkdir()  # the mount is up but lists nothing, as during a Drive outage

    with pytest.raises(RootUnavailable):
        scan(engine, root, thumbs, FakeRender())

    assert molecule(engine, "Mol9_gRNAde") is not None
    assert molecule(engine, "Mol23_TrpHolo") is not None


def test_one_failing_molecule_doesnt_stop_the_scan(engine, root, thumbs, monkeypatch):
    real = parsers.resolution_a

    def flaky(path):
        if "Mol23" in str(path):
            raise OSError("Drive read failed")
        return real(path)

    monkeypatch.setattr(parsers, "resolution_a", flaky)
    result = scan(engine, root, thumbs, FakeRender())

    assert result.failed == ["Mol23_TrpHolo"]
    assert result.added == ["Mol9_gRNAde"]
    assert molecule(engine, "Mol23_TrpHolo") is None  # its transaction rolled back


def test_render_failure_keeps_molecule(engine, root, thumbs):
    result = scan(engine, root, thumbs, FakeRender(fail=True))

    assert result.failed == []
    assert result.added == ["Mol23_TrpHolo", "Mol9_gRNAde"]
    assert molecule(engine, "Mol9_gRNAde").thumbnail_path is None


def test_molecule_without_models_is_listed(engine, root, thumbs):
    plots = root / "Mol5_Plots/CryoEM/Maps"
    plots.mkdir(parents=True)
    (plots / "J1_fsc.png").write_text("png")
    (root / "Mol6_Empty").mkdir()
    (root / "Mol6_Empty/notes.md").write_text("nothing the scanner catalogs")
    render = FakeRender()

    result = scan(engine, root, thumbs, render)

    assert {"Mol5_Plots", "Mol6_Empty"} <= set(result.added)
    m = molecule(engine, "Mol5_Plots")
    assert (m.thumbnail_path, m.pdb_id, m.resolution_a) == (None, None, None)
    assert [f.kind for f in m.files] == ["plot"]
    assert molecule(engine, "Mol6_Empty").files == []
    assert not any("Mol5_Plots" in str(c) or "Mol6_Empty" in str(c) for c in render.calls)


def test_thumbnail_falls_back_to_a_predicted_model(engine, root, thumbs):
    (root / "Mol9_gRNAde/PDB_deposit/10ZT.pdb").unlink()
    render = FakeRender()

    scan(engine, root, thumbs, render)

    assert root / "Mol9_gRNAde/Predicted_Models/fold_p20_grnade2_model_0.cif" in render.calls


def test_warm_reads_what_the_page_loads_and_skips_missing_files(engine, root, thumbs):
    scan(engine, root, thumbs, FakeRender())
    (root / "Mol9_gRNAde/CryoEM/Micrographs/J1_raw_data_001.png").unlink()

    assert warm(engine, root) == [
        "Mol23_TrpHolo/PDB_entry/D_1000307649_model-annotate_P1.pdb",
        "Mol9_gRNAde/CryoEM/Maps/J300_fsc_iteration_009.png",
        "Mol9_gRNAde/PDB_deposit/10ZT.pdb",
        "Mol9_gRNAde/Predicted_Models/fold_p20_grnade2_model_0.cif",
        "Mol9_gRNAde/Sequence/mol9_oi.fasta",
    ]


@pytest.fixture
def fake_rclone(tmp_path):
    """A stand-in for the mount's rclone rc socket. Set .reply; read .requests."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.requests.append((self.path, json.loads(body)))
            status, reply = server.reply
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *args):
            pass

    path = tmp_path / "rc.sock"
    server = socketserver.UnixStreamServer(str(path), Handler)
    server.path, server.requests, server.reply = path, [], (200, {"result": {"": "OK"}})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_refresh_listings_asks_rclone_for_the_whole_tree(fake_rclone):
    refresh_listings(fake_rclone.path)
    assert fake_rclone.requests == [("/vfs/refresh", {"recursive": "true"})]


@pytest.mark.parametrize("reply", [
    (200, {"result": {"": "file does not exist"}}),
    (403, {"error": "authentication must be set up"}),
])
def test_refresh_listings_failure_is_root_unavailable(fake_rclone, reply):
    fake_rclone.reply = reply
    with pytest.raises(RootUnavailable):
        refresh_listings(fake_rclone.path)


def test_refresh_listings_without_rclone_is_root_unavailable(tmp_path):
    with pytest.raises(RootUnavailable):
        refresh_listings(tmp_path / "missing.sock")


def test_sync_sheet_replaces_the_rows_and_reports_unmatched_folders(engine, root, thumbs):
    scan(engine, root, thumbs, FakeRender())
    assert sync_sheet(engine, {"Mol9_gRNAde": [{"kV": "300"}], "Grid1 b1g1": [{"kV": "300"}]}) == ["Mol23_TrpHolo"]
    assert sync_sheet(engine, {"Mol9_gRNAde": [{"kV": "300"}, {"kV": "200"}]}) == ["Mol23_TrpHolo"]
    with Session(engine) as s:
        rows = [(r.name, r.fields) for r in s.scalars(select(SheetCollection).order_by(SheetCollection.id))]
    assert rows == [("Mol9_gRNAde", {"kV": "300"}), ("Mol9_gRNAde", {"kV": "200"})]


def test_scan_keeps_unnamed_sheet_rows_without_calling_them_duplicates(engine, monkeypatch, caplog):
    from rna_portal import scanner, sheet

    monkeypatch.setenv("CATALOG_SHEET_ID", "sheet")
    monkeypatch.setenv("CATALOG_SHEET_KEY", "{}")
    monkeypatch.setattr(sheet, "fetch_csv", lambda *a: "RNA Portal Name,kV\n,300\n,200\nMol9_gRNAde,300\n")
    with caplog.at_level("INFO"):
        assert scanner._sync_sheet() is True
    with Session(engine) as s:
        names = s.scalars(select(SheetCollection.name).order_by(SheetCollection.id)).all()
    assert names == ["", "", "Mol9_gRNAde"]
    assert "more than one data collection sheet row" not in caplog.text
    assert "read 3 rows from the data collection sheet" in caplog.text


def test_scan_keeps_the_metrics_draft_tab_under_a_prefix(engine, monkeypatch, caplog):
    from rna_portal import scanner, sheet

    monkeypatch.setenv("CATALOG_SHEET_ID", "sheet")
    monkeypatch.setenv("CATALOG_SHEET_GID", "1")
    monkeypatch.setenv("CATALOG_METRICS_SHEET_GID", "2")
    monkeypatch.setenv("CATALOG_SHEET_KEY", "{}")
    tabs = {
        "1": "RNA Portal Name,RNA Sample\nMol9_gRNAde,Mol9 b1g1\n",
        "2": "RNA Portal Name,RNA Sequence\nMol9_gRNAde,Mol9\n,Mol24\n,INFG\n",
    }
    monkeypatch.setattr(sheet, "fetch_csv", lambda sheet_id, gid, key: tabs[gid])
    with caplog.at_level("INFO"):
        assert scanner._sync_sheet() is True
    with Session(engine) as s:
        names = s.scalars(select(SheetCollection.name).order_by(SheetCollection.id)).all()
    assert names == ["Mol9_gRNAde", "metrics:Mol9_gRNAde", "metrics:", "metrics:"]
    assert "more than one data collection sheet row" not in caplog.text
