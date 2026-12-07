"""User-visible results from the same CLI used by the interactive assistant."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import boardweaver as bw
import report


ROOT = Path(__file__).resolve().parents[1]


class TerminalTests(unittest.TestCase):
    def test_interactive_replay_prints_mapped_plan_once(self):
        setup = (
            "import runpy\nfrom pathlib import Path\nfrom unittest.mock import patch\n"
            "from boardweaver import load\n"
            "with patch('model.extract', return_value=load(Path('evidence/portable/model.json'))):\n"
            "    runpy.run_module('assistant', run_name='__main__')"
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'chat'
            run = subprocess.run([sys.executable, '-X', 'utf8', '-c', setup,
                                  'examples/portable/mapped.json', str(out), '--model', 'fixture',
                                  '--boards', 'examples/portable/boards', '--replay', 'evidence/portable/before'],
                                 cwd=ROOT, input='yes\n\nyes\n', capture_output=True, encoding='utf-8')
            self.assertEqual(run.returncode, 0, run.stderr)
            data = bw.load(out/'step0/decision.json')
            for text in ('REPAIR 建议方案，最少改动 2 个位号',
                         'A.R1 (SCL)　3.3 kΩ → 22 kΩ', 'B.R2 (SDA)　3.3 kΩ → 22 kΩ',
                         '最差裕量 6.31%（按电容上界计算，H+A+B SDA、H+A+B SCL）',
                         '方案摘要 '+data['approval']):
                self.assertEqual(run.stdout.count(text), 1, text)
            self.assertIsNone(data['revision'])
            self.assertFalse((out/'step0/boards').exists())

    def test_paired_dnp_and_jumper(self):
        case = bw.load(ROOT/'examples/cases/combined.json')
        case['facts']['dnp'] = ['A']
        before = bw.read_boards(ROOT/'examples/boards', None, ROOT/'evidence/combined/before')
        data = bw.diagnose(case, bw.load(ROOT/'evidence/model/combined.json'), before, replay=True)
        text = report.terminal_summary(data)
        self.assertIn('最少改动 5 个位号', text)
        self.assertEqual(text.count(' → '), 5)
        for expected in ('A.R1 (SDA)　未装 (DNP) → 5.6 kΩ', 'A.R2 (SCL)　未装 (DNP) → 5.6 kΩ',
                         'B.JP1 (跳帽)　1–2 (0x48) → 2–3 (0x49)', '最差裕量 5.30%'):
            self.assertIn(expected, text)

    def test_pass_and_pending_outcomes(self):
        before = bw.read_boards(ROOT/'examples/boards', None, ROOT/'evidence/combined/before')
        for case, status in [('single','PASS'), ('unknown','ASK'), ('infeasible','UNSAT')]:
            with self.subTest(status=status):
                data = bw.diagnose(bw.load(ROOT/'examples/cases'/(case+'.json')),
                                   bw.load(ROOT/'evidence/model'/(case+'.json')), before, replay=True)
                text = report.terminal_summary(data)
                self.assertTrue(text.startswith(status+' '), text)
                if status == 'PASS':
                    self.assertIn('最少改动 0 个位号', text)
                    self.assertIn('最差裕量', text)
                else:
                    source = 'question' if status == 'ASK' else 'constraints'
                    self.assertEqual(text, status+' '+data['result'][source]['text'])
                self.assertNotIn('建议方案', text)
