"""Replace one enemy reply with a frozen arena player, then resume the native table."""
from contextlib import ExitStack
import os
import sys
from time import perf_counter

from arena_runner import Peer, check_reply, seat_init_packets, validate_development_card
from serial_arena_development_turn import ints
from serial_public_policy_generation import FROZEN_PARENT, build_generation
from serial_worker import ROOT, read, write_receipt


COVERAGE = (ROOT/"build/public-policy-generation"
            /"audit-public-teacher-counterplay-support-98b02b40d968eb6932e1/evidence.json")
PLAYER = ROOT/"build/private/grandmaster_v3.py"


def frozen_v3(folder):
    player_code = ("import runpy,sys; src=runpy.run_path(sys.argv[1]); "
                   "src['run'](sys.stdin,sys.stdout,use_clock=False)")
    return Peer([sys.executable, '-I', '-B', '-c', player_code, str(PLAYER)], folder)


def validate_teacher_turn(turn, episode, seat, cursor):
    if turn['type'] != 'turn' or turn['episode'] != episode or turn['actor'] != seat:
        raise ValueError("unexpected or cross-seat reply input")
    card = {key: value for key, value in turn.items() if key != 'type'}
    validate_development_card(dict(card, events=[]), 'dev', seat)
    event_fields = [(0, 3), (0, 128), (0, 128), (0, 3), (0, 15), (0, 15), (0, 15)]
    if len(turn['events']) != turn['ply']-cursor or any(
            not ints(event, [(i, i), *event_fields])
            for i, event in enumerate(turn['events'], cursor+1)):
        raise ValueError("reply history cursor mismatch")


def audited_reply(referee, folder, episode):
    init = referee.exchange()
    turn = referee.exchange()
    seat = turn['actor']
    if init['type'] != 'init' or init['episode'] != episode or init.get('own_openings'):
        raise ValueError("reply probe does not have a v1 public init")
    packet = seat_init_packets(init, (1, 1, 1, 1), 1000)[seat]
    with ExitStack() as stack:
        expert = frozen_v3(folder)
        stack.callback(expert.close)
        expert.exchange(packet, reply=False)
        cursor = 0
        cost = 0.0
        while True:
            validate_teacher_turn(turn, episode, seat, cursor)
            cursor = turn['ply']
            before = perf_counter()
            move = check_reply(expert.exchange(turn, timeout=5), turn)
            cost += perf_counter()-before
            next_card = referee.exchange()
            if next_card['type'] == 'choose':
                if next_card['actor'] != seat or next_card['ply'] != cursor:
                    raise ValueError("reply requested at the wrong event cursor")
                expert.exchange(dict(type='match_end', version=1, episode=episode, seat=seat,
                                     ply=cursor, events=[]), reply=False)
                if expert.process.wait(timeout=3) != 0:
                    raise ValueError("reply player failed to close cleanly")
                referee.exchange(dict(move=move), reply=False)
                return cost
            turn = next_card


def run_table(exe, folder, rows):
    roots = [dict(family=r['family'], desk=r['desk'], seat=r['seat'], ply=r['ply'],
                 previous=[r['previous_from'], r['previous_to']],
                 candidate=[r['nominee_from'], r['nominee_to']]) for r in rows]
    output = []
    with ExitStack() as stack:
        ref = Peer([str(p) for p in (exe, ROOT/'config/ruleset-selfplay.json', FROZEN_PARENT, '--reply-audit')], folder)
        stack.callback(ref.close)
        ref.exchange(dict(roots=roots), reply=False)
        for index, row in enumerate(rows):
            pair = []
            for arm in ('previous', 'nominee'):
                episode = 2*index+len(pair)+1
                probe = ref.exchange(timeout=10)
                if probe['type'] != 'teacher_probe' or probe['episode'] != episode or probe['active'] not in (0, 1):
                    raise ValueError("native reply protocol is not aligned")
                cost = audited_reply(ref, folder, episode) if probe['active'] else 0.
                data = ref.exchange(timeout=10)
                if (data['type'] != 'teacher_result' or data['episode'] != episode or
                        data['legacy_score'] != row[f'{arm}_score'] or not 0 <= data['known'] <= data['exact']):
                    raise ValueError("frozen reply result did not reproduce the earlier arm")
                data.update(seconds=round(cost, 6), active=probe['active'])
                pair.append(data)
            output.append(dict(root=roots[index], previous=pair[0], nominee=pair[1]))
        if ref.exchange() != {'type': 'teacher_done'} or ref.process.wait(timeout=3):
            raise ValueError("missing native reply completion")
    return output


def main():
    started = perf_counter()
    folder = ROOT/'build/public-policy-generation'/os.environ['JUNQI_SERIAL_KEY']
    folder.mkdir(parents=True, exist_ok=True)
    rows = [r for r in read(COVERAGE)['roots'] if r['nominee_from'] >= 0]
    pairs = run_table(build_generation(folder), folder, rows)
    arms = [p[arm] for p in pairs for arm in ('previous', 'nominee')]
    natural = [(p['previous']['expert_score'], p['nominee']['expert_score']) for p in pairs
               if min(p['previous']['expert_score'], p['nominee']['expert_score']) >= 0]
    summary = dict(roots=len(pairs), active=sum(a['active'] for a in arms),
                   changed=sum(a['changed'] for a in arms), offered=sum(a['exact'] > 0 for a in arms),
                   visible=sum(a['known'] > 0 for a in arms),
                   legacy_took=sum(a['legacy_took'] for a in arms), expert_took=sum(a['expert_took'] for a in arms),
                   natural=len(natural), improved=sum(b > a for a, b in natural), declined=sum(b < a for a, b in natural))
    write_receipt(folder/'evidence.json', dict(counts=summary, pairs=pairs, training_updates=0,
                  seconds=round(perf_counter()-started, 3)))
    print('FIRST_REPLY '+str(summary))
    detected = summary['expert_took'] > summary['legacy_took']
    print('JUNQI_RESEARCH '+('supported' if detected else 'inconclusive'))
    print('JUNQI_VERDICT accepted')


if __name__ == '__main__':
    main()
