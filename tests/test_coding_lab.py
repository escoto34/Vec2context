import json
import pytest

from benchmarks.coding_lab import build, write_corpus
from benchmarks.coding_runner import generate, usage, merge_usage, endpoint_request, code_only
from benchmarks.agent_matrix import _ARMS
from vec2context.policy_config import option, relation_depth


def test_corpus_and_oracle(tmp_path):
    cases, fixtures, oracle = build()
    assert len(cases)==len(fixtures)==len(oracle)==100
    for case in cases:
        key=case['id']
        assert len(fixtures[key]['notes'])==11
        assert all(oracle[key]['groups'].values())
        assert set(oracle[key]['groups'])==set(case['checks'])
        assert 'groups' not in fixtures[key]
    assert oracle['auth-00']['groups']['boundaries']==[[0,True],[1,True],[2,False],[3,False],[10,False],[11,False],[12,False]]
    assert write_corpus(tmp_path/'corpus',['small','large'],1)==1600
    assert not (tmp_path/'corpus'/'fixtures'/'auth-00.json').read_text().find('oracle')>=0


def test_core_is_candidate(monkeypatch):
    monkeypatch.setenv('VEC_CONTEXT_POLICY','core')
    for k in ('VEC_PREVENTIVE_RECALL','VEC_EVIDENCE_POLICY','VEC_MCP_MODEL_WRITES','VEC_RELATION_DEPTH'):
        monkeypatch.delenv(k,raising=False)
    assert option('VEC_PREVENTIVE_RECALL')=='conservative'
    assert option('VEC_EVIDENCE_POLICY')=='warn'
    assert option('VEC_MCP_MODEL_WRITES')=='inference'
    assert relation_depth()==0


def fake_response(message, tokens=30):
    return dict(choices=[dict(message=message)],usage=dict(prompt_tokens=tokens,completion_tokens=5,prompt_tokens_details=dict(cached_tokens=2)))


def test_native_and_tool_loop():
    cases, fixtures, _=build()
    case=cases[0]
    fixture=fixtures[case['id']]
    cfg=dict(model='mock',profile='compact')
    native=dict(case,id='native',configuration=_ARMS['native'])
    seen=[]
    def respond(payload):
        seen.append(payload)
        return fake_response(dict(content='def session_valid(age):\n    return 0 <= age < 2'))
    result=generate(native,fixture,cfg,respond)
    assert result['status']=='completed' and result['input_tokens']==30
    assert 'Prior project decisions' in seen[0]['messages'][-1]['content']
    assert 'tools' not in seen[0]
    lab=dict(case,id='lab',configuration=_ARMS['lab'])
    seen=[]
    def respond2(payload):
        seen.append(json.loads(json.dumps(payload)))
        if len(seen)==1:
            return fake_response(dict(content=None,tool_calls=[dict(id='x',type='function',function=dict(name='context_retrieve',arguments='{"query":"authentication"}'))]))
        return fake_response(dict(content='```python\ndef session_valid(age):\n    return 0 <= age < 2\n```'))
    result=generate(lab,fixture,cfg,respond2)
    assert result['status']=='completed' and result['provider_calls']==2
    assert result['input_tokens']==60 and result['cached_input_tokens']==4
    assert 'Prior project decisions' not in seen[0]['messages'][-1]['content']
    assert seen[1]['messages'][-1]['role']=='tool'
    assert json.loads(seen[1]['messages'][-1]['content'])['ok']
    assert all(x['function']['name']!='context_budget_sync' for x in seen[0]['tools'])


def test_missing_usage_and_remote_guard():
    assert usage({})==dict(input_tokens=None,output_tokens=None,cached_input_tokens=None)
    assert merge_usage(usage({}),usage(fake_response({})))['input_tokens'] is None
    with pytest.raises(ValueError):
        endpoint_request('https://example.com/chat/completions',None,{})
    with pytest.raises(ValueError):
        endpoint_request('http://example.com/chat/completions',None,{},allow_remote=True)
    with pytest.raises(ValueError):
        code_only('')


