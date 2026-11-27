"""S6-T2: features without leakage. Run the leakage checks with:  pytest -v -k leakage"""
import numpy as np
import pandas as pd

from ml import features
from tests.ml_synth import cve_table


def built(frame, history=None, **kwargs):
    builder = features.FeatureBuilder(**kwargs).fit(frame)
    matrix, names = builder.transform(frame, frame if history is None else history)
    return matrix.toarray(), names


def test_leakage_checklist_covers_every_dataset_column():
    assert set(features.LEAKAGE_CHECKLIST) == set(cve_table(50).columns)
    for column in ("has_exploit_ref", "in_kev", "days_to_kev", "kev_vendor", "epss_latest", "last_modified", "vuln_status"):
        assert features.LEAKAGE_CHECKLIST[column][0] == features.LEFT_OUT


def test_leakage_left_out_columns_do_not_change_the_features():
    frame = cve_table(400)
    before, names = built(frame)
    scrambled = frame.copy()
    rng = np.random.default_rng(0)
    for column in features.FORBIDDEN:
        scrambled[column] = scrambled[column].sample(frac=1, random_state=1).to_numpy()
    scrambled["has_exploit_ref"] = rng.random(len(frame)) < 0.5
    after, _ = built(scrambled)
    assert np.array_equal(before, after)
    assert not any(n in names for n in ("has_exploit_ref", "epss_latest", "in_kev", "year"))


def test_leakage_counts_use_only_the_past():
    frame = cve_table(600).sort_values("published").reset_index(drop=True)
    cut = frame["published"].iloc[300]
    past = frame[frame["published"] < cut]
    builder = features.FeatureBuilder().fit(past)
    with_future = builder.tabular(past, frame)        # the history includes later CVEs and KEV entries
    past_only = builder.tabular(past, past.assign(kev_date_added=past["kev_date_added"].where(past["kev_date_added"] < cut)))
    assert np.allclose(with_future.to_numpy(), past_only.to_numpy())


def test_leakage_words_and_cwes_learned_from_training_rows_only():
    train = cve_table(300)
    test = train.copy()
    test["description"] = "zebra quokka overflow"
    test["cwe"] = "CWE-999"
    builder = features.FeatureBuilder().fit(train)
    matrix, names = builder.transform(test, train)
    assert not any(n in names for n in ("word:zebra", "word:quokka", "cwe_CWE-999"))
    assert matrix[:, names.index("cwe_other")].toarray().ravel().all()


def test_vector_parts_across_cvss_versions():
    assert features.parse_vector("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:N")["UI"] == "R"
    v2 = features.parse_vector("AV:N/AC:L/Au:N/C:P/I:P/A:C")
    assert v2 == {"AV": "N", "AC": "L", "PR": "N", "C": "L", "I": "L", "A": "H"}
    v4 = features.parse_vector("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:A/VC:H/VI:L/VA:N/SC:N/SI:N/SA:N")
    assert v4 == {"AV": "N", "AC": "L", "PR": "N", "UI": "R", "C": "H", "I": "L", "A": "N"}
    assert features.parse_vector(None) == {}


def test_popularity_counts_by_hand():
    history = pd.DataFrame({
        "published": pd.to_datetime(["2022-01-01", "2022-02-01", "2022-03-01"]),
        "nvd_vendor": ["acme", "acme", "acme"], "nvd_product": ["web", "web", "db"],
        "kev_date_added": pd.to_datetime(["2022-01-10", None, None]),
    })
    counts = features.popularity(history, history)
    assert list(np.expm1(counts["vendor_prior_cves"]).round()) == [0, 1, 2]
    assert list(np.expm1(counts["vendor_prior_kev"]).round()) == [0, 1, 1]
    assert list(np.expm1(counts["product_prior_cves"]).round()) == [0, 1, 0]


def test_without_references_option():
    _, names = built(cve_table(200), use_references=False)
    assert "n_references" not in names
