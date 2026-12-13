"""Знімки для README зі справжнього демо-прогону.

Скрипт сам запускає CLI на examples/products.xlsx (з окремим тимчасовим кешем),
перехоплює вивід і малює його, а таблицю бере з файлу, який записав прогін.

    python tools/render_screenshots.py --fonts /шлях/до/шрифтів

Потрібні шрифти (Google Fonts, OFL): IBM Plex Mono, Golos Text, Unbounded.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"

INK = (24, 28, 38)
PAPER = (250, 247, 240)
TERM_BG = (22, 26, 34)
TERM_FG = (214, 220, 228)
DIM = (120, 132, 148)
BLUE = (110, 160, 255)
GREEN = (120, 206, 140)
AMBER = (240, 190, 90)
RED = (240, 110, 100)


class Fonts:
    def __init__(self, folder: Path):
        self.folder = folder

    def __call__(self, name: str, size: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(str(self.folder / f"{name}.ttf"), size)


def run_cli(args: list[str], workdir: Path) -> str:
    cmd = [sys.executable, "-m", "catalog_ai", *args, "-c", str(workdir / "config.toml")]
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    return res.stdout.rstrip()


def capture(workdir: Path) -> tuple[str, str, Path]:
    cfg = (
        (ROOT / "config.toml")
        .read_text(encoding="utf-8")
        .replace(
            'file = "data/categories.txt"', f'file = "{(ROOT / "data/categories.txt").as_posix()}"'
        )
    )
    (workdir / "config.toml").write_text(cfg, encoding="utf-8")
    out = workdir / "products_enriched.xlsx"
    src = "examples/products.xlsx"

    first = [
        "$ python -m catalog_ai estimate examples/products.xlsx",
        run_cli(["estimate", src], workdir),
        "",
        "$ python -m catalog_ai run examples/products.xlsx -o out/products_enriched.xlsx",
        run_cli(["run", src, "-o", str(out)], workdir),
        "",
        "$ python -m catalog_ai run examples/products.xlsx -o out/products_enriched.xlsx",
        "# другий запуск: усе з кешу, нічого не платимо",
        run_cli(["run", src, "-o", str(out)], workdir),
    ]

    shutil.rmtree(workdir / ".cache", ignore_errors=True)
    part = workdir / "partial.xlsx"
    second = [
        "$ python -m catalog_ai run examples/products.xlsx --budget 0.005 --concurrency 1",
        run_cli(["run", src, "--budget", "0.005", "--concurrency", "1", "-o", str(part)], workdir),
        "",
        "$ python -m catalog_ai run examples/products.xlsx --concurrency 1",
        "# продовжуємо з місця зупинки",
        run_cli(["run", src, "--concurrency", "1", "-o", str(part)], workdir),
    ]
    clean = [line.replace(str(workdir) + "/", "out/") for line in "\n".join(first).splitlines()]
    clean2 = [line.replace(str(workdir) + "/", "out/") for line in "\n".join(second).splitlines()]
    return "\n".join(clean), "\n".join(clean2), out


def line_color(line: str):
    s = line.strip()
    if s.startswith("$"):
        return BLUE
    if s.startswith("#"):
        return DIM
    if s.startswith("готово"):
        return GREEN
    if s.startswith("перевірити"):
        return AMBER
    if s.startswith(("Зупинено", "не оброблено", "помилка")):
        return RED
    if s.startswith("["):
        return TERM_FG
    return TERM_FG


def terminal(text: str, title: str, path: Path, font: Fonts, width: int = 1500) -> None:
    mono = font("PlexMono-Regular", 21)
    bold = font("PlexMono-SemiBold", 21)
    ui = font("Golos-Medium", 18)
    lines = text.splitlines()
    lh = 33
    pad = 40
    h = 64 + pad + lh * len(lines) + pad
    img = Image.new("RGB", (width, h), TERM_BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 52], fill=(34, 39, 50))
    for i, c in enumerate([(240, 96, 88), (246, 190, 79), (96, 200, 110)]):
        d.ellipse([22 + i * 28, 18, 38 + i * 28, 34], fill=c)
    tw = d.textlength(title, font=ui)
    d.text(((width - tw) / 2, 15), title, font=ui, fill=DIM)
    y = 52 + pad
    for line in lines:
        color = line_color(line)
        f = bold if line.startswith("$") else mono
        if line.startswith("[") and "·" in line:
            head, rest = line.split(" ", 1)
            d.text((pad, y), head, font=bold, fill=BLUE)
            d.text((pad + d.textlength(head + " ", font=mono), y), rest, font=mono, fill=color)
            if "виправлено" in rest or "перевірити" in rest:
                tail = rest[rest.rfind("$") :]
                tail = tail[tail.find("·") :] if "·" in tail else ""
                if tail:
                    x = pad + d.textlength(head + " " + rest[: len(rest) - len(tail)], font=mono)
                    d.text((x, y), tail, font=mono, fill=AMBER)
        else:
            d.text((pad, y), line, font=f, fill=color)
        y += lh
    img.save(path, optimize=True)


def table(df: pd.DataFrame, path: Path, font: Fonts) -> None:
    cols = [("Артикул", 120), ("Назва", 400), ("Категорія", 470), ("Теги", 420), ("Статус", 140)]
    # Зріз з різних розділів каталогу, включно з рядком «перевірити»
    picks = [
        "SN-101",
        "VL-302",
        "PL-401",
        "NH-501",
        "NH-503",
        "KL-603",
        "LM-702",
        "PS-802",
        "HT-901",
        "LD-1002",
        "ZR-1101",
        "PK-1201",
        "AV-1401",
        "NB-1502",
    ]
    rows = df[df["Артикул"].isin(picks)]
    head_f = font("Golos-SemiBold", 18)
    cell_f = font("Golos-Regular", 18)
    small = font("Golos-Medium", 15)
    pad = 12
    width = sum(w for _, w in cols) + 2 * 30 + 56
    row_h = 44
    top = 112
    h = top + row_h * (len(rows) + 1) + 70
    img = Image.new("RGB", (width, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 56], fill=(33, 115, 70))
    d.text((30, 15), "products_enriched.xlsx", font=font("Golos-SemiBold", 20), fill="white")
    d.text((width - 260, 18), "аркуші: Товари · Звіт", font=small, fill=(220, 240, 228))
    x0 = 30 + 56
    # рядок з літерами колонок
    d.rectangle([30, 68, width - 30, 100], fill=(240, 240, 240))
    x = x0
    for i, (_, w) in enumerate(cols):
        letter = "ABCDEF"[i]
        d.text((x + w / 2 - 6, 74), letter, font=small, fill=(110, 110, 110))
        d.line([x, 68, x, top - 12 + (len(rows) + 1) * row_h], fill=(220, 220, 220))
        x += w
    bottom = top - 12 + (len(rows) + 1) * row_h
    d.line([x, 68, x, bottom], fill=(220, 220, 220))
    for r in range(len(rows) + 2):
        y = top - 12 + r * row_h
        d.line([30, y, width - 30, y], fill=(220, 220, 220))
    for r, row_no in enumerate([1, *[i + 2 for i in rows.index]]):
        y = top - 12 + r * row_h
        d.rectangle([30, y + 1, x0 - 1, y + row_h - 1], fill=(240, 240, 240))
        d.text((38, y + 12), str(row_no), font=small, fill=(110, 110, 110))
    y = top - 12
    x = x0
    for name, w in cols:
        d.rectangle([x + 1, y + 1, x + w - 1, y + row_h - 1], fill=(31, 59, 45))
        d.text((x + pad, y + 11), name, font=head_f, fill="white")
        x += w
    fills = {"перевірити": (255, 242, 204), "помилка": (248, 215, 218)}
    for i, rec in enumerate(rows.to_dict("records"), 1):
        y = top - 12 + i * row_h
        fill = fills.get(rec["Статус"])
        if fill:
            d.rectangle([x0 + 1, y + 1, x - 1, y + row_h - 1], fill=fill)
        cx = x0
        for name, w in cols:
            val = str(rec[name])
            if name == "Категорія":
                val = val.split(" > ", 1)[-1]
            while d.textlength(val, font=cell_f) > w - 2 * pad and len(val) > 3:
                val = val[:-2].rstrip() + "…" if not val.endswith("…") else val[:-2] + "…"
            d.text((cx + pad, y + 11), val, font=cell_f, fill=INK)
            cx += w
    note = (
        f"Показано {len(rows)} з {len(df)} рядків · жовтим — «перевірити»: "
        "товар не підходить під жодну категорію"
    )
    d.text((30, h - 48), note, font=small, fill=(110, 110, 110))
    img.save(path, optimize=True)


def product_card(src: pd.Series, res: pd.Series, path: Path, font: Fonts) -> None:
    width, pad = 1500, 48
    h1 = font("Unbounded-Bold", 26)
    lab = font("Golos-SemiBold", 16)
    body = font("Golos-Regular", 20)
    mono = font("PlexMono-Regular", 18)
    col_w = (width - 3 * pad) // 2

    def wrap(text: str, f, w: int) -> list[str]:
        out = []
        for para in str(text).split("\n"):
            if not para.strip():
                out.append("")
                continue
            line = ""
            for word in para.split():
                trial = f"{line} {word}".strip()
                if ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(trial, font=f) > w:
                    out.append(line)
                    line = word
                else:
                    line = trial
            out.append(line)
        return out

    left = [
        ("Назва", src["Назва"]),
        ("Бренд", src["Бренд"]),
        ("Опис постачальника", src["Опис постачальника"]),
        ("Характеристики постачальника", src["Характеристики постачальника"]),
    ]
    right = [
        ("Категорія", f"{res['Категорія']}  ·  ID {res['ID категорії']}"),
        ("Опис", res["Опис"]),
        ("Характеристики", res["Характеристики"]),
        ("Теги", res["Теги"]),
        ("SEO title", res["SEO title"]),
        ("Meta description", res["Meta description"]),
    ]

    def block_h(items, w):
        return sum(30 + 28 * len(wrap(v, body, w)) + 18 for _, v in items)

    checks = [
        "категорія є в дереві магазину і вона кінцева",
        "опис 350–1500 символів, без цін і стоп-слів",
        "3–10 тегів, SEO title до 70, meta до 160 символів",
        "низька впевненість моделі — у «перевірити»",
    ]
    left_h = block_h(left, col_w - 40) + 60 + 34 * len(checks)
    h = 150 + max(left_h, block_h(right, col_w - 40)) + 60
    img = Image.new("RGB", (width, h), PAPER)
    d = ImageDraw.Draw(img)
    d.text((pad, 40), "Було", font=h1, fill=INK)
    d.text((pad * 2 + col_w, 40), "Стало", font=h1, fill=INK)
    d.text((pad + 110, 50), "рядок прайсу постачальника", font=lab, fill=DIM)
    d.text((pad * 2 + col_w + 140, 50), "що записано у вихідний файл", font=lab, fill=DIM)
    boxes = (
        (left, pad, (238, 233, 222), 100 + left_h + 30),
        (right, pad * 2 + col_w, (255, 255, 255), h - 40),
    )
    for items, x, bg, box_bottom in boxes:
        d.rounded_rectangle(
            [x, 100, x + col_w, box_bottom], radius=14, fill=bg, outline=(214, 206, 190)
        )
        y = 122
        for label, value in items:
            d.text((x + 20, y), label.upper(), font=lab, fill=(150, 70, 50))
            y += 30
            f = mono if label in ("Характеристики постачальника",) else body
            for ln in wrap(value, f, col_w - 40):
                d.text((x + 20, y), ln, font=f, fill=INK)
                y += 28
            y += 18
        if items is left:
            y += 10
            d.line([x + 20, y, x + col_w - 20, y], fill=(214, 206, 190))
            y += 22
            d.text((x + 20, y), "ЩО ПЕРЕВІРЯЄТЬСЯ ПЕРЕД ЗАПИСОМ", font=lab, fill=(150, 70, 50))
            y += 34
            for c in checks:
                d.line(
                    [(x + 22, y + 14), (x + 28, y + 21), (x + 38, y + 6)],
                    fill=(60, 140, 90),
                    width=3,
                )
                d.text((x + 48, y), c, font=body, fill=INK)
                y += 34
    img.save(path, optimize=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", required=True, type=Path)
    args = ap.parse_args()
    font = Fonts(args.fonts)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        run_text, resume_text, xlsx = capture(Path(tmp))
        terminal(run_text, "прогноз, обробка і повторний запуск", OUT / "01-run.png", font)
        terminal(
            resume_text, "ліміт бюджету і продовження після зупинки", OUT / "02-resume.png", font
        )
        df = pd.read_excel(xlsx, sheet_name="Товари", dtype=str).fillna("")
        table(df, OUT / "03-table.png", font)
        src = pd.read_excel(ROOT / "examples" / "products.xlsx", dtype=str).fillna("")
        idx = int(df.index[df["Артикул"] == "NH-503"][0])
        product_card(src.iloc[idx], df.iloc[idx], OUT / "04-product.png", font)
    print("\n".join(textwrap.indent(p.name, "  ") for p in sorted(OUT.glob("*.png"))))


if __name__ == "__main__":
    main()
