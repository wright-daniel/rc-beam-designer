"""
drawing/ — deterministic engineering output layer.

Turns a verified engineering result (plus the original inputs that
produced it) into a visual drawing. Deliberately NOT an AI capability:
no uncertainty, no provider, no fallback. A pure, deterministic transform,
exactly like the engineering engine itself — just downstream of it.

Never imports from beam_design.py/column_design.py/etc. to compute
anything; only reads already-verified fields. Never imported by ai/, and
never imports ai/ — this is a sibling output layer, not part of the AI
subsystem.
"""
