import pytest

from rna_portal.sheet import collections, metrics, timeline

# The sheet tab's shape: a title, a blank row, then the header.
CSV = """\
DATA COLLECTION PARAMETERS FOR THE RNA PORTAL,,,,
,,,,
Index,Date,RNA Portal Name,Pixel Size (Å),Movies
1,2025/01/01,Grid1 b1g1,0.7252,
2,2025/01/02,Mol9_gRNAde,0.7336,12345
3,2025/01/03,Mol9_gRNAde,0.7252,12000
4,,,,
5,2025/01/04,,0.7252,
,,,,
"""


def test_collections_groups_rows_by_grid_name():
    assert collections(CSV) == {
        "Grid1 b1g1": [{"Index": "1", "Date": "2025/01/01", "Pixel Size (Å)": "0.7252"}],
        "Mol9_gRNAde": [
            {"Index": "2", "Date": "2025/01/02", "Pixel Size (Å)": "0.7336", "Movies": "12345"},
            {"Index": "3", "Date": "2025/01/03", "Pixel Size (Å)": "0.7252", "Movies": "12000"},
        ],
        # Rows with no portal name are kept under "": the metrics count them.
        "": [{"Index": "4"}, {"Index": "5", "Date": "2025/01/04", "Pixel Size (Å)": "0.7252"}],
    }


@pytest.mark.parametrize("text", [
    "", "Index,Date,Name\n1,2025/01/01,Mol9_gRNAde\n",
    "RNA Portal Name,Movies,Movies\nMol9_gRNAde,1,2\n",  # a duplicate column would silently win
])
def test_collections_without_a_usable_header_row_is_an_error(text):
    with pytest.raises(ValueError):
        collections(text)


def test_metrics_counts_samples_and_sample_construct_pairs():
    rows = [
        {"RNA Sample": "Mol24", "Grid Label": "b1g1"},
        {"RNA Sample": "Mol24", "Construct": "200 mM Mg", "Grid Label": "b1g1"},
        {"RNA Sample": "mol24 ", "Construct": "200 mM Mg", "Grid Label": "b1g2"},  # same pair, new grid
        {"RNA Sample": "INFG", "Construct": "cp-oi"},
        {"Index": "116"},  # an index-only row counts nowhere
    ]
    assert metrics(rows) == {"unique_rna": 2, "total_rna": 3}


def test_metrics_are_unknown_without_the_sample_column():
    assert metrics([{"Grid Label": "b1g1"}, {"Index": "2"}]) == {"unique_rna": None, "total_rna": None}
    assert metrics([]) == {"unique_rna": None, "total_rna": None}


def test_metrics_counts_each_rna_of_a_pooled_row():
    # One collection of several RNAs lists them in the cell, comma-separated.
    rows = [{"RNA Sample": "Mol127, Mol128,Mol129", "Construct": "Apo"}, {"RNA Sample": "mol128"}]
    assert metrics(rows) == {"unique_rna": 3, "total_rna": 4}


def test_timeline_has_one_entry_per_unique_rna():
    rows = [
        ("", {"RNA Sample": "Mol16", "Construct": "Oi", "Date": "2025/09/04"}),
        ("", {"RNA Sample": "mol16", "Date": "2025/09/03"}),  # same RNA, earlier, another construct
        ("", {"RNA Sample": "BISPR", "Date": "2025/09/01"}),  # solved below: dated by the named row
        ("BISPR", {"RNA Sample": "BISPR", "Data Collection Date": "2025/09/05"}),
        ("Ba23_precat", {"RNA Sample": "Ba23", "Date": "2025/12/03"}),
        ("Ba23_postcat", {"RNA Sample": "Ba23", "Date": "2025/12/01"}),  # one RNA, two portal names
        ("", {"RNA Sample": "Bcl1, Bcl2", "Date": "2026/10/22"}),  # a pooled row: each RNA counts
        ("", {"RNA Sample": "Mol99", "Date": "sometime"}),  # no readable date
        ("Pli", {"RNA Sample": "Pli"}),  # solved, but its only dated row is unnamed
        ("", {"RNA Sample": "Pli", "Date": "2025/11/06"}),
        ("", {"Index": "7"}),
    ]
    assert timeline(rows) == [
        {"label": "mol16", "date": "2025-09-03", "solved": False},  # as its first row spells it
        {"label": "BISPR", "date": "2025-09-05", "solved": True},
        {"label": "Pli", "date": "2025-11-06", "solved": True},
        {"label": "Ba23", "date": "2025-12-01", "solved": True},
        {"label": "Bcl1", "date": "2026-10-22", "solved": False},
        {"label": "Bcl2", "date": "2026-10-22", "solved": False},
    ]
