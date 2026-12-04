"""Live action plane: declarative drawing, auto-routing and the audit panel.

Every action is dry-run by default, probes the actual client capabilities, and reports what it could not verify
instead of assuming success.
"""

from __future__ import annotations
