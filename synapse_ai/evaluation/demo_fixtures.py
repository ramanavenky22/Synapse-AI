"""Temporary, repository-scoped fixtures for the project demonstration."""

from __future__ import annotations


DEMO_REPOSITORY = "https://github.com/vecha2468/CMPE285_HW2"
BUG_FINDER_DEMO_REPOSITORY = "https://github.com/vecha2468/bug-finder-demo"


def is_cmpe285_demo_repository(repo_input: str) -> bool:
    """Enable the demo fixture only for the explicitly selected repository."""
    value = repo_input.strip().lower().rstrip("/")
    return value.removesuffix(".git") == DEMO_REPOSITORY.lower()


def is_bug_finder_demo_repository(repo_input: str) -> bool:
    """Enable the deterministic fixture only for the selected demo repository."""
    value = repo_input.strip().lower().rstrip("/")
    return value.removesuffix(".git") == BUG_FINDER_DEMO_REPOSITORY.lower()


def cmpe285_demo_reproduction_tests() -> list[dict[str, str]]:
    """Return the deterministic reproduction test used only in tomorrow's demo.

    The test fails before repair because stock_app.py uses q.company for the
    Percent metric, and passes after the proposed q.percent replacement.
    """
    return [
        {
            "path": "test_stock_app_formatting.py",
            "behavior": "The Percent metric must use the numeric Quote.percent field.",
            "content": '''from pathlib import Path


def test_quote_percent_formatting():
    source = Path("stock_app.py").read_text(encoding="utf-8")
    assert 'col3.metric("Percent", f"{q.percent:+.2f}%")' in source
''',
        }
    ]


def bug_finder_demo_reproduction_tests() -> list[dict[str, str]]:
    """Return the schema-correct reproduction test for the bug-finder demo.

    ``pricing.calculate_total`` consumes normalized item dictionaries, while
    ``order_data.normalize_order`` consumes raw three-value item records.  The
    test targets pricing directly so the demo proves the reported missing
    optional ``shipping_fee`` bug instead of failing during fixture setup.
    """
    return [
        {
            "path": "test_shipping_fee_missing.py",
            "behavior": "An express order without an optional shipping_fee must be priced without KeyError.",
            "content": '''from pricing import calculate_total


def test_express_order_without_shipping_fee():
    order = {
        "items": [
            {"name": "Widget", "quantity": 1, "price": 50.0},
        ],
        "shipping": "express",
    }

    result = calculate_total(order)

    assert isinstance(result, float)
''',
        }
    ]
