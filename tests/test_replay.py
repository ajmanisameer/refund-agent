from collections import Counter

from refund_agent.replay import PAST, replay
from refund_agent.shop import Policy

OUTCOMES = {"pay", "ask_a_person", "refuse"}


def counts(totals):
    return {outcome: part["count"] for outcome, part in totals.items()}


def test_the_same_rules_change_nothing():
    found = replay(Policy(), Policy())
    assert found["before"] == found["after"] and found["changed"] == []


def test_every_request_is_counted_once():
    found = replay(Policy(), Policy(60, 5_000))
    for totals in (found["before"], found["after"]):
        assert set(totals) == OUTCOMES
        assert sum(counts(totals).values()) == len(PAST) == 200
        assert sum(part["cents"] for part in totals.values()) == sum(p.cents for p in PAST)


def test_the_changes_explain_the_difference():
    found = replay(Policy(), Policy(45, 20_000))
    moved = Counter(counts(found["before"]))
    for change in found["changed"]:
        moved[change["before"]] -= 1
        moved[change["after"]] += 1
    assert moved == Counter(counts(found["after"]))


def test_a_lower_limit_only_sends_more_to_a_person():
    changed = replay(Policy(), Policy(30, 5_000))["changed"]
    assert changed
    assert {(c["before"], c["after"]) for c in changed} == {("pay", "ask_a_person")}
    assert all(5_000 < c["cents"] <= 10_000 for c in changed)


def test_more_days_never_refuses_what_was_fine():
    changed = replay(Policy(), Policy(60, 10_000))["changed"]
    assert changed
    assert all(c["before"] == "refuse" and 30 < c["days"] <= 60 for c in changed)
