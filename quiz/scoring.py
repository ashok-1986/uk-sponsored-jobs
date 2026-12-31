"""Code decides the roles: plain sums, no AI and no Django."""

TYPES = "RIASEC"  # also the order that settles ties
MIN_ANSWERS = 12
MAX_ROLE_SCORE = 8 * (3 + 2 + 1)  # every type liked, in a role with three letters


def enough(answers):
    return len(answers) >= MIN_ANSWERS and len(set(answers.values())) > 1


def type_scores(answers, items):
    scores = dict.fromkeys(TYPES, 0)
    for item in items:
        scores[item["type"]] += answers.get(item["id"], 0)
    return scores


def top_types(scores):
    return sorted(TYPES, key=lambda letter: -scores[letter])[:3]


def role_score(scores, weights):
    return sum(scores.get(letter, 0) * weight for letter, weight in weights.items())


def top_roles(scores, roles, count=3):
    return sorted(roles, key=lambda role: (-role_score(scores, role["interest_weights"]), role["slug"]))[:count]


def fit(scores, weights):
    """A label, never a number. One scale for every role, so a label never contradicts the order."""
    share = role_score(scores, weights) / MAX_ROLE_SCORE
    if not share:
        return "No close match"
    return "Strong fit" if share >= 0.75 else "Good fit" if share >= 0.5 else "Possible fit"
