import os, tempfile, unittest, json, io
from unittest.mock import patch
import app, workflow as w

def sample(i):return (w.BASE/'samples'/f'0{i}.eml').read_bytes()
class TestDesk(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        w.ROOT=w.Path(t.name)
        os.environ['RFQ_AI']='0'
    def test_change(self):
        w.ingest(sample(1))
        self.assertEqual(w.rows()[0]['amount'],'2100.00')
        w.ingest(sample(2))
        r=w.rows()[0]
        self.assertEqual((r['unit'],r['amount'],r['state']['city']),('3.80','3800.00','Hamburg, Germany'))
        with self.assertRaises(ValueError):w.release(1)
        self.assertIn(b'X-Unsent: 1',w.release(2))
        self.assertIn(b'approved',w.report())
        w.ingest(sample(3))
        self.assertEqual(w.rows()[0]['draft'],'')
        with self.assertRaises(ValueError):w.release(3)
        with self.assertRaises(ValueError):w.release(2)
    def test_inbox(self):
        app.scan()
        for i in (1,2,2):
            p=w.ROOT/'inbox'/'a.eml'
            p.write_bytes(sample(i))
            os.utime(p,(1,1))
            app.scan()
        self.assertEqual(len(w.rows()),2)
        self.assertEqual(len(list((w.ROOT/'archive').glob('*'))),3)
    def test_sender(self):
        w.ingest(sample(1))
        w.ingest(sample(2).replace(b'anna@',b'another@'))
        self.assertEqual(w.rows()[0]['status'],'blocked')
    def test_ambiguity(self):
        for msg in (b'500 or 600', b'500 cartons', b'250',b'500-600',b'1.5',b'500, not 1000'):
            w.ingest(sample(1).replace(b'500',msg).replace(b'b20-01',str(len(w.rows())).encode()))
            self.assertEqual(w.rows()[0]['status'],'blocked')
    def test_changed_price(self):
        w.ingest(sample(1))
        p=w.ROOT/'changed.csv'
        p.write_text(w.PRICES.read_text().replace('4.20','4.40'))
        with patch.object(w,'PRICES',p), self.assertRaises(ValueError):w.release(1)
    def test_model_contract(self):
        def stub(req,**kwargs):
            self.assertNotIn('4.20',req.data.decode())
            self.assertNotIn('anna@example.com',req.data.decode())
            fields=w.rules(json.loads(req.data)['messages'][1]['content'])
            return io.BytesIO(json.dumps({'choices':[{'message':{'content':json.dumps(fields)}}]}).encode())
        with patch.dict(os.environ,RFQ_AI='1',RFQ_KEY='fake',RFQ_MODEL='stub',RFQ_URL='https://example.invalid'), patch('urllib.request.urlopen',stub):
            w.ingest(sample(1))
            self.assertEqual(w.rows()[0]['amount'],'2100.00')
            with patch.object(w,'model',return_value={'qty':'500'}):
                w.ingest(sample(2))
                self.assertEqual(w.rows()[0]['status'],'blocked')
class TestIMAP(unittest.TestCase):
    def test_new_only(self):
        from receive import sync
        class Fake:
            ids=b'1'
            def select(self,name,readonly):
                assert readonly and name=='RFQ'
                return 'OK',[]
            def response(self,k): return k,[b'700']
            def uid(self,cmd,uid,q):
                if cmd=='search':return 'OK',[self.ids]
                assert uid=='2'
                if 'SIZE' in q:return 'OK',[b'RFC822.SIZE %d'%len(sample(1))]
                assert q=='(BODY.PEEK[])'
                return 'OK',[(b'',sample(1))]
        with tempfile.TemporaryDirectory() as t:
            w.ROOT=w.Path(t)
            app.scan()
            m=Fake()
            sync(m,'RFQ','fake')
            self.assertFalse(list((w.ROOT/'inbox').iterdir()))
            m.ids=b'1 2'
            sync(m,'RFQ','fake')
            sync(m,'RFQ','fake')
            self.assertEqual(len(list((w.ROOT/'inbox').iterdir())),1)
