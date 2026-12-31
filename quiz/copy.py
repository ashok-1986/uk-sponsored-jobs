"""The quiz's wording. "Why it fits" is filled from these two tables."""

TYPE_PHRASES = {
    "R": "hands-on, practical work",
    "I": "working things out from evidence",
    "A": "creating and designing",
    "S": "helping and explaining",
    "E": "persuading and leading",
    "C": "organised, detailed work",
}

ROLE_PHRASES = {
    "business-analyst": "careful records and clear reasoning about how a business works",
    "data-analyst": "numbers, patterns and checking details",
    "administrator": "keeping records and following steps",
    "customer-service-executive": "steady processes and helping people with problems",
    "hr-assistant": "dealing with people while keeping records straight",
    "project-engineer": "detailed planning around how physical things are built",
    "project-coordinator": "getting people moving and keeping plans on track",
    "finance-assistant": "careful work with figures and forms",
}


def why(top_type, slug, weights):
    main = TYPE_PHRASES[max(weights, key=weights.get)]
    if top_type not in weights:
        return f"You liked {TYPE_PHRASES[top_type]}. This role is mainly {main}, which is not your strongest interest."
    uses = ROLE_PHRASES.get(slug) or main
    return f"You liked {TYPE_PHRASES[top_type]}. This role uses {uses}."
