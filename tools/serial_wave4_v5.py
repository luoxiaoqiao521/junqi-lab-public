"""Wave 4 functional evidence followed by pre-locked arena tables."""
import os
from shutil import copyfile
import subprocess
import sys
from time import perf_counter

from serial_compact_public_value import FROZEN
from serial_worker import ROOT, read, write_receipt
from task_scope import load_task
from wave4_arena_runtime import (WORK, PROTO, PROFILES, SCRIPTS, FROZEN_V3, FROZEN_RACE,
                                 build, match, generate, fingerprint)
from wave4_kernels_audit import (edge_parity, gcc_selftest, hidden_invariance, live_frames, parity,
                                protocol_snippets, public_invariance, trusted_frames, whole_zero, zero_audit)
from wave4_tactics_audit import ablation_frames, four_omissions
from arena_runner import seat_init_packets
from wave4_scorecard import analyze, mirror_loss_examples

CANDIDATES=('graft','independent')
COMPETITORS=('v3','race')
PARTNERS=('v3','flag-route','heuristic-3')


def assets():
    return dict(players={name:fingerprint(path) for name,path in SCRIPTS.items()},
                rules={name:fingerprint(path) for name,path in PROFILES.items()})


def roster_for(name,seat,partner):
    players=['v3']*4
    players[seat],players[seat^2]=name,partner
    return players


def gate(folder,opening):
    engine=build(folder)
    inputs=assets()
    assert inputs['players']['v3']==FROZEN_V3 and inputs['players']['race']==FROZEN_RACE
    generated=generate(engine,folder/'generated')
    subprocess.run([sys.executable,'-B',ROOT/'public_sdk/check.py'],check=True,timeout=8)
    init,_=trusted_frames(engine,opening,'dark',0)
    result=dict(assets=inputs,native_parity=parity(engine,opening),edge_parity=edge_parity(engine,opening),
                gcc_forced_edges=gcc_selftest(),protocol_turns=protocol_snippets(engine,folder,opening),
                hidden_swaps=hidden_invariance(engine,folder,generated),
                private_to_ally=public_invariance(engine,opening),
                omission_triggers=four_omissions(seat_init_packets(init,PROTO,1000)[0]),
                zero=zero_audit(engine,folder,opening),latency=live_frames(engine,opening))
    result['pilot']={}
    for i,profile in enumerate(PROFILES):
        for candidate in CANDIDATES:
            row=match(engine,folder,opening,profile,i,i+1,[candidate,'v3',candidate,'race'])
            result['pilot'][profile+'/'+candidate]=row
    write_receipt(folder/'gate.json',result)
    if any(x['counts'].get('clock_fallback',0) or x['counts'].get('inconsistent_evidence',0)
           for x in result['latency'].values()):
        raise ValueError('kernel frame coverage or budget did not pass')
    if any(r['result']['kind']=='technical' for r in result['pilot'].values()):
        raise ValueError('pilot recorded a technical fault')


def manifest(folder,source):
    if source=='dev':
        return [(row['table'],row['group'],FROZEN/'dev'/f'{row["table"]:02d}.txt')
                for row in read(FROZEN/'dev-list.json')]
    if source=='new':
        return [(i,i,folder/'generated'/f'{i:02d}.txt') for i in range(9)]
    raise ValueError('unknown layout cohort')


def manifest_lock(folder):
    rows={source:[dict(table=t,group=g,sha256=fingerprint(p)) for t,g,p in manifest(folder,source)]
          for source in ('dev','new')}
    if any(row['sha256'] in {r['sha256'] for r in rows['dev']} for row in rows['new']):
        raise ValueError('generated layout exactly repeated a development opening')
    write_receipt(folder/'layouts-lock.json',rows)


def run_layout(folder,profile,source,entry):
    table,group,path=entry
    functions=[]
    engine=folder/'wave4.exe'
    for seat in range(4):
        # Balance the three partner profiles across four positions and nine boards.
        partner=PARTNERS[(table+seat)%len(PARTNERS)]
        game_id=1+table*4+seat
        arms={name:match(engine,folder,path,profile,table%4,game_id,roster_for(name,seat,partner))
              for name in ('v3',*CANDIDATES)}
        functions.append(dict(table=table,group=group,seat=seat,context=partner,matches=arms))
    mirrors=[]
    for old in COMPETITORS:
        for new in CANDIDATES:
            legs=[match(engine,folder,path,profile,table%4,1+table*4,
                        [new if seat%2==team else old for seat in range(4)]) for team in range(2)]
            mirrors.append(dict(table=table,group=group,name=new,context=old,legs=legs))
    return dict(source=source,profile=profile,single=functions,mirrors=mirrors)


def paired_stage(folder,profile,source,first,last):
    if assets()!=read(folder/'gate.json')['assets']:
        raise ValueError('a contestant or rules changed after the functional gate')
    locked=read(folder/'layouts-lock.json')[source]
    records=manifest(folder,source)
    if [dict(table=t,group=g,sha256=fingerprint(p)) for t,g,p in records]!=locked:
        raise ValueError('opening changed after preregistration')
    for entry in records[first:last]:
        path=folder/f'{profile}-{source}-{entry[0]:02d}.json'
        if path.exists():
            raise ValueError('would overwrite completed layout')
        write_receipt(path,run_layout(folder,profile,source,entry))


