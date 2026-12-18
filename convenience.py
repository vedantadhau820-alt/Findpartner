"""Reproducible proximity rating from recorded facility distances.

This is an availability-of-information and proximity score, not a health,
safety, travel-time or verification assessment. No external lookups are made.
"""
FACILITY_GROUPS = (
    ("pharmacy", "Medical / pharmacy", frozenset(("pharmacy", "medical", "medical_store", "chemist"))),
    ("hospital", "Hospital", frozenset(("hospital",))),
    ("transport", "Public transport", frozenset(("bus", "bus_stop", "metro", "railway", "train", "train_station", "railway_station", "transport", "auto_stand"))),
)
DISTANCE_TIERS = ((250, 10), (500, 8), (1000, 6), (2000, 4), (5000, 2))

def distance_score(distance_m):
    return next((points for limit, points in DISTANCE_TIERS if distance_m <= limit), 0)

def rate_convenience(places):
    """Use each category's nearest facility. Unknown categories earn no points,
    but are reported explicitly; a wholly unknown listing gets no numeric rating.
    """
    groups = {}
    for key, label, kinds in FACILITY_GROUPS:
        valid = [p for p in places
                 if (p.kind or "").strip().lower() in kinds
                 and isinstance(p.distance_m, int) and p.distance_m >= 0]
        nearest = min(valid, key=lambda p: (p.distance_m, p.name or "")) if valid else None
        groups[key] = {
            "label": label,
            "name": nearest.name if nearest is not None else None,
            "distance_m": nearest.distance_m if nearest is not None else None,
            "points": distance_score(nearest.distance_m) if nearest is not None else None,
        }
    covered = sum(group["distance_m"] is not None for group in groups.values())
    # Only known distances contribute; denominator remains three categories.
    score = round(sum(group["points"] or 0 for group in groups.values()) / 3, 1) if covered else None
    return {"score": score, "covered": covered, "total": 3, "groups": groups}
