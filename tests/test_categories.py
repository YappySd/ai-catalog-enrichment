import pytest

from catalog_ai.categories import CategoryTree

TREE = """
# коментар
Електроніка [1]
  Аудіо [10]
    Навушники [11] (гарнітура, вкладиші)
    Колонки [12]
Дім
  Чайники
"""


def test_parse_tree_ids_paths_and_synonyms():
    t = CategoryTree.from_text(TREE)
    assert [c.name for c in t.leaves] == ["Навушники", "Колонки", "Чайники"]
    head = t.get("11")
    assert head.full_path == "Електроніка > Аудіо > Навушники"
    assert head.synonyms == ("гарнітура", "вкладиші")
    assert "також: гарнітура" in head.hint
    # Без ID у дужках генерується стабільний ID
    kettles = t.leaves[-1]
    assert kettles.id == CategoryTree.from_text(TREE).leaves[-1].id
    assert not t.get("1").is_leaf


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError, match="Повторюється"):
        CategoryTree.from_text("A [1]\nB [1]\n")


def test_resolve_by_name_when_id_is_wrong():
    t = CategoryTree.from_text(TREE)
    cat, note = t.resolve("999", "Аудіо > Навушники")
    assert cat.id == "11" and "виправлено" in note
    cat, note = t.resolve("1", None)
    assert cat is None and "не кінцева" in note
    cat, note = t.resolve("12")
    assert cat.id == "12" and note == ""


def test_candidates_prefer_title_and_synonyms(tree):
    top = tree.candidates(
        "Повербанк Nebo 10000 мАг тонкий", 3, title="Повербанк Nebo 10000 мАг тонкий"
    )
    assert top[0].name == "Павербанки"
    assert len(tree.candidates("щось", 0)) == len(tree.leaves)


def test_fingerprint_changes_with_tree():
    a = CategoryTree.from_text(TREE).fingerprint()
    b = CategoryTree.from_text(TREE + "  Кавоварки\n").fingerprint()
    assert a != b
