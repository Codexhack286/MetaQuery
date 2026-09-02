"""
AdaptiveDB — Top-level package init.
Exposes version and a convenience logger.
"""
from __future__ import annotations

import logging
import asyncio

__version__ = "0.1.0"
__author__ = "AdaptiveDB Research Team"

# Package-level logger — components get child loggers via getLogger(__name__)
logger = logging.getLogger("adaptivedb")

if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
	asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
