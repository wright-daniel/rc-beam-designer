"""
ai/ — RCDesignSuite's AI subsystem (Sprint 1 scope).

Public surface. Everything outside this package should import from here,
not reach into ai.manager / ai.providers.* / ai.capabilities.* directly.

    from ai import get_ai_service, AITask

No engineering module (beam_design.py, column_design.py, slab_design.py,
footing_design.py, schema.py, database.py, reinforcement_optimizer.py,
column_slenderness*.py, validation.py) may import anything from this
package. That rule is enforced by tests/ai/test_no_ai_imports_in_engine.py.
"""

from ai.interfaces import AITask, AIRequest, AIResponse
from ai.manager import AIService, get_ai_service

__all__ = ["AITask", "AIRequest", "AIResponse", "AIService", "get_ai_service"]
