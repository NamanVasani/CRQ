"""Naman: chores ("find the version", "ask the maker") go after every real fix, so "Attacked now" always comes first."""
from app.customer.actions import chores_after_fixes


def t(key, asset):
    return {"key": key, "asset_id": asset}


def keys(tasks):
    return [x["key"] for x in tasks]


def test_real_account_shape_chores_wait_for_every_fix():
    tasks = [t("update:chamilo", 1), t("vendor:chamilo", 1), t("update:b", 2), t("update:c", 3), t("update:c2", 3),
             t("version:d", 4), t("habit:mfa", None)]
    out = keys(chores_after_fixes(tasks))
    assert out[:3] == ["update:chamilo", "update:b", "update:c"]
    assert out[3:] == ["update:c2", "vendor:chamilo", "version:d", "habit:mfa"]


def test_only_chores():
    tasks = [t("version:a", 1), t("vendor:b", 2), t("habit:x", None)]
    assert keys(chores_after_fixes(tasks)) == ["version:a", "vendor:b", "habit:x"]


def test_one_fix_five_chores():
    tasks = [t("version:a", 1), t("vendor:b", 2), t("update:c", 3), t("version:d", 4), t("version:e", 5),
             t("vendor:f", 6), t("habit:x", None)]
    out = keys(chores_after_fixes(tasks))
    assert out[:3] == ["update:c", "version:a", "vendor:b"]
    assert out[3:] == ["version:d", "version:e", "vendor:f", "habit:x"]


def test_chore_only_system_after_systems_with_fixes():
    tasks = [t("version:a", 1), t("update:b", 2), t("update:c", 3), t("update:d", 4), t("update:e", 5), t("vendor:e", 5)]
    out = keys(chores_after_fixes(tasks))
    assert out == ["update:b", "update:c", "update:d", "update:e", "vendor:e", "version:a"]


def test_empty():
    assert chores_after_fixes([]) == []


def test_every_attacked_fix_comes_before_any_chore():
    """The real account: the first three systems had a chore each, and they stood before the next systems' attacked fixes."""
    tasks = [x for n in range(1, 9) for x in (t(f"update:{n}", n), t(f"version:{n}", n))] + [t("vendor:only", 9), t("habit:x", None)]
    out = chores_after_fixes(tasks)
    assert keys(out)[:8] == [f"update:{n}" for n in range(1, 9)]
    assert keys(out)[8:] == [f"version:{n}" for n in range(1, 9)] + ["vendor:only", "habit:x"]
    assert sorted(keys(out)) == sorted(keys(tasks))   # nothing lost, nothing twice
