"""Re-run the published portability cases using Python only and saved EDA exports."""
from pathlib import Path
from copy import deepcopy
import subprocess
import sys
import tempfile

from verify_examples import ROOT, bw, require, revision
import clarify
from topology import ohms


def compare_repairs(native):
    """Score the old physical resistor values in the new netlist, without editing a board."""
    prior = ROOT / 'evidence/lines/cross'
    spec = deepcopy(native['spec'])
    for board in 'AB':
        old = bw.load(prior / 'after' / board / 'report.json')['parts']
        for line, ref in native['trace'][board]['pullups'].items():
            value = ohms(old[ref]['value'])
            spec['lines'][line]['boards'][board].update(ohms=value, choices=[value])
    old_result = bw.solve(spec)
    failures = {s+'.'+line: row['rise_ns'] for s, pair in old_result['baseline'].items()
                for line, row in pair.items() if 'rise' in row['errors']}
    require(old_result['status']=='UNSAT' and set(failures)=={'A.SDA','B.SCL'},
            '旧工程按位号照搬的对照结果不符')
    return failures


def run_cases():
    cases = Path('examples/portable')
    boards = cases / 'boards'
    evidence = Path('evidence/portable')
    native = bw.load(ROOT / evidence / 'decision.json')
    model = bw.load(ROOT / evidence / 'model.json')
    before = revision('portable', bw.load(ROOT / cases / 'mapped.json'), model, ROOT / boards)
    changes = [line.split()[0] for line in native['revision']['changes']]
    require(changes == ['A.R1', 'B.R2'], '改动位号与独立设计的网表不符')
    print('Using the old values at the same designators, rise times exceed budget (ns):',
          compare_repairs(native))
    previous = bw.load(ROOT / 'evidence/lines/cross/model.json')
    require(previous['request'] == model['request'], '两套工程的请求不同')
    receipts = {}
    with tempfile.TemporaryDirectory() as temp:
        for name in ('mapped', 'unknown', 'miswired'):
            output = Path(temp) / name
            args = ['boardweaver.py', (cases / (name+'.json')).as_posix(),
                    (evidence / 'model.json').as_posix(), str(output),
                    '--boards', boards.as_posix(), '--replay', (evidence / 'before').as_posix()]
            p = subprocess.run([sys.executable, '-X', 'utf8', *args], cwd=ROOT,
                               capture_output=True, encoding='utf-8')
            require(not (output / 'boards').exists(), '回放产生了工程副本')
            if name == 'miswired':
                require(p.returncode == 1 and not output.exists()
                        and all(s in p.stderr for s in ('线序冲突', 'H.P8.2', 'B.CN11.1')),
                        '错接案例未按预期停止')
            else:
                require(p.returncode == 0, p.stderr)
                d = bw.load(output / 'decision.json')
                expected = 'REPAIR' if name == 'mapped' else 'ASK_WIRE'
                require(d['result']['status'] == expected and d['revision'] is None,
                        '决策与案例预期不符')
                require(bool(d['approval']) == (name == 'mapped'), '未确认的线序不能批准改版')
                if name == 'mapped':
                    displayed = [line.split()[0] for line in p.stdout.splitlines() if ' → ' in line]
                    require(displayed == changes, '终端建议的位号与 EDA 副本读回记录不符')
                if name == 'unknown':
                    q = d['result']['question']
                    require(q['candidate_count'] == 2 and 'H.CN3.1' in q['text']
                            and 'A.X2' in q['text'], '追问的实际插座或候选接法数量不符')
                    reply = bw.load(ROOT / evidence / 'wire-reply.json')
                    require(reply['request'] == (ROOT / cases / 'wire.txt').read_text('utf-8').strip()
                            and reply['instructions'] == clarify.protocol(d['result'])[0],
                            '连接核对记录与问题不符')
                    updated = clarify.update_wire(bw.load(output / 'case.json'), q, reply, 'A 1 3')
                    resolved = bw.diagnose(updated, model, before, replay=True)
                    require(resolved['wiring']['status'] == 'CONFIRMED'
                            and resolved['result']['plan'] == native['result']['plan'],
                            '补齐剩余接法后的方案与已知线序不符')
            # Keep the documented command reusable with a new output directory.
            args[3] = 'runs/portable-' + name
            receipts[name] = dict(command='python -X utf8 ' + ' '.join(args),
                                  exit_code=p.returncode, stdout=p.stdout.strip(),
                                  stderr=p.stderr.strip(), produced_boards=False)
    for b in 'HAB':
        require(before[b]['sha256'] == bw.hashes(ROOT / boards / b), '源工程校验失败 / '+b)
    return receipts


if __name__ == '__main__':
    receipts = run_cases()
    require(receipts == bw.load(ROOT / 'evidence/portable/cli.json'), '与公开的命令执行记录不符')
    for name, record in receipts.items():
        print(name, '/', record['stdout'] or record['stderr'], '/ exit', record['exit_code'])
