"""Sluice - an unattended agent for recurring payments.

The agent reads renewal notices, decides what to do, and stops at a hard gate
before anything irreversible. The guardrails live in sluice/policy.py and are
plain code, not prompt instructions.
"""

__version__ = "0.1.0"
