"""Tests for A-06 bill similarity and clustering."""

import pytest

from billtrack.clustering import BillText, calculate_similarity, cluster_bills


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
