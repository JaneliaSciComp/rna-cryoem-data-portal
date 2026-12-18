import pytest

from rna_portal.sheet import collections, pipeline, timeline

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


def test_pipeline_lists_the_names_each_stage_counts():
    seen = {"Prepped?": "Yes", "Scientist": "Nick"}
    rows = [
        ("", {"RNA Sample": "Mol110"}),  # no Prepped?
        ("", {"RNA Sample": "Mol8", "Prepped?": "failed", "Scientist": "Nick"}),  # stops at prep
        ("", {"RNA Sample": "Mol51", "Prepped?": "Failed"}),
        ("", {"RNA Sample": "Mol51", "Prepped?": "yes"}),  # a second prep: any Yes wins
        ("", {"RNA Sample": "Mol96", "Prepped?": "Yes", "Microscope": "Krios4"}),  # no Scientist
        ("", {"RNA Sample": "Myc", **seen, "Structure?": "No"}),
        ("", {"RNA Sample": "myc ", "Construct": "DII", **seen, "Structure?": "No"}),  # same RNA
        ("", {"RNA Sample": "Bcl1, Bcl2", **seen}),  # a pooled row: each RNA counts
        ("", {"RNA Sample": "INFG", **seen, "Structure?": "No"}),
        ("INFG", {"RNA Sample": "INFG", **seen, "Structure?": "yes"}),  # any Yes wins
        ("", {"RNA Sample": "Mol29", **seen, "Structure?": "No"}),
        ("", {"RNA Sample": "Mol29", **seen}),  # then any blank
        ("", {"RNA Sample": "Mol30", **seen, "Structure?": "No"}),
        ("", {"RNA Sample": "Mol30", "Prepped?": "Yes"}),  # not collected: its blank doesn't count
        ("Ba23_precat, Ba23_postcat", {"RNA Sample": "Ba23", **seen, "Structure?": "Yes"}),
        ("", {"RNA Sample": "TaitRNP", **seen, "Structure?": "Yes"}),  # a structure with no name yet
        ("", {"Index": "7"}),
    ]
    assert pipeline(rows) == {
        "unique_rna": ["Ba23", "Bcl1", "Bcl2", "INFG", "Mol110", "Mol29", "Mol30", "Mol51", "Mol8", "Mol96", "Myc", "TaitRNP"],
        "prepped": ["Ba23", "Bcl1", "Bcl2", "INFG", "Mol29", "Mol30", "Mol51", "Mol96", "Myc", "TaitRNP"],
        "failed_prep": ["Mol8"],
        "not_prepped": ["Mol110"],
        "collected": ["Ba23", "Bcl1", "Bcl2", "INFG", "Mol29", "Mol30", "Myc", "TaitRNP"],
        "not_collected": ["Mol51", "Mol96"],
        "more_states": ["Ba23_postcat"],
        "processing": ["Bcl1", "Bcl2", "Mol29"],
        "no_go": ["Mol30", "Myc"],
        "structure": ["Ba23_postcat", "Ba23_precat", "INFG", "TaitRNP"],
    }
    assert not any(pipeline([]).values())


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
