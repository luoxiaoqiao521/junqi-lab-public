"""Compare two classifiers on identical roots without giving credit for abstaining."""

MARKS = ('wrong', 'right', 'unknown')


def rates(errors, decided, unknown):
    eligible = decided + unknown
    return {
        'decided': errors / decided if decided else None,
        'conservative': (errors + unknown) / eligible if eligible else None,
    }


def summary(marks):
    errors = marks.count('wrong')
    decided = errors + marks.count('right')
    unknown = marks.count('unknown')
    scores = rates(errors, decided, unknown)
    lower = errors / len(marks) if marks else None
    return dict(errors=errors, decided=decided, unknown=unknown, rates=scores,
                error_bounds=[lower, scores['conservative']])


def compare(base, search):
    """Rows are old marks, columns are new marks, and right includes draws."""
    if base.keys() != search.keys():
        raise ValueError('Paired judgments require identical roots')
    transitions = {mark: dict.fromkeys(MARKS, 0) for mark in MARKS}
    wrong_to_unknown = []
    for root, old in base.items():
        new = search[root]
        if old not in MARKS or new not in MARKS:
            raise ValueError('Invalid paired judgment mark')
        transitions[old][new] += 1
        if old == 'wrong' and new == 'unknown':
            wrong_to_unknown.append(root)
    return dict(transitions=transitions, wrong_to_unknown=wrong_to_unknown,
                base=summary(list(base.values())), search=summary(list(search.values())))
