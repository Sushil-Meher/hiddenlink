from hiddenlink.data.funds import navs, parse_sheet, sector

H = (None, "Name of the Instrument", "ISIN", "Industry / Rating", "Quantity", "Market value", "% to Net Assets")


def row(name, isin, ind, pct):
    return ("C1", name, isin, ind, 1, 1, pct)


SHEET = [("Fund X",), H, ("Equity & Equity related",), ("(a) Listed / awaiting listing on Stock Exchanges",),
         row("HDFC Bank", "INE040A01034", "Banks", 0.40), ("Sub Total", 0.40), ("Arbitrage",),
         row("Reliance", "INE002A01018", "Petroleum Products", 0.02), ("Sub Total", 0.02), ("(b) Reits",),
         row("Some REIT", "INE041025011", "Realty", 0.05), ("Total", 0.47),
         ("Equity & Equity related Foreign Investments",), row("Alphabet", "US02079K3059", "Software", 0.10), ("Total", 0.10),
         ("Money Market Instruments",), row("T-bill", "IN002026Y279", "Sovereign", 0.30), ("Total", 0.30), ("GRAND TOTAL", 1)]


def test_sections_foreign_and_arbitrage():
    p = parse_sheet(SHEET)
    assert p["weights"] == {"INE040A01034": 0.40, "INE041025011": 0.05, "US02079K3059": 0.10}
    assert abs(p["arbitrage"] - 0.02) < 1e-12 and abs(p["equity"] - 0.55) < 1e-12


def test_percentages_are_scaled_and_bad_isins_skipped():
    s = [H, ("Equity & Equity related",), row("A", "INE040A01034", "Banks", 60), row("B", "INE040A01035", "Banks", 30),
         row("C", "INE002A01018", "Oil", 30), ("Total", 90)]
    assert parse_sheet(s)["weights"] == {"INE040A01034": 0.6, "INE002A01018": 0.3}


def test_over_100_percent_is_refused():
    s = [H, ("Equity & Equity related",), row("A", "INE040A01034", "Banks", 0.8), row("C", "INE002A01018", "Oil", 0.5), ("Total", 1.3)]
    try:
        parse_sheet(s)
    except ValueError as e:
        assert "1.3" in str(e)
    else:
        raise AssertionError("accepted 130%")


def test_sector_mapping():
    assert sector("Banks") == sector("Capital Markets") == "Financial Services"
    assert sector("IT - Software") == "Information Technology" and sector("Cement & Cement Products") == "Construction Materials"
    assert sector("Software", "US02079K3059") == "Foreign equity" and sector("Something new") == "Something new"


def test_nav_file(tmp_path):
    f = tmp_path / "n.txt"
    f.write_text("Scheme Code;ISIN;ISIN2;Scheme Name;Plan;Option;Net Asset Value;Date\n"
                 "1;X;-;Fund A;Direct Plan;Growth;10.5;25-Nov-2026\n2;X;-;Fund A;Regular Plan;Growth;9.5;25-Nov-2026\n"
                 "3;X;-;Fund B;Direct Plan;IDCW;5;25-Nov-2026\n4;X;-;Fund C;Direct Plan;Growth;N.A.;25-Nov-2026\n", encoding="utf-8")
    assert navs(f) == {"fund a": (10.5, "25-Nov-2026", "1")}
