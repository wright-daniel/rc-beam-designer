"""
ai/capabilities/engineering_design_review/ — Capability EC-002.

Implements the Context Builder and Reasoning Strategy for "Engineering
Design Review": an AI review of a completed, already-drawn beam design,
downstream of both the engineering engine (beam_design.py) and the
drawing module (drawing/). Sprint scope: Beam only (see EC-002's
Overall Workflow, which is beam-specific end to end).

This is not a redesign capability (EC-002 Philosophy). It never
recalculates, never invents reinforcement, and never recommends design
changes — see context_builder.py and reasoning.py's docstrings for how
each of those boundaries is enforced structurally.
"""
