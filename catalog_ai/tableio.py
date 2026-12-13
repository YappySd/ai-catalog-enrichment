"""Читання і запис Excel/CSV."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .schema import STATUS_ERROR, STATUS_PENDING, STATUS_REVIEW

_FILLS = {
    STATUS_REVIEW: PatternFill("solid", fgColor="FFF2CC"),
    STATUS_ERROR: PatternFill("solid", fgColor="F8D7DA"),
    STATUS_PENDING: PatternFill("solid", fgColor="E7E6E6"),
}
_HEADER = PatternFill("solid", fgColor="1F3B2D")


def read_table(path: str | Path, sheet: int | str = 0) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(path, sheet_name=sheet, dtype=str, keep_default_na=False)
    elif suffix in (".csv", ".txt"):
        df = None
        # Постачальники часто віддають CSV у Windows-1251 і з крапкою з комою
        for enc in ("utf-8-sig", "cp1251"):
            try:
                df = pd.read_csv(
                    path, dtype=str, keep_default_na=False, sep=None, engine="python", encoding=enc
                )
                break
            except UnicodeDecodeError:
                continue
        if df is None:
            raise ValueError(f"Не вдалося визначити кодування {path}")
    else:
        raise ValueError(f"Непідтримуваний формат: {path.suffix} (потрібен .xlsx або .csv)")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def write_table(
    df: pd.DataFrame,
    path: str | Path,
    *,
    status_column: str,
    wide_columns: list[str],
    summary: list[tuple[str, object]],
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".csv":
        df.to_csv(path, index=False, encoding="utf-8-sig")
        return path

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Товари", index=False)
        pd.DataFrame(summary, columns=["Показник", "Значення"]).to_excel(
            writer, sheet_name="Звіт", index=False
        )
        ws = writer.sheets["Товари"]
        ws.freeze_panes = "B2"
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = _HEADER
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        cols = list(df.columns)
        for idx, name in enumerate(cols, 1):
            letter = get_column_letter(idx)
            if name in wide_columns:
                width = 60
            else:
                longest = max([len(str(name))] + [len(str(v)) for v in df[name].head(200)])
                width = min(max(10, longest + 2), 40)
            ws.column_dimensions[letter].width = width
        status_idx = cols.index(status_column) + 1 if status_column in cols else None
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            if status_idx:
                fill = _FILLS.get(row[status_idx - 1].value)
                if fill:
                    for cell in row:
                        cell.fill = fill
        rep = writer.sheets["Звіт"]
        rep.column_dimensions["A"].width = 34
        rep.column_dimensions["B"].width = 28
        for cell in rep[1]:
            cell.font = Font(bold=True)
    return path
