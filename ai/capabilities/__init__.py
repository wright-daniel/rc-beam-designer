"""
ai/capabilities/ — one subpackage per approved Capability Specification.

Each capability owns its Context Builder and its reasoning strategy
together, per the project's "think in capabilities" decision — these stay
cohesive rather than being split across parallel ai/prompts/ and ai/context/
folders by technical layer.

Sprint 1 contains exactly one capability: engineering_explanation (EC-001).
"""
