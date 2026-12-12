"""Safe discovery and execution of repository functional checks."""

from synapse_ai.functional_testing.runner import (
    DiscoveredTestCommand,
    FunctionalTestResult,
    discover_test_command,
    run_functional_checks,
)

__all__ = [
    "DiscoveredTestCommand",
    "FunctionalTestResult",
    "discover_test_command",
    "run_functional_checks",
]
