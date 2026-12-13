"""Обкладинка проєкту (docs/cover.png, 1600×1000).

    python tools/render_cover.py --fonts /шлях/до/шрифтів

Шрифти (Google Fonts, OFL): Unbounded, Golos Text, IBM Plex Mono.
Текст картки товару береться з examples/products_enriched.xlsx (результат демо-прогону).
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]

BLUE = (35, 58, 196)
BLUE_DK = (24, 40, 150)
CREAM = (246, 239, 222)
CREAM_DK = (231, 221, 196)
TOMATO = (255, 92, 60)
INK = (22, 24, 34)
MUTED = (110, 104, 92)
GREEN = (36, 140, 84)
W, H = 1600, 1000


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", required=True, type=Path)
    ap.add_argument("-o", "--output", type=Path, default=ROOT / "docs" / "cover.png")
    args = ap.parse_args()

    def F(name: str, size: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(str(args.fonts / f"{name}.ttf"), size)

    df = pd.read_excel(ROOT / "examples" / "products_enriched.xlsx", dtype=str).fillna("")
    row = df[df["Артикул"] == "NH-503"].iloc[0]
    total = len(df)
    done = int((df["Статус"] == "готово").sum())

    img = Image.new("RGB", (W, H), BLUE)
    d = ImageDraw.Draw(img)

    # растр точками, як у різографії
    for y in range(0, H, 22):
        for x in range(0 if y % 44 else 11, W, 22):
            d.ellipse([x, y, x + 3, y + 3], fill=(44, 68, 206))

    def text_w(t, f):
        return d.textlength(t, font=f)

    def wrap(t, f, width):
        lines, line = [], ""
        for word in t.split():
            trial = f"{line} {word}".strip()
            if text_w(trial, f) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        return lines

    def chip(x, y, t, f, bg, fg, padx=14, h=36, r=18):
        w = text_w(t, f) + 2 * padx
        d.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=bg)
        bb = f.getbbox(t)
        d.text((x + padx, y + (h - (bb[3] + bb[1])) / 2), t, font=f, fill=fg)
        return x + w

    # ---------- ліва колонка ----------
    lx = 80
    chip(lx, 74, "ИИ ДЛЯ КАТАЛОГА ТОВАРОВ", F("Golos-Bold", 19), TOMATO, CREAM, h=38)
    title_f = F("Unbounded-ExtraBold", 58)
    y = 142
    for line in ["Категории,", "описания и теги", "для тысяч", "товаров из Excel"]:
        assert text_w(line, title_f) < 700, line
        d.text((lx, y), line, font=title_f, fill=CREAM)
        y += 74
    body_f = F("Golos-Regular", 24)
    para = (
        "Прайс поставщика на входе — тот же файл на выходе: категория из дерева "
        "магазина с её ID, SEO-описание, характеристики, теги, title и meta. "
        "Сомнительные товары помечаются для ручной проверки."
    )
    y += 22
    for line in wrap(para, body_f, 660):
        d.text((lx, y), line, font=body_f, fill=(214, 220, 250))
        y += 36

    # команда запуску
    y += 34
    cmd_f = F("PlexMono-Medium", 21)
    lines_cmd = [
        ("$ python -m catalog_ai run прайс.xlsx -o итог.xlsx", CREAM),
        ("→ +9 колонок, лист «Отчёт», кэш в SQLite", (150, 230, 170)),
    ]
    d.rounded_rectangle([lx, y, lx + 700, y + 100], radius=12, fill=BLUE_DK)
    for t, _ in lines_cmd:
        assert text_w(t, cmd_f) <= 700 - 48, t
    for i, (t, c) in enumerate(lines_cmd):
        d.text((lx + 24, y + 20 + i * 34), t, font=cmd_f, fill=c)

    # ---------- права частина: було → стало ----------
    rx, rw = 830, 690
    mono = F("PlexMono-Regular", 19)
    mono_b = F("PlexMono-SemiBold", 19)
    small = F("Golos-SemiBold", 16)

    # картка «було» — трохи повернута, як папірець
    raw = Image.new("RGBA", (rw - 40, 190), (0, 0, 0, 0))
    rd = ImageDraw.Draw(raw)
    rd.rounded_rectangle([0, 0, rw - 41, 189], radius=12, fill=CREAM_DK)
    rd.text((22, 16), "ПРАЙС ПОСТАВЩИКА · строка 14", font=small, fill=MUTED)
    rd.text((22, 50), "Кавоварка ріжкова NordHome Espresso 15 бар", font=mono_b, fill=INK)
    rd.text((22, 84), "Ріжкова кавоварка з капучинатором для", font=mono, fill=INK)
    t1 = "еспресо і капучино вдома. "
    rd.text((22, 112), t1, font=mono, fill=INK)
    sx = 22 + rd.textlength(t1, font=mono)
    promo = "Акція -10%!!!"
    rd.text((sx, 112), promo, font=mono, fill=TOMATO)
    pw = rd.textlength(promo, font=mono)
    rd.line([sx - 2, 124, sx + pw + 2, 124], fill=TOMATO, width=3)
    rd.text((22, 146), "Тиск: 15 бар; Резервуар: 1.2 л", font=mono, fill=MUTED)
    shadow = Image.new("RGBA", raw.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [0, 0, rw - 41, 189], radius=12, fill=(10, 18, 80, 110)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    raw_rot = raw.rotate(-2.2, resample=Image.BICUBIC, expand=True)
    sh_rot = shadow.rotate(-2.2, resample=Image.BICUBIC, expand=True)
    img.paste(sh_rot, (rx + 30, 82), sh_rot)
    img.paste(raw_rot, (rx + 20, 70), raw_rot)

    # стрілка з підписом
    ay = 290
    d.line([rx + 120, ay, rx + 120, ay + 62], fill=CREAM, width=5)
    d.polygon([(rx + 106, ay + 56), (rx + 134, ay + 56), (rx + 120, ay + 76)], fill=CREAM)
    chip(rx + 156, ay + 14, "пачками · проверка · кэш", F("Golos-SemiBold", 19), BLUE_DK, CREAM)

    # картка «стало»
    cy0, cy1 = 382, 772
    d.rounded_rectangle([rx + 8, cy0 + 10, rx + rw + 8, cy1 + 10], radius=16, fill=BLUE_DK)
    d.rounded_rectangle([rx, cy0, rx + rw, cy1], radius=16, fill=(255, 255, 255))
    pad = 28
    x = rx + pad
    y = cy0 + 24
    crumb_f = F("Golos-Medium", 18)
    crumb = row["Категорія"].replace(" > ", "  ›  ")
    d.text((x, y), crumb, font=crumb_f, fill=MUTED)
    chip(
        rx + rw - pad - 92,
        y - 6,
        f"ID {row['ID категорії']}",
        F("PlexMono-SemiBold", 17),
        (232, 236, 255),
        BLUE,
        padx=12,
        h=32,
        r=8,
    )
    y += 42
    name_size = 23
    while text_w(row["Назва"], F("Unbounded-Bold", name_size)) > rw - 2 * pad:
        name_size -= 1
    d.text((x, y), row["Назва"], font=F("Unbounded-Bold", name_size), fill=INK)
    y += 46
    desc_f = F("Golos-Regular", 20)
    desc = row["Опис"].split("\n\n")[1] if "\n\n" in row["Опис"] else row["Опис"]
    lines = wrap(desc, desc_f, rw - 2 * pad)
    for line in lines[:3]:
        d.text((x, y), line, font=desc_f, fill=(55, 58, 70))
        y += 30
    y += 14
    attr_f = F("Golos-Medium", 18)
    cx = x
    for a in row["Характеристики"].split("\n")[:3]:
        k, v = a.split(": ", 1)
        cx = chip(cx, y, f"{k}: {v}", attr_f, (240, 236, 226), INK, h=34, r=8) + 10
    y += 50
    tag_f = F("Golos-Medium", 18)
    cx = x
    for t in row["Теги"].split(", ")[:4]:
        w = text_w(f"#{t}", tag_f) + 28
        if cx + w > rx + rw - pad:
            break
        cx = chip(cx, y, f"#{t}", tag_f, (255, 236, 230), (190, 60, 35), h=34, r=17) + 10
    y += 56
    d.line([x, y, rx + rw - pad, y], fill=(232, 228, 218), width=2)
    y += 18
    meta_f = F("PlexMono-Regular", 17)
    seo = f"title {len(row['SEO title'])}/70 · meta {len(row['Meta description'])}/160"
    d.text((x, y + 6), seo, font=meta_f, fill=MUTED)
    chip(rx + rw - pad - 118, y, "готово", F("Golos-Bold", 19), (222, 245, 230), GREEN, h=36)

    # ---------- нижня смуга ----------
    by = 826
    d.line([80, by - 22, W - 80, by - 22], fill=(80, 104, 220), width=2)
    feats = [
        ("Кэш и продолжение", "сбой или Ctrl+C — продолжит с места остановки"),
        ("Лимит в $", "считает токены и стоп по бюджету"),
        ("Проверка ответа", "категория, длина, цены, стоп-слова"),
        ("Любой ИИ", "OpenAI, Gemini, OpenRouter, Ollama"),
    ]
    cell = (W - 160) / len(feats)
    hf = F("Unbounded-Bold", 22)
    cf = F("Golos-Regular", 19)
    for i, (head, cap) in enumerate(feats):
        fx = 80 + i * cell
        d.text((fx, by), head, font=hf, fill=CREAM)
        for j, line in enumerate(wrap(cap, cf, cell - 30)):
            d.text((fx, by + 38 + j * 26), line, font=cf, fill=(196, 206, 246))
        assert text_w(head, hf) < cell - 20, head
        if i:
            d.line([fx - 18, by, fx - 18, by + 80], fill=(80, 104, 220), width=2)

    stack_f = F("PlexMono-Medium", 19)
    d.text(
        (80, 950), "Python · asyncio · httpx · pandas · pydantic · pytest", font=stack_f, fill=CREAM
    )
    demo = f"демо: {total} товаров · {done} готово · {total - done} на проверку"
    d.text((W - 80 - text_w(demo, stack_f), 950), demo, font=stack_f, fill=(196, 206, 246))

    # легке зерно
    rnd = random.Random(3)
    px = img.load()
    for _ in range(60000):
        xx, yy = rnd.randrange(W), rnd.randrange(H)
        r, g, b = px[xx, yy]
        k = rnd.choice((-10, 10))
        px[xx, yy] = (max(0, min(255, r + k)), max(0, min(255, g + k)), max(0, min(255, b + k)))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    img.save(args.output, optimize=True)
    print(args.output)


if __name__ == "__main__":
    main()
