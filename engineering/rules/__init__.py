"""Recommendation rule tables for each structural element."""
from .beam_rules    import BEAM_RECOMMENDATION_RULES, BEAM_DEFICIT_FALLBACK
from .slab_rules    import SLAB_RECOMMENDATION_RULES, SLAB_DEFICIT_FALLBACK
from .column_rules  import (COLUMN_RECOMMENDATION_RULES, COLUMN_DEFICIT_FALLBACK,
                             COLUMN_DETAILING_CHECK_KEYS)
from .footing_rules import FOOTING_RECOMMENDATION_RULES, FOOTING_DEFICIT_FALLBACK
