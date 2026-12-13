from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from catalog_ai.__main__ import main
from catalog_ai.tableio import read_table

ROOT = Path(__file__).resolve().parents[1]


def test_csv_cp1251_semicolon(tmp_path):
    path = tmp_path / "price.csv"
    path.write_bytes("Артикул;Назва\nA1;Чайник електричний\n".encode("cp1251"))
    df = read_table(path)
    assert list(df.columns) == ["Артикул", "Назва"]
    assert df.loc[0, "Назва"] == "Чайник електричний"


def _config(tmp_path) -> Path:
    text = (ROOT / "config.toml").read_text(encoding="utf-8")
    text = text.replace(
        'file = "data/categories.txt"', f'file = "{(ROOT / "data" / "categories.txt").as_posix()}"'
    )
    cfg = tmp_path / "config.toml"
    cfg.write_text(text, encoding="utf-8")
    return cfg


def test_cli_run_writes_formatted_excel(tmp_path, capsys):
    out = tmp_path / "out.xlsx"
    code = main(
        [
            "run",
            str(ROOT / "examples" / "products.xlsx"),
            "-c",
            str(_config(tmp_path)),
            "-o",
            str(out),
            "--limit",
            "12",
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    assert "Готово" in printed and "Витрачено" in printed

    df = pd.read_excel(out, sheet_name="Товари", dtype=str)
    assert len(df) == 12 and "Опис" in df.columns
    wb = load_workbook(out)
    assert wb.sheetnames == ["Товари", "Звіт"]
    report = {r[0]: r[1] for r in wb["Звіт"].iter_rows(min_row=2, values_only=True)}
    assert report["Товарів"] == 12

    # Повторний запуск усе бере з кешу
    main(
        [
            "run",
            str(ROOT / "examples" / "products.xlsx"),
            "-c",
            str(_config(tmp_path)),
            "-o",
            str(out),
            "--limit",
            "12",
        ]
    )
    assert "З кешу: 12" in capsys.readouterr().out


def test_cli_estimate(tmp_path, capsys):
    code = main(
        ["estimate", str(ROOT / "examples" / "products.xlsx"), "-c", str(_config(tmp_path))]
    )
    assert code == 0
    assert "Прогноз" in capsys.readouterr().out
