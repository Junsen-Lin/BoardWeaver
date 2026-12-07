"""Read the original and revised SEN-16304 .brd using KiCad's native EAGLE board importer."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from xml.etree import ElementTree


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def snapshot(manager, path):
    print('Loading via KiCad EAGLE importer: '+path.name, file=sys.stderr, flush=True)
    board = manager.Load(manager.EAGLE, str(path.resolve(strict=True)))
    require(board is not None, 'Importer returned no board')
    values, pads = {}, {}
    for fp in board.GetFootprints():
        ref = str(fp.GetReference())
        require(ref and ref not in values, 'Missing or duplicate imported reference: '+ref)
        values[ref] = str(fp.GetValue())
        # Preserve multiplicity, including anonymous mechanical pads.
        pads[ref] = sorted((str(p.GetNumber()), str(p.GetNetname())) for p in fp.Pads())

    data = path.read_bytes()
    source = ElementTree.fromstring(data).find('./drawing/board')
    refs = [e.attrib['name'] for e in source.findall('elements/element')]
    require(len(refs)==len(set(refs)) and set(refs)<=values.keys(),
            'EAGLE footprint missing or duplicated: '+str(sorted(set(refs)-values.keys())))
    # Verify every named EAGLE contact in the independent KiCad readback. The importer
    # may translate net names, so require a one-to-one mapping of the connected nets.
    net_alias = {}
    contacts = 0
    for signal in source.findall('signals/signal'):
        for c in signal.findall('contactref'):
            ref, number = c.attrib['element'], c.attrib['pad']
            read_nets = {net for n,net in pads[ref] if n==number}
            require(len(read_nets)==1 and '' not in read_nets, f'Absent or ambiguous connected pad {ref}.{number}')
            net = read_nets.pop()
            expected = signal.attrib['name']
            require(net_alias.setdefault(expected,net)==net, 'Split EAGLE net: '+expected)
            contacts += 1
    require(contacts and len(set(net_alias.values()))==len(net_alias), 'Missing or merged EAGLE nets')
    return values, pads, dict(file_sha256=sha256(data).hexdigest(),eagle_refs=len(refs),
                              connected_eagle_pads=contacts,connected_eagle_nets=len(net_alias))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original',type=Path)
    parser.add_argument('revised',type=Path)
    parser.add_argument('--receipt',type=Path,required=True)
    args = parser.parse_args()
    receipt = {'status':'FAIL'}
    checkpoint = args.receipt.with_suffix('.stage')
    try:
        checkpoint.write_text('importing pcbnew and wx')
        import pcbnew
        import wx
        # The packaged importer uses wxWidgets. On a hosted Linux runner use xvfb-run.
        checkpoint.write_text('starting wx application')
        app = wx.GetApp() or wx.App(False)
        wx.Log.SetActiveTarget(wx.LogStderr())
        manager = getattr(pcbnew,'PCB_IO_MGR',None) or pcbnew.IO_MGR
        receipt.update(kicad_version=pcbnew.GetBuildVersion(),api=manager.__name__+'.Load(EAGLE)')
        print('KiCad '+receipt['kicad_version']+' / '+receipt['api'], file=sys.stderr,flush=True)
        checkpoint.write_text('reading original board')
        old, old_pads, receipt['original'] = snapshot(manager,args.original)
        checkpoint.write_text('reading revised board')
        new, new_pads, receipt['revised'] = snapshot(manager,args.revised)
        require(old.keys()==new.keys(), 'Imported footprint reference set changed')
        require(old_pads==new_pads, 'Imported pad/net assignment changed: '+
                ', '.join(ref for ref in old_pads if old_pads[ref]!=new_pads.get(ref)))
        changed = {ref:[old[ref],new[ref]] for ref in sorted(old) if old[ref]!=new[ref]}
        receipt['changed_values'] = changed
        require(changed=={'R1':['4.7k','10000'],'R2':['4.7k','10000']},
                'Expected only R1 and R2 to change from 4.7k to 10000')
        for ref,line in (('R1','SDA'),('R2','SCL')):
            require(('2',line) in old_pads[ref], f'Expected {ref}.2 on {line}')
        content = json.dumps(old_pads,sort_keys=True,separators=(',',':')).encode()
        receipt.update(status='PASS',imported_refs=len(old),imported_pads=sum(map(len,old_pads.values())),
                       pad_net_map_sha256=sha256(content).hexdigest())
    except Exception as exc:
        receipt['error'] = type(exc).__name__+': '+str(exc)
    args.receipt.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if receipt['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
