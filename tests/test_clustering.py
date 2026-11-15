"""Tests for A-06 bill similarity and clustering."""

import pytest

from billtrack.clustering import (
    BillText,
    calculate_similarity,
    cluster_bills,
    cluster_bills_complete,
)


def test_similar_bills_are_grouped():
    bills = [
        BillText("B1", "AI regulation", "Artificial intelligence safety requirements"),
        BillText("B2", "AI safety regulation", "Artificial intelligence safety standards"),
        BillText("B3", "Agricultural support", "Farm subsidies and rural development"),
    ]

    similarity = calculate_similarity(bills)

    assert similarity[0][1] > similarity[0][2]
    assert cluster_bills(bills, threshold=0.6) == [["B1", "B2"], ["B3"]]


def test_empty_input():
    assert calculate_similarity([]) == []
    assert cluster_bills([]) == []


def test_empty_texts():
    bills = [BillText("B1", ""), BillText("B2", "")]
    assert cluster_bills(bills) == [["B1"], ["B2"]]


def test_mixed_empty_and_nonempty_text():
    bills = [
        BillText("B1", ""),
        BillText("B2", "Artificial intelligence regulation"),
    ]
    assert cluster_bills(bills) == [["B1"], ["B2"]]


@pytest.mark.parametrize("threshold", [-0.1, 1.1])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError):
        cluster_bills([BillText("B1", "Test")], threshold)


def test_duplicate_bill_ids():
    bills = [BillText("B1", "Test"), BillText("B1", "Other")]

    with pytest.raises(ValueError):
        cluster_bills(bills)


def test_complete_linkage_groups_similar_korean_bills():
    bills = [
        BillText("B1", "\uac1c\uc778\uc815\ubcf4 \ubcf4\ud638\ubc95 \uc77c\ubd80\uac1c\uc815\ubc95\ub960\uc548"),
        BillText("B2", "\uac1c\uc778\uc815\ubcf4 \ubcf4\ud638\ubc95 \uc77c\ubd80\uac1c\uc815\ubc95\ub960\uc548"),
        BillText("B3", "\ub18d\uc5b4\ucd0c \uc9c0\uc6d0 \ud2b9\ubcc4\ubc95\uc548"),
    ]

    assert cluster_bills_complete(bills, threshold=0.8) == [
        ["B1", "B2"],
        ["B3"],
    ]


def test_complete_linkage_rejects_chain_connections(monkeypatch):
    bills = [
        BillText("A", "first"),
        BillText("B", "second"),
        BillText("C", "third"),
    ]

    matrix = [
        [1.0, 0.95, 0.20],
        [0.95, 1.0, 0.90],
        [0.20, 0.90, 1.0],
    ]

    monkeypatch.setattr(
        "billtrack.clustering.calculate_similarity",
        lambda _: matrix,
    )

    assert cluster_bills_complete(bills, threshold=0.8) == [
        ["A", "B"],
        ["C"],
    ]
