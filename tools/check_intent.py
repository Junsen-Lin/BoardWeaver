"""Check Chinese task extraction before human approval. Only --model invokes Codex."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import model


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('cases',type=Path)
    p.add_argument('records',type=Path)
    p.add_argument('--model')
    p.add_argument('--resume',action='store_true',help='reuse validated records after interruption')
    a = p.parse_args()
    if a.model:
        a.records.mkdir(parents=True,exist_ok=a.resume)
    cases = json.loads(a.cases.read_bytes())
    raw_ok = checked_ok = 0
    for i,case in enumerate(cases,1):
        path = a.records/(str(i)+'.json')
        if a.model and not path.exists():
            try:
                rec = model.extract(case['request'],a.model,model.LINE_INSTRUCTION,model.line_schema)
            except RuntimeError as exc:
                print(f'{i} / {exc} 加 --resume 可继续，已完成的样本不重跑。', file=sys.stderr)
                return 2
            with path.open('xb') as f:
                f.write(json.dumps(rec,ensure_ascii=False,indent=2).encode())
        rec = json.loads(path.read_bytes())
        if a.model and rec['model']!=a.model:
            raise ValueError('模型标识不一致')
        if rec['request']!=case['request'] or rec['instructions']!=model.LINE_INSTRUCTION:
            raise ValueError('记录、提示词和样本不一致')
        reply = json.loads(rec['raw'])
        raw = None if reply['unresolved'] else model.canonical(reply['task'])
        expected = model.canonical(case['expected']) if case['expected'] else None
        try:
            checked = model.validate(case['request'],reply)
        except ValueError as exc:
            checked = None
            print(i,exc)
        raw_ok += raw==expected
        checked_ok += checked==expected
        print(i,'raw',raw==expected,'validated',checked==expected,flush=True)
    print(len(cases),'cases / raw matches',raw_ok,'/ validated matches',checked_ok)
    return int(checked_ok!=len(cases))


if __name__=='__main__':
    sys.exit(main())
