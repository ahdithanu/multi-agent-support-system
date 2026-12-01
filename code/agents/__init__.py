"""
Agent registry package.

Importing this package imports every specialist agent module, and each module calls
register() at import time. After all five are imported, agent_contracts.AGENT_REGISTRY
holds five contracts and agent_contracts.all_user_stories() returns 15 stories.
"""

from __future__ import annotations

from . import business_marketing  # noqa: F401
from . import data_science  # noqa: F401
from . import membership_fraud  # noqa: F401
from . import order_shipping  # noqa: F401
from . import product_recommendation  # noqa: F401

__all__ = [
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
]
