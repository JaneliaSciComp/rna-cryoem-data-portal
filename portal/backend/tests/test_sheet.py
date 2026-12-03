import pytest

from rna_portal.sheet import collections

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