def complete(folder):
    results={}
    examples={}
    milliseconds=0.
    for profile in PROFILES:
        for source in ('dev','new'):
            cases=[read(folder/f'{profile}-{source}-{row[0]:02d}.json') for row in manifest(folder,source)]
            single=[r for c in cases for r in c['single']]
            mirrors=[r for c in cases for r in c['mirrors']]
            if len(single)!=36 or len(mirrors)!=36:
                raise ValueError('arena panel differs from the declared experiment')
            results[profile+'/'+source]=analyze(single,mirrors)
            examples[profile+'/'+source]=mirror_loss_examples(mirrors)
            milliseconds+=sum(g['total_seconds'] for r in single for g in r['matches'].values())
            milliseconds+=sum(g['total_seconds'] for r in mirrors for g in r['legs'])
    short=[]
    for contestant in CANDIDATES:
        relevant=[results[profile+'/new']['mirrors'][contestant+'/v3'] for profile in PROFILES]
        if all(r['ci'] and r['ci'][0]>0 and r['natural_pairs']>=.9*r['pairs'] for r in relevant):
            short.append(contestant)
    faults=sum(r['completion'].get('technical',0) for r in results.values())
    decision='supported' if short and not faults else 'inconclusive'
    write_receipt(folder/'evidence.json',dict(assets=assets(),profiles=results,arena_seconds=milliseconds,
                                             decision=decision,qualified=short,technical=faults))
    write_receipt(folder/'loss-clusters.json',dict(counts={p:r['losses'] for p,r in results.items()},
                                                  mirror_examples=examples))
    return decision


def isolated_check(folder, label):
    target=folder/label
    if target.exists():
        raise ValueError('would overwrite a regression snapshot')
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    subprocess.run(['git','clone','--quiet','--shared','--no-checkout',ROOT,target],cwd=ROOT,timeout=30,check=True)
    subprocess.run(['git','checkout','--quiet','--detach',revision],cwd=target,timeout=30,check=True)
    scope=load_task(target)['local_untracked_manifest']
    source=ROOT/scope['path']
    if fingerprint(source)!=scope['sha256']:
        raise ValueError('scope manifest differs from the frozen ticket')
    dest=target/scope['path']
    dest.parent.mkdir(parents=True,exist_ok=True)
    copyfile(source,dest)
    subprocess.run([sys.executable,'-B',target/'tools/check_scope.py'],cwd=target,timeout=10,check=True)
    log=folder/(label+'.log')
    shell=os.environ.get('JUNQI_PWSH','pwsh')
    with log.open('xb') as stream:
        subprocess.run([shell,'-NoProfile','-File',target/'tools/check.ps1'],cwd=target,
                       stdout=stream,stderr=subprocess.STDOUT,timeout=270,check=True)
    last=[row for row in log.read_text(encoding='utf-8',errors='replace').splitlines()
          if row.startswith('CHECK PASS ')]
    if len(last)!=1:
        raise ValueError('isolated check did not write its success receipt')
    write_receipt(folder/(label+'.json'),dict(revision=revision,check=last[0]))


def gate_path(contract):
    found=[ROOT/name for name in contract['inputs'] if name.startswith('build/wave4/') and name.endswith('/gate.json')]
    if len(found)!=1:
        raise ValueError('current arena contract must bind the verified gate')
    return found[0].parent


def next_stage(contract,key):
    ticket=contract['ticket']
    if ticket.startswith('wave4-v5-gate'):
        folder=WORK/key
        folder.mkdir(parents=True,exist_ok=True)
        if not (folder/'gate.json').exists():
            gate(folder,manifest(folder,'dev')[0][2])
            manifest_lock(folder)
            return folder,'static-gate','supported'
        opening=manifest(folder,'dev')[0][2]
        probes=ablation_frames(folder/'wave4.exe',opening)
        write_receipt(folder/'ablation.json',probes)
        if any(not all(r[key] for key in r if key!='common_roots') for r in probes.values()):
            raise ValueError('an independent switch was silent on a locked protocol')
        return folder,'ablation-gate','supported'
    folder=gate_path(contract)
    if ticket=='wave4-v5-scorecard':
        if not (folder/'evidence.json').exists():
            return folder,'scorecard',complete(folder)
        isolated_check(folder,'regression')
        return folder,'isolated-regression','supported'
    if ticket=='wave4-v5-regression-recheck':
        isolated_check(folder,'regression-recheck')
        return folder,'isolated-regression-recheck','supported'
    profile,source=ticket.removeprefix('wave4-v5-').split('-')
    if (profile,source)==('dark','dev') and not (folder/'zero-whole-games.json').exists():
        opening=manifest(folder,'dev')[0][2]
        report=whole_zero(folder/'wave4.exe',folder,opening)
        write_receipt(folder/'zero-whole-games.json',report)
        return folder,'zero-whole-games','supported'
    first=next(i for i,r in enumerate(manifest(folder,source))
               if not (folder/f'{profile}-{source}-{r[0]:02d}.json').is_file())
    if first%3:
        raise ValueError('arena shard incomplete; preserve receipts and investigate')
    paired_stage(folder,profile,source,first,first+3)
    return folder,f'{profile}/{source}/{first}', 'inconclusive'


def main():
    start=perf_counter()
    folder,phase,conclusion=next_stage(read(ROOT/'ops/serial.json'),os.environ['JUNQI_SERIAL_KEY'])
    print(f'WAVE4 {phase} {perf_counter()-start:.2f}s {folder}')
    print('JUNQI_RESEARCH '+conclusion)
    print('JUNQI_VERDICT accepted')


if __name__=='__main__':
    main()
