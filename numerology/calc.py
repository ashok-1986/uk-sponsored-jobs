"""The life path number, and what people say about it. For fun only: it feeds nothing else."""

MASTERS = {11, 22, 33}

BLURBS = {
    1: "People link this number with independence and a wish to start things. It is often tied to curiosity and a strong will.",
    2: "People link this number with patience and care for others. It is often tied to tact and a calm way of listening.",
    3: "People link this number with cheerfulness and imagination. It is often tied to warmth and a love of good conversation.",
    4: "People link this number with steadiness and order. It is often tied to loyalty and a liking for things done properly.",
    5: "People link this number with a love of change and new places. It is often tied to quick thinking and a restless mind.",
    6: "People link this number with kindness and a sense of duty. It is often tied to fairness and a wish to make others comfortable.",
    7: "People link this number with deep thought and quiet. It is often tied to questions that others pass over.",
    8: "People link this number with drive and self-control. It is often tied to big aims and a practical outlook.",
    9: "People link this number with generosity and a wide view of the world. It is often tied to compassion and ideals.",
    11: "People link this number with intuition and sensitivity. It is often tied to vivid ideas and strong feelings.",
    22: "People link this number with patience on a grand scale. It is often tied to turning large ideas into something real.",
    33: "People link this number with devotion and gentleness. It is often tied to giving time freely to other people.",
}


def life_path(born) -> int:
    """Add every digit of the date, then keep adding until one digit is left, stopping at 11, 22 or 33."""
    total = sum(int(d) for d in born.strftime("%Y%m%d"))
    while total > 9 and total not in MASTERS:
        total = sum(int(d) for d in str(total))
    return total
