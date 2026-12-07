import unittest

from eagle_workflow import diagnose


class EaglePlanningTests(unittest.TestCase):
    def setUp(self):
        self.case = dict(source='test budget',vmax=3.3,budget_ma=.5,rise_ns=300,
                         external_pullups='none',cap_pf={'SDA':[20,20],'SCL':[20,20]},
                         approved_refs=['RX','RY'],stock_ohms=[10000])
        part = dict(ohms=4700,prod_id='old',deviceset='4.7KOHM')
        self.board = dict(tolerance=.01,address=72,
                          pullups={'SDA':dict(part,ref='RX'),'SCL':dict(part,ref='RY')})
        option = {10000:dict(deviceset='10KOHM',prod_id='new')}
        self.catalog = dict(RX=option,RY=option)

    def run_case(self, **updates):
        return diagnose(dict(self.case,**updates),self.board,self.catalog,{'pair':'frozen'})

    def test_approval_binds_facts_and_source_drawings(self):
        data = self.run_case()
        self.assertEqual(set(data['changes']), {'RX','RY'})
        self.assertEqual(data['result']['plan']['cost'], 2)
        self.assertEqual(data['changes']['RX']['prod_id'], 'new')
        self.assertNotEqual(data['approval'], self.run_case(source='other evidence')['approval'])
        self.assertNotEqual(data['approval'], diagnose(self.case,self.board,self.catalog,{'pair':'changed'})['approval'])

    def test_permissions_and_compatible_stock_bound_choices(self):
        for changes in [dict(approved_refs=['RX']),dict(stock_ohms=[3300]),dict(approved_refs=[])]:
            with self.subTest(changes=changes):
                data = self.run_case(**changes)
                self.assertEqual(data['result']['status'], 'UNSAT')
                self.assertIsNone(data['approval'])
        data = self.run_case(stock_ohms=[3300,10000])
        self.assertEqual(data['excluded_stock'], {'RX':[3300],'RY':[3300]})
        self.assertEqual(data['changes']['RY']['after_ohms'],10000)

    def test_explicit_conditions_and_matching_refs(self):
        for changes in [dict(external_pullups='unknown'),dict(approved_refs=['R1']),
                        dict(cap_pf={'SDA':[100,20],'SCL':[20,20]}),dict(budget_ma=None),
                        dict(stock_ohms=[True]),dict(source='')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.run_case(**changes)
