"""
bbs_generator.py
Bar Bending Schedule (BBS) Generator Module
Generates BBS with bar marks, shape codes, lengths, quantities, and weights.
Direct port of server/core/bbsGenerator.ts
"""

import math

# IS 2502 Shape Codes
SHAPE_CODES = {
    "STRAIGHT": 1,
    "BENT_45_DEGREES": 2,
    "BENT_90_DEGREES": 3,
    "BENT_135_DEGREES": 4,
    "BENT_180_DEGREES": 5,
    "STIRRUP_RECTANGULAR": 10,
    "STIRRUP_CIRCULAR": 11,
}


def calculate_bar_weight(diameter, length):
    """Weight (kg) = (pi/4) x d^2 x L x rho / 10^6
    Simplified: weight (kg) = (d^2 x L) / 162.28
    where d is in mm, L is in mm"""
    return (diameter**2 * length) / 162.28


def get_shape_description(shape_code):
    mapping = {
        SHAPE_CODES["STRAIGHT"]: "Straight bar",
        SHAPE_CODES["BENT_45_DEGREES"]: "Bent 45 deg",
        SHAPE_CODES["BENT_90_DEGREES"]: "Bent 90 deg (L-shaped)",
        SHAPE_CODES["BENT_135_DEGREES"]: "Bent 135 deg",
        SHAPE_CODES["BENT_180_DEGREES"]: "Bent 180 deg (U-shaped)",
        SHAPE_CODES["STIRRUP_RECTANGULAR"]: "Rectangular stirrup",
        SHAPE_CODES["STIRRUP_CIRCULAR"]: "Circular stirrup",
    }
    return mapping.get(shape_code, "Custom shape")


def generate_bbs(element_type, element_id, bars):
    """bars: list of dicts with keys barMark, diameter, length, quantity, shapeCode"""
    items = []
    for bar in bars:
        weight = calculate_bar_weight(bar["diameter"], bar["length"])
        items.append({
            "barMark": bar["barMark"],
            "shapeCode": bar["shapeCode"],
            "length": bar["length"],
            "quantity": bar["quantity"],
            "weight": weight,
            "totalWeight": weight * bar["quantity"],
            "remarks": get_shape_description(bar["shapeCode"]),
        })

    total_weight = sum(item["totalWeight"] for item in items)
    total_quantity = sum(item["quantity"] for item in items)

    return {
        "elementType": element_type,
        "elementId": element_id,
        "items": items,
        "totalWeight": total_weight,
        "totalQuantity": total_quantity,
    }


def generate_slab_bbs(element_id, main_bars, dist_bars):
    """main_bars / dist_bars: dicts with keys diameter, spacing, length, width"""
    items = []

    # Main bars
    main_quantity = math.ceil(main_bars["width"] / main_bars["spacing"])
    main_weight = calculate_bar_weight(main_bars["diameter"], main_bars["length"])
    items.append({
        "barMark": "A1",
        "shapeCode": SHAPE_CODES["STRAIGHT"],
        "length": main_bars["length"],
        "quantity": main_quantity,
        "weight": main_weight,
        "totalWeight": main_quantity * main_weight,
        "remarks": "Main reinforcement",
    })

    # Distribution bars
    dist_quantity = math.ceil(dist_bars["width"] / dist_bars["spacing"])
    dist_weight = calculate_bar_weight(dist_bars["diameter"], dist_bars["length"])
    items.append({
        "barMark": "A2",
        "shapeCode": SHAPE_CODES["STRAIGHT"],
        "length": dist_bars["length"],
        "quantity": dist_quantity,
        "weight": dist_weight,
        "totalWeight": dist_quantity * dist_weight,
        "remarks": "Distribution reinforcement",
    })

    total_weight = sum(item["totalWeight"] for item in items)
    total_quantity = sum(item["quantity"] for item in items)

    return {
        "elementType": "Slab",
        "elementId": element_id,
        "items": items,
        "totalWeight": total_weight,
        "totalQuantity": total_quantity,
    }


def generate_beam_bbs(element_id, tension_bars, compression_bars=None, stirrups=None):
    """tension_bars/compression_bars: dicts with keys diameter, count, length
    stirrups: dict with keys diameter, spacing, length, beamLength"""
    items = []

    # Tension bars
    tension_weight = calculate_bar_weight(tension_bars["diameter"], tension_bars["length"])
    items.append({
        "barMark": "B1",
        "shapeCode": SHAPE_CODES["BENT_90_DEGREES"],
        "length": tension_bars["length"],
        "quantity": tension_bars["count"],
        "weight": tension_weight,
        "totalWeight": tension_bars["count"] * tension_weight,
        "remarks": "Tension reinforcement",
    })

    # Compression bars (if doubly reinforced)
    if compression_bars:
        compression_weight = calculate_bar_weight(compression_bars["diameter"], compression_bars["length"])
        items.append({
            "barMark": "B2",
            "shapeCode": SHAPE_CODES["BENT_90_DEGREES"],
            "length": compression_bars["length"],
            "quantity": compression_bars["count"],
            "weight": compression_weight,
            "totalWeight": compression_bars["count"] * compression_weight,
            "remarks": "Compression reinforcement",
        })

    # Stirrups
    if stirrups:
        stirrup_quantity = math.ceil(stirrups["beamLength"] / stirrups["spacing"])
        stirrup_weight = calculate_bar_weight(stirrups["diameter"], stirrups["length"])
        items.append({
            "barMark": "B3",
            "shapeCode": SHAPE_CODES["STIRRUP_RECTANGULAR"],
            "length": stirrups["length"],
            "quantity": stirrup_quantity,
            "weight": stirrup_weight,
            "totalWeight": stirrup_quantity * stirrup_weight,
            "remarks": "Stirrups",
        })

    total_weight = sum(item["totalWeight"] for item in items)
    total_quantity = sum(item["quantity"] for item in items)

    return {
        "elementType": "Beam",
        "elementId": element_id,
        "items": items,
        "totalWeight": total_weight,
        "totalQuantity": total_quantity,
    }
