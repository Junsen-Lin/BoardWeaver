import unittest
from copy import deepcopy
from xml.etree import ElementTree as ET

from eagle_board import inspect_pair, parse_ohms


def fixture():
    """Draw a small independent instance with different designators and signal names."""
    eroot, broot = (ET.Element('eagle',version='9.6.0') for _ in range(2))
    sch = ET.SubElement(ET.SubElement(eroot,'drawing'),'schematic')
    board = ET.SubElement(ET.SubElement(broot,'drawing'),'board')
    slibs, blibs = (ET.SubElement(x,'libraries') for x in (sch,board))
    parts, elems = ET.SubElement(sch,'parts'), ET.SubElement(board,'elements')
    sheet = ET.SubElement(ET.SubElement(sch,'sheets'),'sheet')
    instances=ET.SubElement(sheet,'instances')
    nets, sigs = ET.SubElement(sheet,'nets'), ET.SubElement(board,'signals')
    libs, snets, bnets = {}, {}, {}

    def component(ref, lib, dsname, package, pins, value='', device='', bridges=(), product=None, symbols=None):
        lib='SparkFun-'+lib
        if lib not in libs:
            sl,bl=(ET.SubElement(l,'library',name=lib) for l in (slibs,blibs))
            libs[lib]=(ET.SubElement(sl,'packages'),ET.SubElement(bl,'packages'),
                       ET.SubElement(sl,'devicesets'),ET.SubElement(sl,'symbols'))
        sp,bp,dsets,syms=libs[lib]
        if all(p.get('name')!=package for p in sp):
            for collection in (sp,bp):
                pkg=ET.SubElement(collection,'package',name=package)
                for i,pin in enumerate(pins):
                    ET.SubElement(pkg,'smd',name=pin,x=str(i),y='0',dx='0.6',dy='1.2',layer='1')
                for i,j in bridges:
                    ET.SubElement(pkg,'wire',x1=str(i-1),x2=str(j-1),y1='0',y2='0',width='0.254',layer='1')
        symbols=symbols or {i:i for i in pins}
        if all(ds.get('name')!=dsname for ds in dsets):
            ds=ET.SubElement(dsets,'deviceset',name=dsname)
            symbol=ET.SubElement(syms,'symbol',name=dsname)
            ET.SubElement(ET.SubElement(ds,'gates'),'gate',name='G',symbol=dsname)
            dev=ET.SubElement(ET.SubElement(ds,'devices'),'device',name=device,package=package)
            links=ET.SubElement(dev,'connects')
            for pad,pin in symbols.items():
                ET.SubElement(symbol,'pin',name=pin)
                ET.SubElement(links,'connect',gate='G',pin=pin,pad=pad)
            if product:
                tech=ET.SubElement(ET.SubElement(dev,'technologies'),'technology',name='')
                ET.SubElement(tech,'attribute',name='VALUE',value=value)
                ET.SubElement(tech,'attribute',name='PROD_ID',value=product)
        ET.SubElement(parts,'part',name=ref,library=lib,deviceset=dsname,device=device,value=value)
        ET.SubElement(instances,'instance',part=ref,gate='G')
        e=ET.SubElement(elems,'element',name=ref,library=lib,package=package,value=value)
        if product:
            ET.SubElement(e,'attribute',name='PROD_ID',value=product)
        for pad,n in pins.items():
            if n not in snets:
                snets[n]=ET.SubElement(ET.SubElement(nets,'net',name=n),'segment')
                bnets[n]=ET.SubElement(sigs,'signal',name=n)
            ET.SubElement(snets[n],'pinref',part=ref,gate='G',pin=symbols[pad])
            ET.SubElement(bnets[n],'contactref',element=ref,pad=pad)
    v,g,sda,scl,alert,addr='3.3V','GND','DATA','CLK','ALARM','SEL'
    def pins(*ns):
        return {str(i):n for i,n in enumerate(ns,1)}
    component('IC7','Sensors','TMP102','SOT563',pins(scl,g,alert,addr,v,sda),'TMP102',
              symbols=pins('SCL','GND','ALERT','ADD0','VCC','SDA'))
    for name,ds,pkg in (('IN','QWIIC_CONNECTOR','JST04_1MM_RA'),('OUT','QWIIC_CONNECTOR','JST04_1MM_RA'),
                        ('HDR','I2C_STANDARD','1X04_NO_SILK')):
        component(name,'Connectors',ds,pkg,pins(g,v,sda,scl))
    component('IRQ','Connectors','CONN_01','1X01_NO_SILK',pins(alert))
    component('C8','Capacitors','0.1UF','0603',pins(v,g),'0.1uF')
    for name,pkg,ns,edges in (
            ('BUS','SMT-JUMPER_3_2-NC_TRACE_SILK',('RCLK',v,'RDATA'),[(1,2),(2,3)]),
            ('ADDR','SMT-JUMPER_3_1-NC_TRACE_NO-SILK',(v,addr,g),[(2,3)]),
            ('ALT','SMT-JUMPER_3_NO_NO-SILK',(scl,addr,sda),[]),
            ('PWR','SMT-JUMPER_2_NC_TRACE_SILK',('VLED',v),[(1,2)])):
        component(name,'Jumpers',pkg,pkg,pins(*ns),bridges=edges)
    for ref,a,b,val,prod in (('RX','RDATA',sda,'4.7k','RES-1'),('RY','RCLK',scl,'4.7k','RES-1'),
                              ('RQ',v,alert,'10k','RES-2'),('RL','ANODE','VLED','1k','RES-3')):
        component(ref,'Resistors',val.upper()+'OHM','0603',pins(a,b),val,'-0603-1/10W-1%',product=prod)
    component('LIGHT','LED','LED-RED','LED-0603',{'A':'ANODE','C':g},'RED')
    return eroot,broot


