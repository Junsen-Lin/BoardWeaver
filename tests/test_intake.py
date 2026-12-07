import io
import json
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import intake


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/'examples/portable'
EVIDENCE = ROOT/'evidence/portable'


class IntakeTests(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = intake.main([str(a) for a in args])
        return code, out.getvalue()

    def check(self, path):
        return self.run_cli('check', path, '--record', EVIDENCE/'model.json',
                            '--boards', EXAMPLE/'boards', '--replay', EVIDENCE/'before')

    def test_template_copies_only_request_and_refuses_overwrite(self):
        with TemporaryDirectory() as folder:
            dest = Path(folder)/'case.json'
            self.assertEqual(self.run_cli('init', dest, '--request-record', EVIDENCE/'model.json')[0], 0)
            original = dest.read_bytes()
            case = json.loads(original)
            self.assertEqual(case['request'], json.loads((EVIDENCE/'model.json').read_bytes())['request'])
            self.assertTrue(all(v is None for v in case['approved'].values()))
            self.assertIsNone(case['facts']['bijective'])
            self.assertIsNone(case['facts']['vmax'])
            self.assertEqual(self.run_cli('init', dest)[0], 2)
            self.assertEqual(dest.read_bytes(), original)
            code, text = self.check(dest)
            self.assertEqual(code, 2)
            for field in ('approved.refs', 'facts.vmax', 'facts.roles.A.connector', 'facts.cap_pf.A.SDA[0]'):
                self.assertIn(field, text)

    def test_repair_and_exact_pin_question(self):
        for name, expected in [('mapped', ('REPAIR', '2 个位号')),
                               ('unknown', ('ASK_WIRE', 'H.CN3.1', 'A.X2'))]:
            with self.subTest(name=name):
                path = EXAMPLE/(name+'.json')
                original = path.read_bytes()
                code, text = self.check(path)
                self.assertEqual(code, 0, text)
                for value in expected:
                    self.assertIn(value, text)
                self.assertEqual(path.read_bytes(), original)

    def test_refuses_invalid_facts_and_unconfirmed_wire_evidence(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'case.json'
            for field, value, message in [('bijective', False, 'BLOCKED'),
                                          ('bijective', {'A':True, 'B':True}, '整单的 JSON 布尔值'),
                                          ('straps', {'A': '1'}, 'facts.straps.A'),
                                          ('budget_ma', '3', 'facts.budget_ma'), ('vmax', None, 'facts.vmax'),
                                          ('cap_pf', {'A':{'SCL':[230,200]}}, 'facts.cap_pf.A.SCL'),
                                          ('cap_pf', [], 'facts.cap_pf'),
                                          ('wires', {'A':[True,2,3,4]}, 'facts.wires.A')]:
                with self.subTest(field=field):
                    case = json.loads((EXAMPLE/'unknown.json').read_bytes())
                    case['facts'][field] = value
                    path.write_text(json.dumps(case), encoding='utf-8')
                    code, text = self.check(path)
                    self.assertEqual(code, 2, text)
                    self.assertIn(message, text)
                    self.assertNotIn('REPAIR', text)

    def test_legacy_paired_case_and_replay_mismatch(self):
        case = ROOT/'examples/cases/combined.json'
        args = ('check', case, '--record', ROOT/'evidence/combined/model.json',
                '--boards', ROOT/'examples/boards', '--replay')
        code, text = self.run_cli(*args, ROOT/'evidence/combined/before')
        self.assertEqual(code, 0, text)
        self.assertIn('REPAIR', text)
        code, text = self.run_cli(*args, EVIDENCE/'before')
        self.assertEqual(code, 2, text)
        self.assertIn('检查记录不符', text)

    def test_direct_cli_reports_missing_current_budget(self):
        with TemporaryDirectory() as folder:
            path, out = Path(folder)/'case.json', Path(folder)/'decision'
            case = json.loads((EXAMPLE/'mapped.json').read_bytes())
            case['facts']['budget_ma'] = None
            path.write_text(json.dumps(case), encoding='utf-8')
            result = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT/'boardweaver.py'),
                                     str(path), str(EVIDENCE/'model.json'), str(out),
                                     '--boards', str(EXAMPLE/'boards'), '--replay', str(EVIDENCE/'before')],
                                    capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 1)
            self.assertIn('facts.budget_ma', result.stderr)
            self.assertNotIn('Traceback', result.stderr)
            self.assertFalse(out.exists())

    def test_missing_target_capacitance_precedes_wire_question(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'case.json'
            for state, line in [('AB', None), ('A', 'SCL')]:
                with self.subTest(state=state, line=line):
                    case = json.loads((EXAMPLE/'unknown.json').read_bytes())
                    caps = case['facts']['cap_pf']
                    if line:
                        del caps[state][line]
                    else:
                        del caps[state]
                    path.write_text(json.dumps(case), encoding='utf-8-sig')
                    code, text = self.check(path)
                    self.assertEqual(code, 2, text)
                    for missing in ([line] if line else ['SDA', 'SCL']):
                        self.assertIn(f'facts.cap_pf.{state}.{missing}', text)
                    self.assertNotIn('ASK_WIRE', text)
            case['approved']['states'] = ['B']
            case['facts']['cap_pf'] = {'B':caps['B']}
            intake.check_fields(case)
