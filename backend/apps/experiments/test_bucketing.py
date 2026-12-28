from collections import Counter

from .bucketing import assign_variant


def test_same_user_and_experiment_always_yields_same_variant():
    variants = ("control", "treatment")
    first = assign_variant("user-42", "exp-onboarding-v2", variants)
    for _ in range(100):
        assert assign_variant("user-42", "exp-onboarding-v2", variants) == first


def test_distribution_across_10k_users_is_balanced_within_tolerance():
    variants = ("control", "treatment")
    n_users = 10_000
    counts = Counter(
        assign_variant(f"synthetic-user-{i}", "exp-checkout-flow", variants)
        for i in range(n_users)
    )
    assert set(counts.keys()) == set(variants)
    expected = n_users / len(variants)
    tolerance = 0.03 * n_users  # +/- 3% tolerance
    for variant in variants:
        assert abs(counts[variant] - expected) <= tolerance


def test_different_experiments_bucket_independently():
    variants = ("control", "treatment")
    n_users = 2_000
    same_count = sum(
        1
        for i in range(n_users)
        if assign_variant(f"user-{i}", "exp-alpha", variants)
        == assign_variant(f"user-{i}", "exp-beta", variants)
    )
    overlap_ratio = same_count / n_users
    # Independent 50/50 assignments overlap ~50% of the time (allow 42%..58%)
    assert 0.42 <= overlap_ratio <= 0.58
