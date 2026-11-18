"""TF-IDF based bill similarity analysis."""

from __future__ import annotations

from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


@dataclass(frozen=True)
class BillText:
    bill_id: str
    name: str
    summary_text: str = ""


def build_bill_text(bill: BillText) -> str:
    """Combine bill title and summary for similarity analysis."""
    name = (bill.name or "").strip()
    summary = (bill.summary_text or "").strip()
    return f"{name} {summary}".strip()


def calculate_similarity(bills: list[BillText]) -> list[list[float]]:
    """Calculate pairwise cosine similarity using character n-grams."""
    if not bills:
        return []

    texts = [build_bill_text(bill) for bill in bills]
    if not any(texts):
        return [[0.0 for _ in bills] for _ in bills]

    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4))
    vectors = vectorizer.fit_transform(texts)
    matrix = cosine_similarity(vectors)

    return matrix.tolist()



def cluster_bills(
    bills: list[BillText],
    threshold: float = 0.6,
) -> list[list[str]]:
    """Group bills connected by cosine similarity above threshold."""
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1")

    if len({bill.bill_id for bill in bills}) != len(bills):
        raise ValueError("bill_id values must be unique")

    similarity = calculate_similarity(bills)
    visited: set[int] = set()
    clusters: list[list[str]] = []

    for start in range(len(bills)):
        if start in visited:
            continue

        stack = [start]
        visited.add(start)
        cluster: list[str] = []

        while stack:
            current = stack.pop()
            cluster.append(bills[current].bill_id)

            for neighbor in range(len(bills)):
                if neighbor not in visited and similarity[current][neighbor] >= threshold:
                    visited.add(neighbor)
                    stack.append(neighbor)

        clusters.append(sorted(cluster))

    return sorted(clusters, key=lambda group: (-len(group), group))



def load_bill_texts(session, era: str | None = None) -> list[BillText]:
    """Load bill titles and summaries from the database."""
    from sqlalchemy import select

    from .models import Bill

    query = (
        select(Bill)
        .where(
            Bill.summary_text.is_not(None),
            Bill.summary_text != "",
        )
        .order_by(Bill.bill_id)
    )

    if era is not None:
        query = query.where(Bill.era == era)

    bills = session.scalars(query).all()

    return [
        BillText(
            bill_id=bill.bill_id,
            name=bill.name or "",
            summary_text=bill.summary_text or "",
        )
        for bill in bills
    ]



def cluster_bills_complete(
    bills: list[BillText],
    threshold: float = 0.8,
) -> list[list[str]]:
    """Cluster bills with complete-linkage cosine similarity."""
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1")

    if len({bill.bill_id for bill in bills}) != len(bills):
        raise ValueError("bill_id values must be unique")

    if not bills:
        return []

    similarity = calculate_similarity(bills)
    groups = [[i] for i in range(len(bills))]

    while True:
        best_pair = None
        best_score = threshold

        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                score = min(
                    similarity[a][b]
                    for a in groups[i]
                    for b in groups[j]
                )

                if score >= best_score:
                    if best_pair is None or score > best_score:
                        best_score = score
                        best_pair = (i, j)

        if best_pair is None:
            break

        i, j = best_pair
        groups[i].extend(groups[j])
        del groups[j]

    clusters = [
        sorted(bills[index].bill_id for index in group)
        for group in groups
    ]

    return sorted(clusters, key=lambda group: (-len(group), group))
