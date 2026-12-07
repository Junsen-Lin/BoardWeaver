import unittest

from eagle_revision import available_replacements, update_values


def xml_pair():
    package = ('<packages><package name="0603"><smd name="1" x="0" y="0" dx="1" dy="1" layer="1"/>'
               '<smd name="2" x="1" y="0" dx="1" dy="1" layer="1"/></package></packages>')
    lib = '<library name="Fixture">'+package
    symbol = '<symbols><symbol name="RES"><pin name="A" direction="pas"/><pin name="B" direction="pas"/></symbol></symbols>'
    def selection(name, value, product):
        return (f'<deviceset name="{name}" prefix="R"><gates><gate name="G" symbol="RES"/></gates>'
                '<devices><device name="-0603-1/10W-1%" package="0603"><connects>'
                '<connect gate="G" pin="A" pad="2"/><connect gate="G" pin="B" pad="1"/></connects>'
                f'<technologies><technology name=""><attribute name="VALUE" value="{value}"/>'
                f'<attribute name="PROD_ID" value="{product}"/></technology></technologies></device></devices></deviceset>')
    sets = '<devicesets>'+selection('4.7KOHM','4.7k','P47')+selection('10KOHM','10k','P10')+'</devicesets>'
    sch = ('<schematic><libraries>'+lib+symbol+sets+'</library></libraries><parts>'
           '<part name="R&#49;" deviceset=\'4.7KOHM\' library="Fixture" device="-0603-1/10W-1%" value = "4.7&#107;"/>'
           '<part name="R2" deviceset="4.7KOHM" value="4.7k"/>'
           '</parts><sheets><sheet><instances><instance part="R1" gate="G"/></instances></sheet></sheets>'
           '</schematic>')
    brd = ('<board><libraries>'+lib+'</library></libraries><elements>'
           '<element name="R1" library="Fixture" package="0603" value=\'4700\'>'
           '<attribute name="NAME" display="value"/>'
           '<attribute value=\'P47\' name="PROD_ID"/><attribute name="VALUE" layer="27"/>'
           '</element><element name="R2" value="4.7k"/></elements>'
           '<signals><signal name="SDA"><wire x1="1" y1="2" x2="3" y2="4" layer="1"/></signal></signals>'
           '</board>')
    def doc(body):
        return ('<?xml version="1.0" encoding="utf-8"?>\r\n<!DOCTYPE eagle SYSTEM "eagle.dtd">\r\n'
                '<eagle version="9.5.0"><drawing><!-- 保留 value="4.7k" -->'+body+
                '</drawing></eagle>\r\n').encode()
    return doc(sch),doc(brd)


class EagleRevisionTests(unittest.TestCase):
    def test_paired_purchase_identity_and_only_four_lexical_changes(self):
        sch,brd = xml_pair()
        choices = available_replacements(sch,brd,['R1'])['R1']
        self.assertEqual(set(choices),{4700,10000})
        self.assertEqual(choices[10000]['prod_id'],'P10')
        new_sch,new_brd = update_values(sch,brd,{'R1':(4700,10000)})
        self.assertEqual(new_sch,sch.replace(b"deviceset='4.7KOHM'",b"deviceset='10KOHM'")
                                   .replace(b'value = "4.7&#107;"', b'value = "10000"'))
        self.assertEqual(new_brd,brd.replace(b"value='4700'",b"value='10000'")
                                   .replace(b"value='P47'",b"value='P10'"))
        self.assertEqual(available_replacements(new_sch,new_brd,['R1'])['R1'],choices)
        self.assertEqual(update_values(new_sch,new_brd,{'R1':(10000,10000)}),(new_sch,new_brd))

    def test_reject_inconsistent_or_unverified_existing_material(self):
        sch,brd = xml_pair()
        for s,b in [
            (sch.replace(b'value = "4.7&#107;"',b''),brd),
            (sch,brd.replace(b"value='4700'",b"value='DNP'")),
            (sch,brd.replace(b"value='P47'",b"value='P10'")),
            (sch,brd.replace(b'name="PROD_ID"',b'name="MPN"')),
            (sch,brd.replace(b'name="PROD_ID"',b'name="PROD_ID" alternate="KEEP-OLD"')),
            (sch.replace(b'part name="R2"',b'part name="R1"'),brd),
            (sch,brd.replace(b'name="R1"',b'name="OTHER"')),
            (sch.replace(b'<instance part="R1" gate="G"/>',
                         b'<instance part="R1" gate="G"><attribute name="SUPPLIER" value="old"/></instance>'),brd),
            (sch,brd.replace(b'<smd name="2" x="1"',b'<smd name="2" x="2"')),
            (sch.replace(b'<parts>',b'<other><parts>').replace(b'</parts>',b'</parts></other>'),brd),
        ]:
            with self.subTest(s=s[-64:],b=b[-64:]), self.assertRaises(ValueError):
                update_values(s,b,{'R1':(4700,10000)})
        for bad in ((4700,0),(0,10000),(True,10000),(4700,3300),(1000,10000)):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                update_values(sch,brd,{'R1':bad})

    def test_alternatives_must_match_library_pins_rating_and_purchasing_fields(self):
        sch,brd = xml_pair()
        start,rest=sch.split(b'<deviceset name="10KOHM"',1)
        for old,new in [(b'pin="A" pad="2"',b'pin="A" pad="3"'),
                        (b'-0603-1/10W-1%',b'-0603-1/8W-1%'),
                        (b'package="0603"',b'package="0805"'),
                        (b'symbol="RES"',b'symbol="OTHER"'),
                        (b'value="P10"',b'value=""'),
                        (b'value="P10"/>',b'value="P10"/><attribute name="MPN" value="old"/>')]:
            altered=start+b'<deviceset name="10KOHM"'+rest.replace(old,new,1)
            with self.subTest(new=new):
                self.assertEqual(set(available_replacements(altered,brd,['R1'])['R1']),{4700})
                with self.assertRaises(ValueError):
                    update_values(altered,brd,{'R1':(4700,10000)})
