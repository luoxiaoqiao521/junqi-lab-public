"""Synthetic J2 judgment regression without replay assets."""

import json

from verify import grouped_marks, paired, passes_judgment


def compare(old, new):
    keys = [(str(root), 20) for root in range(40)]
    codes = {'wrong': -1, 'right': 1, 'unknown': 0}
    moves = {str(code): [code] for code in codes.values()}
    meta = {key[0]: ('t1', index // 20) for index, key in enumerate(keys)}
    labels = {key: (1, moves) for key in keys}
    roots = {key: ('tactical', 1, 0) for key in keys}
    base, search = ({key: [1, 0, codes[mark]] for key, mark in zip(keys, arm, strict=True)}
                    for arm in (old, new))
    return paired(grouped_marks(base, search, labels, roots, meta)['t1'])


def main():
    old = ['wrong', 'right'] * 20
    missing = compare(old, ['unknown', 'right'] * 20)
    assert missing['decided']['difference'] == -1
    assert missing['decided']['ci95'] == [-1, -1]
    assert missing['conservative']['difference'] == 0
    assert missing['conservative']['ci95'] == [0, 0]
    assert not passes_judgment(missing)
    for outcome in missing['pairs'].values():
        assert outcome['transitions'] == {
            'wrong': {'wrong': 0, 'right': 0, 'unknown': 20},
            'right': {'wrong': 0, 'right': 20, 'unknown': 0},
            'unknown': {'wrong': 0, 'right': 0, 'unknown': 0},
        }
        assert outcome['wrong_to_unknown'] == [(str(root), 20) for root in range(0, 40, 2)]
        assert outcome['search']['error_bounds'] == [0, 0.5]
    gain = compare(old, ['right'] * 40)
    assert passes_judgment(gain)
    undecided = compare(old, ['unknown'] * 40)
    assert undecided['decided']['ci95'] is None
    assert undecided['conservative']['ci95'] == [1, 1]
    assert not passes_judgment(undecided)
    assert not passes_judgment({'ci95': [-1, -1]})
    print(json.dumps({'gates': {'wrong_to_unknown': True, 'wrong_to_right': True, 'all_unknown': True,
                                'legacy_gate_refused': True},
                      'synthetic_decided_ci95': missing['decided']['ci95'],
                      'synthetic_conservative_ci95': missing['conservative']['ci95']}))


if __name__ == '__main__':
    main()
