"""Check a pinned SparkFun design and exercise the unmodified BoardWeaver kernel.

The XML reader below belongs to this verification, not to BoardWeaver. Hardware
source: github.com/sparkfun/Temperature_Sensor_TMP102_Qwiic, commit 24c9eab.
Run with: python verify_sparkfun.py <BoardWeaver checkout> <CAD directory>
"""
from hashlib import sha256
import json
from math import isclose, log
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET


repo, hardware = (Path(arg).resolve() for arg in sys.argv[1:])
sys.path.insert(0, str(repo))
import eda
import solver


def upstream(ext, digest):
    path = hardware / ('SparkFun_TMP102_Qwiic.' + ext)
    content = path.read_bytes()
    assert sha256(content).hexdigest() == digest, path
    return ET.fromstring(content)


sch = upstream('sch', 'b626acdabc45193f6e4d06f20a42e3d62a1fcddbffb77cc1684f1728c586a7a9')
pcb = upstream('brd', '62d86e624fba48aeedb17dce8b57f65e84a6908773b3ea27cef41e6fa26fee1c')
parts = {p.get('name'): p for p in sch.findall('.//schematic/parts/part')}
elements = {e.get('name'): e for e in pcb.findall('.//board/elements/element')}
signals = {s.get('name'): {(p.get('element'), p.get('pad')) for p in s.findall('contactref')}
           for s in pcb.findall('.//board/signals/signal')}
nets = {s.get('name'): {(p.get('part'), p.get('pin')) for p in s.findall('.//pinref')}
        for s in sch.findall('.//sheet/nets/net')}


def copper_bridges(ref):
    part = elements[ref]
    library = pcb.find(".//board/libraries/library[@name='" + part.get('library') + "']")
    package = library.find("./packages/package[@name='" + part.get('package') + "']")
    pads = {(s.get('x'), s.get('y')): s.get('name') for s in package.findall("smd[@layer='1']")}
    return {frozenset((pads[(w.get('x1'), w.get('y1'))], pads[(w.get('x2'), w.get('y2'))]))
            for w in package.findall("wire[@layer='1']")}


assert elements['U1'].get('value') == 'TMP102'
assert copper_bridges('JP3') == {frozenset('12'), frozenset('23')}
assert copper_bridges('JP1') == {frozenset('23')}
assert ('JP3','2') in signals['3.3V'] & nets['3.3V']
assert ('JP1','3') in signals['GND'] & nets['GND'] and ('JP1','2') in signals['ADDR'] & nets['ADDR']
assert ('U1','4') in signals['ADDR'] and ('U1','ADD0') in nets['ADDR']
ohms = {}
for line, pad, header, ref, supply, jumper in [('SDA','6','3','R1','N$13','3'),
                                               ('SCL','1','4','R2','N$14','1')]:
    endpoints = {(ref,'2'), ('J1',header), ('J2',header)}
    assert endpoints <= nets[line] & signals[line]
    assert ('U1',line) in nets[line] and ('U1',pad) in signals[line]
    assert {(ref,'1'), ('JP3',jumper)} == nets[supply] == signals[supply]
    value = parts[ref].get('value')
    assert value == elements[ref].get('value') == '4.7k'
    assert parts[ref].get('device').endswith('-1%')
    ohms[line] = int(float(value[:-1]) * 1000)
assert ohms['SDA'] == ohms['SCL']
print('CAD cross-check:', ohms, 'ohm, 1%; JP3 copper links connect both pull-ups to 3.3V')

# Test conditions. Supply maximum, total line capacitance, timing/current budgets
# and the absence of host pull-ups are imposed by this check; no waveform was measured.
r = ohms['SDA']
boards = {'H': dict(ohms=0, choices=[0])}
for name in ('A','B'):
    boards[name] = dict(ohms=r, choices=[r], addr=0x48, addresses=[0x48])
rows = []
for state, caps, status in [('A',[50,50],'PASS'), ('A',[100,100],'UNSAT'),
                            ('A',[50,100],'ASK'), ('AB',[50,50],'UNSAT')]:
    spec = dict(boards=boards, states={state:caps}, vmax=3.3, tolerance=0.01, budget_ma=3, rise_ns=300)
    result = solver.solve(spec)
    row = result['baseline'][state]
    equivalent = r / len(state)
    expected_rise = log(0.7/0.3) * equivalent * 1.01 * caps[-1] / 1000
    expected_limit = 300000 / (log(0.7/0.3) * equivalent * 1.01)
    assert result['status'] == status and result['candidate_count'] == 1
    assert isclose(row['current_ma'], 3300/(equivalent * .99), rel_tol=1e-12)
    assert isclose(row['rise_ns'], expected_rise, rel_tol=4e-6)
    assert isclose(row['max_cap_pf'], expected_limit, rel_tol=4e-6)
    expected_errors = ['address'] if state == 'AB' else ['rise'] if caps[-1] == 100 else []
    assert row['errors'] == expected_errors
    if status == 'ASK':
        assert isclose(result['question']['threshold_pf'], expected_limit, rel_tol=4e-6)
    rows.append(dict(state=state,total_pf=caps,status=status,rise_at_upper_ns=row['rise_ns'],
                     errors=row['errors'],limit_pf=row['max_cap_pf']))
print(json.dumps(rows, indent=2))

with TemporaryDirectory() as tmp:
    output = Path(tmp) / 'export'
    try:
        eda.export(hardware, output)
    except ValueError as exc:
        assert '须为四文件、单板单图页工程' in str(exc), exc
        assert not output.exists()
        print('Native EAGLE ingestion: unsupported, refused before export /', exc)
    else:
        raise AssertionError('Native format support changed; review the new result')
