import pytest
from hiddenlink.docs.extract import revenue
from hiddenlink.docs.reader import Document, Page
from hiddenlink.docs.rows import currency_rows, interest_rows, split_row


@pytest.mark.parametrize("line,want", [
    ("USD* 6,847 (6,847) 4,978", ("USD*", ["6,847", "(6,847)", "4,978"])),
    ("Non-current borrowings - - - 4,000.47", ("Non-current borrowings", ["-", "-", "-", "4,000.47"])),
    ("The Group borrowed 500 million from three banks in 2024 to fund growth", None), ("Particulars", None), ("", None)])
def test_split_row(line, want):
    assert split_row(line) == want


def doc(*texts):
    return Document("X", "0", tuple(Page(i, t, t) for i, t in enumerate(texts, 1)))


CUR = "Foreign currency risk. Sensitivity analysis. Foreign currency risk.\n"


def test_currency_rows_prefer_later_consolidated_page():
    d = doc(CUR + "USD 4,773.65 238.68\nEURO 3,160.74 158.04", "nothing here", CUR + "USD 1,557.03 77.85\nEURO 1,249.93 62.50")
    assert {(r.factor, r.amount, r.page) for r in currency_rows(d)} == {("usd", 1557.03, 3), ("eur", 1249.93, 3)}


def test_prior_year_value_is_never_taken():
    d = doc(CUR + "GBP - - 44.24 2.21")
    assert currency_rows(d) == []
    i = doc("Interest rate risk. Interest rate risk on floating rate debt.\nNon-current borrowings - - 4,000.47\nCurrent borrowings 4,611.69 (46.12)")
    assert [(r.amount, r.page) for r in interest_rows(i)] == [(4611.69, 1)]


def test_fixed_rate_and_other_sections_are_ignored():
    base = "Interest rate risk. Interest rate risk on floating rate debt.\n"
    assert interest_rows(doc(base + "Fixed rate borrowings 900 800")) == []
    assert interest_rows(doc(base + "Liquidity risk\nBorrowings 900 800")) == []
    assert interest_rows(doc(base + "Variable rate borrowings 700 800"))[0].amount == 700


def test_ambiguous_currency_row_is_ignored():
    assert currency_rows(doc(CUR + "USD and EURO 900 800")) == []


@pytest.mark.parametrize("line", ["Revenue from operations 22 33,905.62 35,494.73", "REVENUE FROM OPERATIONS 22 33,905.62 35,494.73"])
def test_revenue_in_any_case(line):
    pl = "\n".join(["(₹ in Crores)", line, "Total expenses 27,899.41", "Profit before tax 5,000.00"])
    assert revenue(Document("X", "0", (Page(1, pl, pl),))) == (33905.62, "crore", 1)


def test_revenue_heading_without_numbers_is_skipped():
    pl = "\n".join(["(₹ in Crores)", "REVENUE FROM OPERATIONS", "Total expenses 1", "Profit before tax 2"])
    assert revenue(Document("X", "0", (Page(1, pl, pl),))) is None



def test_foreign_unit_block_is_skipped_and_side_by_side_takes_rupees():
    page = CUR + "(in Millions FC)\nEUR 13.79 19.81 1.27 10.15\n(₹ in Crores)\nEUR 127.70 178.25 11.78 91.36"
    assert [(r.factor, r.amount) for r in currency_rows(doc(page))] == [("eur", 127.7)]
    pid = CUR + "(₹ in crores)\nUSD (2,76,36,764.97) (94,17,142.53) (236.18) (78.54)"
    assert [(r.factor, r.amount) for r in currency_rows(doc(pid))] == [("usd", -236.18)]


def test_consolidated_page_beats_a_later_standalone_page():
    d = doc("Consolidated Financial Statements\n" + CUR + "USD 2,572 1,200", "x", "Standalone Financial Statements\n" + CUR + "USD 7,508 1,000")
    assert [(r.amount, r.page) for r in currency_rows(d)] == [(2572, 1)]