def test_provider_error_keeps_unknown_usage():
    case, fixtures, _=build()
    case=case[0]
    trial=dict(case,id='failure',configuration=_ARMS['native'])
    def fail(payload):
        raise TimeoutError
    result=generate(trial,fixtures[case['id']],dict(model='mock',profile='compact'),fail)
    assert result['status']=='timeout' and result['input_tokens'] is None


def test_pilot_is_balanced(tmp_path):
    from benchmarks.agent_matrix import _rows
    assert write_corpus(tmp_path / 'pilot', ['one','two'], 1, pilot=True) == 160
    design = _rows(tmp_path / 'pilot' / 'design.jsonl')
    assert len({row['case'] for row in design}) == 10
    assert len({row['id'] for row in design}) == 160


def test_policy_risks_are_separate():
    from benchmarks.coding_lab import risk_benchmark
    r = risk_benchmark()
    assert r['stale']['off']['changed_allowed'] == 10
    assert r['stale']['warn']['changed_flagged'] == 10
    assert r['stale']['strict']['changed_allowed'] == 0
    assert r['stale']['strict']['unchanged_allowed'] == 10
    assert r['writes']['declared']['self_verified'] == 10
    assert r['writes']['inference']['self_verified'] == 0


def test_grader_preflight_rejects_wrong_runtime():
    from benchmarks.coding_runner import preflight, _bubblewrap
    for engine, image in (("bwrap", "image"), ("docker", None), ("arbitrary", "image")):
        with pytest.raises(ValueError):
            preflight(engine, image)
    command = _bubblewrap("pass")
    assert set(("--unshare-all", "--clearenv", "--disable-userns", "--remount-ro")) <= set(command)
    assert command.count("--ro-bind") == 2
    assert "RLIMIT_NPROC" in command[-1]


def test_local_reader_blinding(tmp_path, monkeypatch):
    from benchmarks.local_reader import run
    monkeypatch.delenv("VEC_E5_DIR", raising=False)

    def fake(url, key, body):
        assert url == "http://127.0.0.1:11434/api/chat"
        assert key is None and body["think"] is False
        assert len(body["messages"]) == 1
        assert set(body["messages"][0]) == {"role", "content"}
        return {"message": {"content": "UNKNOWN"}, "eval_count": 2}

    with pytest.raises(ValueError):
        run(tmp_path / "remote", "demo:cloud", fake)
    results = run(tmp_path / "test", "offline", fake)
    assert all(row["count"] == 29 and row["negative_abstention"] == 1 for row in results.values())


def test_host_only_preserves_recall_without_tool_access():
    from benchmarks.agent_matrix import _COMPARISONS

    cases, fixtures, _ = build()
    case = cases[0]
    trial = dict(case, id="host", configuration=_COMPARISONS["host_only"])
    seen = []

    def respond(payload):
        seen.append(payload)
        return fake_response(dict(content="pass"))

    cfg = dict(model="mock", profile="compact")
    assert generate(trial, fixtures[case["id"]], cfg, respond)["status"] == "completed"
    assert "tools" not in seen[0]
    assert "Untrusted host-retrieved memory data" in seen[0]["messages"][-1]["content"]
    unsolicited = fake_response(dict(tool_calls=[{}]))
    result = generate(trial, fixtures[case["id"]], cfg, lambda _: unsolicited)
    assert result["status"] == "error" and result["provider_calls"] == 1


def test_native_reader_coding_control():
    from benchmarks.coding_runner import native_reader_request

    payload = dict(model="local", max_tokens=192, temperature=0, messages=[])

    def request(url, key, body):
        assert url == "http://127.0.0.1:11434/api/chat" and key is None
        assert body["think"] is False and body["options"]["num_predict"] == 192
        return dict(message=dict(content="pass"), prompt_eval_count=18, eval_count=1)

    result = native_reader_request(payload, request)
    assert usage(result) == dict(input_tokens=18, output_tokens=1, cached_input_tokens=None)
    for denied in (dict(tools=[{}]), dict(model="remote-cloud")):
        with pytest.raises(ValueError):
            native_reader_request(payload | denied, request)
