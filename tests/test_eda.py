import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import eda


HOST = Path(__file__).resolve().parents[1]/'examples'/'boards'/'H'
NET = '!PADS-X!\n*PART*\nR1 R0805\n*NET*\n*SIGNAL* V\nR1.1\n*SIGNAL* D\nR1.2\n*END*\n'


class EdaTests(unittest.TestCase):
    def test_reject_bad_netlist(self):
        for text in (NET.replace('R1.2','R1.1'), NET.replace('R1.2','Q1.2'),
                     NET.replace('*END*',''), NET.replace('*NET*','R1 R0805\n*NET*'),
                     NET.replace('R1.1',''), NET.replace('*SIGNAL* D','*SIGNAL* V')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                eda._netlist(text)

    def test_editor_checks(self):
        expected = {'R1':dict(name='R0805',value='2.2k')}
        item = dict(ref='R1',name='R0805',value='2.2k',footprint='R0805',pins=[['1','V'],['2','D']])
        drc = dict(state='passed',totalCount=0,failedItems=0,violations=[])
        obj = dict(drc=drc, net=NET, parts=[item])
        self.assertEqual(eda._check('pcb', obj, expected)['R1']['pins'], {'1':'V','2':'D'})
        for change in (dict(value=None),dict(footprint='R0603'),dict(pins=[['1','V']]),
                       dict(pins=[['2','V'],['1','D']]),dict(pins=[['1','V'],['1','D']])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                eda._check('pcb',dict(obj,parts=[dict(item,**change)]),expected)
        with self.assertRaises(ValueError):
            eda._check('pcb',dict(obj,drc=dict(drc,state='unknown')),expected)
        with self.assertRaises(ValueError):
            eda._check('sch',dict(obj,drc=False),expected)

    def test_patch_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(shutil.copytree(HOST, Path(tmp)/'H'))
            files, ids = eda._project(dest.resolve())
            before = {k: p.read_bytes() for k,p in files.items()}
            for invalid in ({'R1':1000,'J1':2000}, {'R9':1000}, {'R1':False}, {'R2':0}):
                with self.assertRaises(ValueError):
                    eda.patch(dest, invalid)
                self.assertEqual(before, {k:p.read_bytes() for k,p in files.items()})
            eda.patch(dest, {'R1':6800})
            _, parts = eda._sources(files, ids)
            self.assertEqual(parts['R1']['value'], '6800')
            self.assertEqual(parts['R2']['value'], '2.2k')
            for k,p in files.items():
                data = p.read_bytes()
                self.assertEqual(data.replace(b'"6800"',b'"2.2k"'), before[k])
            files['epcb2'].write_bytes(before['epcb2'])
            with self.assertRaises(ValueError):
                eda._sources(files,ids)

    def test_reject_extra_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(shutil.copytree(HOST,Path(tmp)/'H'))
            path = dest/'H.eprj3'
            index = json.loads(path.read_bytes())
            index['profile']['sheets']['extra'] = {}
            path.write_text(json.dumps(index), encoding='utf-8')
            with self.assertRaises(ValueError):
                eda._project(dest.resolve())

    def test_no_partial_evidence_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'evidence'
            good = dict(ok=True, summary=dict(error=0,warning=0))
            with patch('eda._run',return_value=dict(ok=False,summary=dict(error=1))) as run:
                with self.assertRaises(ValueError):
                    eda.export(HOST,output)
                self.assertEqual(run.call_count,1)
            responses = [good]*4+[dict(sessionId='test'),dict(connected=False),dict(status='closed')]
            with patch('eda._run',side_effect=responses) as run:
                with self.assertRaises(ValueError):
                    eda.export(HOST,output)
                run.assert_called_with('session','close','--session','test','--destroy','true')
            self.assertFalse(output.exists())
