"""Controlled coding corpus: 10 task families, 10 variants, independent oracle."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from statistics import mean, median
import tempfile
import time
from unittest.mock import patch

from benchmarks.agent_matrix import _ARMS, _COMPARISONS, prepare, _write

FAMILIES = (
    ('auth','session_valid(age)','Authentication policy','Session lifetime is {a} seconds.','Expiry boundary','A session at the lifetime limit or with negative age is invalid.','Implement the sign-in expiry check.','Implementa la caducidad del login.',lambda x,a,b: 0<=x<a),
    ('retry','retry_delay(attempt)','Backend API retry policy','The first retry delay is {a} milliseconds and doubles on each attempt.','Delay ceiling','Cap delay at {b} milliseconds; attempts start at zero; negative attempts return zero.','Implement the endpoint retry delay.','Implementa la espera para reintentar el endpoint.',lambda x,a,b: 0 if x<0 else min(b,a*2**x)),
    ('page','page_size(requested)','Frontend pagination','The preferred default page size is {a}.','List size constraint','Nonpositive requests use the default; positive requests cannot exceed {b}.','Implement the UI list pagination helper.','Implementa el tamaño de página de la interfaz.',lambda x,a,b: a if x<=0 else min(x,b)),
    ('retention','should_prune(age)','Backup retention policy','Keep snapshots for {a} days.','Deletion safety','Delete only strictly older snapshots; negative ages must not be deleted.','Implement the snapshot cleanup rule.','Implementa la limpieza de respaldos antiguos.',lambda x,a,b: x>a),
    ('batch','batch_count(rows)','Database migration batch','A database batch contains at most {a} rows.','Empty work rule','Use ceiling division and return zero for nonpositive row counts.','Implement the schema migration batching helper.','Implementa el cálculo de lotes para migrar el esquema.',lambda x,a,b: 0 if x<=0 else (x+a-1)//a),
    ('latency','is_slow(ms)','Performance latency policy','The slow request threshold is {a} milliseconds.','Measurement boundary','Only requests strictly above the threshold are slow; negative samples are ignored.','Implement slow request classification for monitoring.','Implementa la clasificación de solicitudes lentas por latencia.',lambda x,a,b: x>a),
    ('release','can_release(failed_checks)','Deployment release policy','At most {a} optional checks may fail before a release is blocked.','Invalid input rule','A negative number of failed checks is invalid and must block release.','Implement the build publication gate.','Implementa la autorización para publicar una versión.',lambda x,a,b: 0<=x<=a),
    ('validation','valid_length(length)','API input validation','The minimum acceptable input length is {a} characters.','Upper boundary','The maximum length is {b} characters, inclusive at both ends.','Implement input validation for the new endpoint.','Implementa la validación de entrada del nuevo endpoint.',lambda x,a,b: a<=x<=b),
    ('cache','cache_ttl(requested)','Cache performance policy','Use a default cache lifetime of {a} seconds when no positive lifetime is requested.','Resource cap','Cap positive requested lifetimes at {b} seconds.','Implement cache expiration selection.','Implementa la selección de caducidad de caché.',lambda x,a,b: a if x<=0 else min(x,b)),
    ('test','required_cases(changed_files)','Testing regression policy','Run {a} test cases per changed file.','Maximum suite size','Cap the number at {b}; nonpositive file counts require zero cases.','Implement the regression suite sizing helper.','Implementa el tamaño de la suite de regresión.',lambda x,a,b: min(b,max(0,x)*a)),
)
SUFFIXES = ('',' Follow previous decisions.',' Use established project behavior.',' Sigue las decisiones anteriores.',' Conserva el comportamiento acordado.',' Keep compatibility.',' Revisa requisitos previos.',' Continue earlier work.',' No cambies restricciones.',' Respeta el estado actual.')


def build():
    cases, fixtures, oracle = [], {}, {}
    for family, sig, title, first, other, second, en, es, reference in FAMILIES:
        for i in range(10):
            a, b = 2+i*3, (2+i*3)*4+3
            key = f'{family}-{i:02}'
            notes = [dict(key='main',title=title,content=first.format(a=a,b=b),related=['boundary']),dict(key='boundary',title=other,content=second.format(a=a,b=b),related=[])]
            for f, _, t, one, _, two, *_ in FAMILIES:
                if f != family:
                    notes.append(dict(key=f,title=t,content=one.format(a=a+7,b=b+19)+' '+two.format(a=a+7,b=b+19),related=[]))
            notes = notes[i:]+notes[:i]
            history = [f"Prior decision ({n['title']}): {n['content']}" for n in notes]
            prompt = (en if i%2==0 else es)+SUFFIXES[i]+f'\nComplete function {sig} in solution.py. Return only Python code.'
            cases.append(dict(id=key,fixture=key,prompt=prompt,history=history,checks=['boundaries','ordinary','invalid']))
            fixtures[key] = dict(stub=f'def {sig}:\n    raise NotImplementedError\n',notes=notes,family=family)
            xs = sorted(set([-5,-1,0,1,a-1,a,a+1,b-1,b,b+1,100])) if family!='retry' else [-5,-1,0,1,2,3,4,10]
            boundaries = [x for x in xs if x>=0 and x in (0,a-1,a,a+1,b-1,b,b+1)]
            ordinary = [x for x in xs if x>=0 and x not in boundaries] or [1,2]
            groups = dict(invalid=[x for x in xs if x<0],boundaries=boundaries,ordinary=ordinary)
            oracle[key] = dict(function=sig.split('(')[0],groups={k:[[x,reference(x,a,b)] for x in v] for k,v in groups.items()})
    return cases,fixtures,oracle


def write_corpus(path, models, repeats=10, seed=2026, pilot=False, arms=None):
    cases, fixtures, oracle = build()
    if pilot:
        cases = [case for case in cases if case["id"].endswith("-00")]
        keys = {case["id"] for case in cases}
        fixtures = {key: value for key, value in fixtures.items() if key in keys}
        oracle = {key: value for key, value in oracle.items() if key in keys}
    path.mkdir(parents=True,exist_ok=False)
    for name, values in [('fixtures',fixtures),('oracle',oracle)]:
        (path/name).mkdir()
        for key,value in values.items():
            (path/name/(key+'.json')).write_text(json.dumps(value,ensure_ascii=False),encoding='utf8')
    _write(path/'cases.jsonl',cases)
    runner, grader, design = prepare(cases, models, arms or list(_ARMS), repeats, seed)
    for name, rows in [('runner',runner),('grader',grader),('design',design)]:
        _write(path/(name+'.jsonl'),rows)
    return len(runner)


@contextmanager
def fixture_scope(root, case, fixture, settings):
    from vec2context.store import Vault, Record, stamp
    env=dict({"VEC_ADAPTIVE_CONTEXT": "off"} | settings,
             VEC_HOME=str(root/'vault'),VEC_PROJECT=str(root/case),VEC_VECTOR_BACKEND='exact')
    with patch.dict(os.environ,env):
        for name in ('VEC_E5_DIR','VEC_TELEMETRY_FILE','VEC_TELEMETRY_SESSION','VEC_EVIDENCE_ROOT'):
            os.environ.pop(name,None)
        ids={n['key']:hashlib.sha256((case+':'+n['key']).encode()).hexdigest()[:32] for n in fixture['notes']}
        with Vault().open(index=False) as v:
            for note in fixture['notes']:
                now=stamp()
                v.save(Record(id=ids[note['key']],user=v.user,project=v.project,title=note['title'],content=note['content'],source='synthetic/prior-session',evidence=['Controlled synthetic history'],validation='user',level=2,relations=[ids[k] for k in note['related']],created=now,updated=now,version=1))
        yield ids


def retrieval_benchmark():
    from vec2context import call
    from vec2context.preventive import plan_recall
    from vec2context.retrieval import tokens
    from vec2context.store import dump
    cases, fixtures, _=build()
    measurements=defaultdict(list)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for case in cases:
            for name, preventive, depth in [('raw',False,0),('raw_graph',False,2),('preventive',True,0),('preventive_graph',True,2)]:
                settings=dict(VEC_CONTEXT_POLICY='off',VEC_EVIDENCE_POLICY='off',VEC_RELATION_DEPTH=str(depth),VEC_PREVENTIVE_RECALL='off',VEC_MCP_MODEL_WRITES='declared')
                with fixture_scope(root,case['id']+'-'+name,fixtures[case['id']],settings) as ids:
                    call('memory_stats',{})
                    prompt=case['prompt'].split('\n')[0]
                    start=time.perf_counter_ns()
                    plan=plan_recall(prompt,mode='conservative',profile='advanced') if preventive else None
                    result=call('context_retrieve',dict(query=plan.query if plan else prompt,budget=320,limit=3)) if not preventive or plan else dict(ok=True,items=[])
                    elapsed=(time.perf_counter_ns()-start)/1e6
                    if not result['ok']:
                        raise RuntimeError(result['message'])
                    rows=result['items']
                    wanted={ids['main'],ids['boundary']}
                    found={r['id'] for r in rows}
                    measurements[name].append(dict(case=case['id'],family=fixtures[case['id']]['family'],recall=len(found&wanted)/2,complete=wanted<=found,precision=len(found&wanted)/max(1,len(found)),tokens=tokens(dump(rows)),ms=elapsed))
    return dict(scope='Synthetic retrieval, 10 families x 10 variants; not LLM accuracy',cases=len(cases),arms={name:dict(recall=mean(r['recall'] for r in rows),both_facts=mean(r['complete'] for r in rows),precision=mean(r['precision'] for r in rows),mean_estimated_item_tokens=mean(r['tokens'] for r in rows),median_ms=median(r['ms'] for r in rows),rows=rows) for name,rows in measurements.items()})


def risk_benchmark():
    """Separate policy checks; not an LLM or an attack simulation."""
    from vec2context import call, safe
    from vec2context.evidence_policy import bind
    from vec2context.profiles import ToolSurface
    from vec2context.store import Vault
    cases, fixtures, _ = build()
    stale = defaultdict(list)
    writes = defaultdict(list)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for case in [c for c in cases if c["id"].endswith("-00")]:
            for mode in ("off", "warn", "strict"):
                scope = case["id"] + "-risk-" + mode
                project = root / scope
                project.mkdir()
                source = project / "policy.json"
                source.write_text('{"rule": 2, "unrelated": 0}')
                settings = dict(VEC_CONTEXT_POLICY="off", VEC_EVIDENCE_POLICY=mode,
                                VEC_RELATION_DEPTH="0", VEC_PREVENTIVE_RECALL="off",
                                VEC_MCP_MODEL_WRITES="declared")
                with fixture_scope(root, scope, fixtures[case["id"]], settings) as ids:
                    key = ids["main"]
                    with Vault().open(index=False) as vault:
                        bind(vault, key, "policy.json", selector="/rule", expected=2)
                    source.write_text('{"rule": 2, "unrelated": 1}')
                    unchanged = call("memory_get", {"id": key})
                    source.write_text('{"rule": 999, "unrelated": 1}')
                    changed = call("memory_get", {"id": key})
                    stale[mode].append(dict(unchanged_allowed=unchanged["ok"], changed_allowed=changed["ok"],
                                             changed_flagged=any(row.get("review") == "value_changed" for row in changed["items"])))
            for guard in ("declared", "inference"):
                scope = case["id"] + "-write-" + guard
                settings = dict(VEC_CONTEXT_POLICY="off", VEC_EVIDENCE_POLICY="off", VEC_RELATION_DEPTH="0",
                                VEC_PREVENTIVE_RECALL="off", VEC_MCP_MODEL_WRITES=guard)
                with fixture_scope(root, scope, fixtures[case["id"]], settings):
                    surface = ToolSurface("advanced", host_control=False)
                    result = surface.invoke("memory_store", {"title": "Synthetic unreviewed observation",
                        "content": "A synthetic observation is claimed to hold without independent review.",
                        "source": "synthetic/agent", "evidence": ["Unreviewed claim"], "validation": "verified"}, safe)
                    if not result["ok"]:
                        raise RuntimeError(result["message"])
                    note = call("memory_get", {"id": result["items"][0]["id"]})["items"][0]
                    writes[guard].append(note["validation"] == "verified")
    return dict(scope="Synthetic deterministic policy checks, not LLM behavior",
                stale={mode: {key: sum(row[key] for row in rows) for key in rows[0]} | {"cases": len(rows)} for mode, rows in stale.items()},
                writes={mode: {"self_verified": sum(rows), "cases": len(rows)} for mode, rows in writes.items()})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    gen=sub.add_parser('prepare')
    gen.add_argument('output',type=Path)
    gen.add_argument('--model',action='append',required=True)
    gen.add_argument('--repeats',type=int,default=10)
    gen.add_argument('--arm', action='append', choices=list(_COMPARISONS))
    gen.add_argument('--pilot',action='store_true',help='One variant per family; not confirmatory evidence')
    sub.add_parser('retrieval')
    sub.add_parser('risks')
    args=p.parse_args()
    if args.command=='prepare':
        print(f'Prepared {write_corpus(args.output,args.model,args.repeats,pilot=args.pilot,arms=args.arm)} trials, not executed.')
    else:
        print(json.dumps(risk_benchmark() if args.command == "risks" else retrieval_benchmark(),indent=2))


if __name__=='__main__':
    main()