def read(roots):
    return inspect_pair(*(ET.tostring(root) for root in roots))


class EagleBoardTests(unittest.TestCase):
    def test_reject_unknown_assembly_and_invalid_encoding(self):
        for which,ref in ((0,'IC7'),(1,'RX'),(0,'ADDR'),(1,'C8')):
            roots=fixture()
            n=roots[which].find(f".//{'part' if which==0 else 'element'}[@name='{ref}']")
            n.set('populate','no')
            with self.subTest(ref=ref),self.assertRaises(ValueError):
                read(roots)
        roots=fixture()
        ET.SubElement(roots[0].find(".//part[@name='IC7']"),'variant',name='as-built',populate='no')
        with self.assertRaises(ValueError):
            read(roots)
        with self.assertRaises(ValueError):
            inspect_pair(b'<?xml version="1.0" encoding="unknown-board-codec"?><eagle/>',b'')

    def test_reject_extra_populated_pullup(self):
        roots=fixture()
        ET.SubElement(roots[0].find('.//instances'),'instance',part='EXTRA',gate='G')
        for root,container,tag,pin,refattr in ((roots[0],'parts','part','pinref','part'),
                                               (roots[1],'elements','element','contactref','element')):
            parts=root.find('.//'+container)
            twin=deepcopy(parts.find(tag+"[@name='RX']"))
            twin.set('name','EXTRA')
            parts.append(twin)
            for node in root.iter():
                for child in list(node.findall(pin)):
                    if child.get(refattr)=='RX':
                        copy=deepcopy(child)
                        copy.set(refattr,'EXTRA')
                        node.append(copy)
        with self.assertRaisesRegex(ValueError,'唯一上拉'):
            read(roots)

    def test_missing_drawn_symbol_and_orphan_part(self):
        roots=fixture()
        ins=roots[0].find('.//instances')
        ins.remove(ins.find("instance[@part='RX']"))
        with self.assertRaisesRegex(ValueError,'未放置'):
            read(roots)
        roots=fixture()
        ET.SubElement(roots[0].find('.//parts'),'part',name='X',library='Unknown',deviceset='X')
        with self.assertRaisesRegex(ValueError,'不存在'):
            read(roots)

    def test_fixture_and_integral_ohms(self):
        result=read(fixture())
        self.assertEqual((result['address'],result['tolerance']),(72,0.01))
        self.assertEqual(result['pullups']['SDA'],dict(ref='RX',ohms=4700,prod_id='RES-1',deviceset='4.7KOHM'))
        self.assertEqual(result['pullups']['SCL']['ref'],'RY')
        self.assertEqual(result['evidence']['matched_pads'],42)
        for text,value in [('2.2k',2200),('20000',20000),('0.001MΩ',1000)]:
            self.assertEqual(parse_ohms(text),value)
        for value in ('4.7','4.7m','NaN','-1','0','1e4', '1kF'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                parse_ohms(value)

    def test_real_embedded_device_substitution(self):
        roots=fixture()
        p=roots[0].find(".//parts/part[@name='RX']")
        p.set('deviceset','10KOHM')
        p.set('value','10k')
        b=roots[1].find(".//elements/element[@name='RX']")
        b.set('value','10000')
        b.find("attribute[@name='PROD_ID']").set('value','RES-2')
        self.assertEqual(read(roots)['pullups']['SDA'],dict(ref='RX',ohms=10000,prod_id='RES-2',deviceset='10KOHM'))

    def test_reject_disagreement_and_missing_evidence(self):
        for index,path,key,value in (
            (1,".//signal[@name='DATA']/contactref[@element='RX']",'pad','1'),
            (1,".//element[@name='RX']",'value','10k'),
            (1,".//element[@name='RX']/attribute",'value','RES-other'),
            (0,".//deviceset[@name='4.7KOHM']//attribute[@name='VALUE']",'value','10k'),
            (0,".//part[@name='RX']",'device','-0603-1/10W-5%'),
            (0,".//deviceset[@name='TMP102']//connect[@pin='SDA']",'pad','1'),
            (1,".//package[@name='SOT563']/smd[@name='6']",'name','7'),
            (1,".//package[@name='SMT-JUMPER_3_1-NC_TRACE_NO-SILK']/wire",'x1','0')):
            roots=fixture()
            roots[index].find(path).set(key,value)
            with self.subTest(path=path,key=key), self.assertRaises(ValueError):
                read(roots)

    def test_reject_correlated_changes_in_both_files(self):
        for ref,pad,old,new in (('RX','1','RDATA','3.3V'),('RL','1','ANODE','DATA'),
                                ('ADDR','3','GND','3.3V'),('ALT','1','CLK','GND')):
            roots=fixture()
            for root,tag,pname,kref,kpin in ((roots[0],'net','pinref','part','pin'),
                                             (roots[1],'signal','contactref','element','pad')):
                parent=root.find(f".//{tag}[@name='{old}']"+('/segment' if tag=='net' else ''))
                target=root.find(f".//{tag}[@name='{new}']"+('/segment' if tag=='net' else ''))
                node=next(x for x in parent.findall(pname) if x.get(kref)==ref and x.get(kpin)==pad)
                parent.remove(node)
                target.append(node)
            with self.subTest(ref=ref),self.assertRaises(ValueError):
                read(roots)
        roots=fixture()
        for root in roots:
            pkg=root.find(".//package[@name='SMT-JUMPER_3_2-NC_TRACE_SILK']")
            pkg.remove(pkg.find('wire'))
        with self.assertRaises(ValueError):
            read(roots)
