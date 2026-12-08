"""Probe strong complete continuation without training or changing live policies."""
from collections import Counter
from contextlib import ExitStack
from math import ceil
import os
from statistics import median
from time import perf_counter

from arena_runner import Peer, check_reply, seat_init_packets
from serial_public_policy_generation import FROZEN_PARENT, build_generation
from serial_public_teacher_replies import frozen_v3, validate_teacher_turn
from serial_worker import ROOT, read, write_receipt


REPLY_EVIDENCE = (ROOT/'build/public-policy-generation'
                  /'audit-public-teacher-first-reply-conversion-51c91bb6e731f9b0c8dc/evidence.json')


def serve_continuation(referee, folder, episode, partner, v3_focal, *, focal_only=False, expected_recipients=None,
                       player_factory=None):
    start = referee.exchange(timeout=10)
    if start['type'] != 'continuation_start' or start['episode'] != episode or start['focal'] not in range(4):
        raise ValueError('invalid full-continuation start')
    recipients = set() if focal_only else {start['focal'] ^ 1, start['focal'] ^ 3}
    if partner:
        recipients.add(start['focal'] ^ 2)
    if v3_focal:
        recipients.add(start['focal'])
    if expected_recipients is not None:
        recipients = expected_recipients
    if start['recipients'] != sum(1 << seat for seat in recipients):
        raise ValueError('continuation substitution included an undeclared seat')
    init = referee.exchange()
    if init['type'] != 'init' or init['version'] != 1 or init['episode'] != episode or 'own_openings' in init:
        raise ValueError('invalid private opening boundary for continuation')
    inits = seat_init_packets(init, (1, 1, 1, 1), 1000)
    with ExitStack() as stack:
        seats = {}
        for seat in sorted(recipients):
            player = player_factory(seat) if player_factory else frozen_v3(folder)
            stack.callback(player.close)
            player.exchange(inits[seat], reply=False)
            seats[seat] = player
        cursors = dict.fromkeys(seats, 0)
        times = []
        while True:
            turn = referee.exchange(timeout=10)
            if turn['type'] == 'continuation_end':
                break
            seat = turn['actor']
            if seat not in seats:
                raise ValueError('received a recipient outside the substituted seats')
            validate_teacher_turn(turn, episode, seat, cursors[seat])
            cursors[seat] = turn['ply']
            began = perf_counter()
            move = check_reply(seats[seat].exchange(turn, timeout=5), turn)
            if turn['ply'] >= start['root_ply']+start['forced_first']:
                times.append(perf_counter()-began)
            referee.exchange(dict(episode=episode, ply=turn['ply'], move=move), reply=False)
        for seat, player in seats.items():
            player.exchange(dict(type='match_end', version=1, episode=episode, seat=seat,
                                 ply=cursors[seat], events=[]), reply=False)
            if player.process.wait(timeout=3):
                raise ValueError('full continuation peer failed clean close')
        if (turn['episode'] != episode or turn['score'] not in range(-1, 3) or turn['baseline'] not in range(-1, 3)
                or not start['root_ply'] <= turn['plies'] <= 900 or len(times) != turn['external_turns'] or
                not 0 <= turn['focal_teacher_agreement'] <= turn['focal_teacher_turns'] <= len(times) or
                (not v3_focal and turn['focal_teacher_turns'])):
            raise ValueError('invalid settlement record or reply count')
        return dict(turn, focal=start['focal'], root_ply=start['root_ply']), times


def comparisons(known, rows):
    cases = [dict(source=root['root'], old=rows[2*i], rescue=rows[2*i+1]) for i, root in enumerate(known)]
    fresh = rows[2*len(known):]
    paired = [(r['old']['score'], r['rescue']['score']) for r in cases
              if min(r['old']['score'], r['rescue']['score']) >= 0]
    summary = dict(natural_root_pairs=len(paired), root_positive=sum(b>a for a,b in paired),
                   root_negative=sum(b<a for a,b in paired),
                   fresh_legacy=Counter(r['baseline'] for r in fresh), fresh_full=Counter(r['score'] for r in fresh),
                   fixed_root_source_families=len({r['source']['family'] for r in cases}))
    return cases, fresh, summary


def run_games(folder, known, partner=False, v3_focal=False):
    roots = [dict(r['root'], arms=[dict(first=r['root'][key], reply=r[arm]['expert_move'], score=r[arm]['expert_score'])
                                 for key, arm in (('previous', 'previous'), ('candidate', 'nominee'))]) for r in known]
    times, rows = [], []
    cmd = [str(p) for p in (build_generation(folder), ROOT/'config/ruleset-selfplay.json',
                             FROZEN_PARENT, '--full-continuation')]
    with ExitStack() as stack:
        ref = Peer(cmd, folder)
        stack.callback(ref.close)
        ref.exchange(dict(roots=roots, v3_partner=partner, v3_focal=v3_focal), reply=False)
        for episode in range(1, 2*len(roots)+9):
            row, timings = serve_continuation(ref, folder, episode, partner, v3_focal)
            times.extend(timings)
            rows.append(row)
        if ref.exchange() != {'type': 'continuation_done'} or ref.process.wait(timeout=3):
            raise ValueError('native full continuation did not complete')
    return rows, times


def timing_stats(times):
    return dict(turns=len(times), p50_ms=1000*median(times),
                p99_ms=1000*sorted(times)[ceil(.99*len(times))-1], reply_seconds=sum(times))


def main():
    started = perf_counter()
    folder = ROOT/'build/public-full-continuation'/os.environ['JUNQI_SERIAL_KEY']
    folder.mkdir(parents=True, exist_ok=True)
    known = read(REPLY_EVIDENCE)['pairs']
    rows, times = run_games(folder, known)
    cases, fresh, counts = comparisons(known, rows)
    timing = timing_stats(times)
    write_receipt(folder/'evidence.json', dict(counts=counts, cases=cases, fresh=fresh, timing=timing,
                  seconds=round(perf_counter()-started,3), training_updates=0, cap_plies=900))
    print('FULL_CONTINUATION '+str(counts))
    print('FULL_REPLY_TIMING '+str(timing))
    supported = (counts['root_positive'] > 0 and counts['root_negative'] == 0 and
                 sum(counts['fresh_full'][k] for k in (0, 2)) > sum(counts['fresh_legacy'][k] for k in (0, 2)))
    print('JUNQI_RESEARCH '+('supported' if supported else 'inconclusive'))
    print('JUNQI_VERDICT accepted')


if __name__ == '__main__':
    main()
