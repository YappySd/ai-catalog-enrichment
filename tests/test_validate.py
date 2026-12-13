from catalog_ai.schema import STATUS_OK, STATUS_REVIEW, AIItem
from catalog_ai.validate import check_item, clean_tags

GOOD_DESC = (
    "Електрочайник зі скляною колбою і підсвіткою. Вимикається сам, коли вода закипіла, "
    "і не вмикається без води. " * 4
)


def item(**kw):
    base = dict(
        id="A1",
        category_id="211",
        category_name="Електрочайники",
        description=GOOD_DESC,
        attributes={"Об'єм": "1.7 л"},
        tags=["чайник", "електрочайник", "чайник скляний"],
        seo_title="Електрочайник скляний 1.7 л",
        meta_description="Чайник 1.7 л",
        confidence=0.9,
    )
    base.update(kw)
    return AIItem(**base)


def test_good_item_passes(tree, cfg):
    res, errors = check_item(item(), tree, cfg.rules)
    assert errors == []
    assert res.status == STATUS_OK
    assert res.category_path.endswith("Електрочайники")


def test_errors_are_reported(tree, cfg):
    bad = item(
        category_id="200",
        category_name="",
        description="Коротко. Ціна 499 грн.",
        tags=["x"],
        seo_title="Т" * 90,
    )
    _, errors = check_item(bad, tree, cfg.rules)
    text = " | ".join(errors)
    assert "не кінцева" in text
    assert "закороткий" in text
    assert "ціна" in text
    assert "тегів 1" in text
    assert "seo_title" in text


def test_stop_words(tree, cfg):
    _, errors = check_item(item(description=GOOD_DESC + " 100% гарантія."), tree, cfg.rules)
    assert any("заборонені слова" in e for e in errors)


def test_low_confidence_goes_to_review(tree, cfg):
    res, errors = check_item(item(confidence=0.3), tree, cfg.rules)
    assert errors == []
    assert res.status == STATUS_REVIEW
    assert "впевненість" in res.notes[0]


def test_model_quirks_are_normalized(tree, cfg):
    # список замість словника, впевненість у відсотках, теги рядком, HTML в описі
    raw = item(
        attributes=[{"name": "Колір", "value": "білий"}],
        confidence=85,
        tags="#Чайник, чайник, Скляний чайник, чайник 1.7 л",
        description=f"<p>{GOOD_DESC}</p>",
    )
    res, errors = check_item(raw, tree, cfg.rules)
    assert errors == []
    assert res.attributes == {"Колір": "білий"}
    assert res.confidence == 0.85
    assert res.tags == ["чайник", "скляний чайник", "чайник 1.7 л"]
    assert "<p>" not in res.description


def test_clean_tags_dedup_and_limit():
    assert clean_tags(["#A", "a", " b ", "c"], 2) == ["a", "b"]
