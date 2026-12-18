import ast
import html
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from dining import DiningStore, ALLERGENS
from store import RuleError, ident, today
from presentation import receipt_pdf
from test_live_customer_ui import Recorder

class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=DiningStore(path=str(Path(tmp.name)/"isolated.db"))
        self.db.init("r","Cafe",True)
        self.t=self.db.tables("r")[0]
        self.tid=self.t["id"]
        self.db.set_capacity("r",self.tid,6)
        self.g=self.db.create_group(self.tid,"r",4,ident())
        self.m=self.db.menu("r")[0]
        self.unit=self.m["price_paise"]
        self.cart={self.m["id"]:2}
    def submit(self,prepaid=False,req=None,expected=None,notes=None):
        return self.db.submit_group_order(self.tid,self.g["join_code"],self.cart,req or ident(),instructions=notes,prepaid=prepaid,expected_total=2*self.unit if expected is None else expected)
    def current(self):
        return self.db.group(self.tid,self.g["join_code"])
    def serve(self,o):
        for stage in ("NEW","PREPARING","READY"): self.db.advance("r",o["id"],stage)
    def test_mixed_settlement_no_double_collection(self):
        a=self.submit(True); b=self.submit()
        self.assertEqual(self.db.stats("r",today())["revenue"],2*self.unit)
        self.assertEqual(self.db.pending_summary("r")["balance"],2*self.unit)
        g=self.current()
        self.assertEqual((g["total_paise"],g["paid_paise"],g["balance_paise"]),(4*self.unit,2*self.unit,2*self.unit))
        self.assertEqual(len(self.db.kitchen_orders("r")),2)
        self.serve(a);self.serve(b)
        self.db.request_bill(self.tid,g["join_code"],"CASH")
        self.db.confirm_cash("r",g["id"]);self.db.confirm_cash("r",g["id"])
        self.assertEqual(self.db.stats("r",today())["revenue"],4*self.unit)
        self.assertEqual(self.db.pending_summary("r")["balance"],0)
        self.assertEqual(self.db.order(a["tracking_token"])["payment_ref"],a["payment_ref"])
        self.assertEqual(self.db.menu("r")[0]["stock"],self.m["stock"]-4)
    def test_advance_atomic_and_retry(self):
        req=ident()
        with self.assertRaises(RuleError): self.submit(True,req,expected=1)
        self.assertEqual(self.db.kitchen_orders("r"),[])
        self.assertEqual(self.db.menu("r")[0]["stock"],self.m["stock"])
        with ThreadPoolExecutor(2) as pool:
            ids=list(pool.map(lambda _: self.submit(True,req)["id"],range(2)))
        self.assertEqual(ids,[req,req])
        self.assertEqual(self.db.menu("r")[0]["stock"],self.m["stock"]-2)
        self.assertEqual(len(self.db.kitchen_orders("r")),1)
        with self.assertRaises(RuleError): self.submit(False,req)
        with self.assertRaises(RuleError): self.submit(True,req,notes={self.m["id"]:["mild","dry"]})
    def test_all_prepaid_finish_releases_only_after_staff(self):
        a=self.submit(True);self.serve(a)
        self.db.request_bill(self.tid,self.g["join_code"],"ONLINE_TEST")
        self.assertEqual(self.current()["status"],"PAID")
        self.assertEqual(self.db.stats("r",today())["revenue"],2*self.unit)
        self.assertEqual(self.db.seats(self.tid)["occupied"],4)
        self.db.close_group("r",self.g["id"])
        self.assertEqual(self.db.seats(self.tid)["occupied"],0)
    def test_group_isolation_and_readable_refs(self):
        b=self.db.create_group(self.tid,"r",2,ident())
        a=self.submit()
        c=self.db.submit_group_order(self.tid,b["join_code"],self.cart,ident())
        self.assertEqual(self.current()["display_ref"],"G0001")
        self.assertEqual(self.db.group(self.tid,b["join_code"])["display_ref"],"G0002")
        self.assertEqual(self.current()["orders"][0]["display_ref"],"O0001")
        self.assertEqual(self.db.display_ref(c["id"],"O"),"O0002")
        self.assertEqual([o["id"] for o in self.current()["orders"]],[a["id"]])
        self.assertEqual(self.db.pending_summary("r")["groups"],2)
    def test_prepaid_allergy_and_preferences(self):
        o=self.db.submit_group_order(self.tid,self.g["join_code"],self.cart,ident(),[ALLERGENS[0]],"Check with guest",{self.m["id"]:["mild","dry"]},prepaid=True,expected_total=2*self.unit)
        self.assertEqual(self.db.kitchen_orders("r")[0]["items"][0]["instructions"],["mild","dry"])
        with self.assertRaises(RuleError): self.db.advance("r",o["id"],"NEW")
        self.db.acknowledge_allergy("r",o["id"]);self.serve(o)
        self.assertEqual(self.current()["orders"][0]["status"],"SERVED")
    def test_live_fragment_reads_group_status(self):
        o=self.submit()
        st=Recorder()
        tree=ast.parse((Path(__file__).resolve().parents[1]/"dining_ui.py").read_text())
        wanted={"group_live","colour_metric","itemized_bill","amount","group_pdf"}
        ctx={"st":st,"html":html,"RuleError":RuleError,"receipt_pdf":receipt_pdf}
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in wanted],type_ignores=[]),"dining_ui.py","exec"),ctx)
        ctx["group_live"](self.db,self.t,self.g["join_code"],"test")
        interval,tick=st.intervals["group_live"]
        self.assertEqual(interval,"5s")
        self.db.advance("r",o["id"],"NEW"); self.db.advance("r",o["id"],"PREPARING")
        st.events.clear(); tick()
        self.assertTrue(st.has("markdown","O0001 · Ready"))
        self.assertTrue(st.has("success","Your food is ready"))
        self.assertTrue(st.has("write",self.m["name"]))
        self.assertTrue(st.has("markdown","Outstanding balance"))
    def test_cart_total_and_failure_do_not_submit(self):
        from contextlib import nullcontext
        class CartUI(Recorder):
            def number_input(self,label,*args,**kwargs):
                return 2 if label=="Quantity · "+item else 0
            def checkbox(self,*args,**kwargs): return False
            def text_input(self,*args,**kwargs): return ""
            def text_area(self,*args,**kwargs): return ""
            def radio(self,label,options,**kwargs): return options[0]
            def button(self,label,**kw):
                self.events.append(("button",(label,),kw))
                if label=="Simulate payment failure": return True
                return False
        item=self.m["name"]
        st=CartUI()
        st.session_state["group_"+self.tid+"_code"]=self.g["join_code"]
        tree=ast.parse((Path(__file__).resolve().parents[1]/"dining_ui.py").read_text())
        ctx={"st":st,"html":html,"RuleError":RuleError,"ident":ident,"ALLERGENS":ALLERGENS,"group_live":lambda *a:None}
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {"customer_group","amount","colour_metric"}],type_ignores=[]),"dining_ui.py","exec"),ctx)
        ctx["customer_group"](self.db,self.t)
        self.assertTrue(st.has("markdown","Current cart total"))
        self.assertTrue(st.has("markdown",f"₹{2*self.unit/100:,.2f}"))
        self.assertTrue(st.has("warning","Nothing sent to kitchen"))
        self.assertEqual(self.current()["orders"],[])
        self.assertEqual(self.db.menu("r")[0]["stock"],self.m["stock"])
    def test_kitchen_safe_controls_and_status_updates(self):
        from store import STAGES
        o=self.db.submit_group_order(self.tid,self.g["join_code"],self.cart,ident(),[ALLERGENS[1]],"Check with guest",{self.m["id"]:["mild","dry"]})
        class KitchenUI(Recorder):
            def columns(self,n): return [self]*n
            def toggle(self,label,*,key,**kwargs): return self.session_state.get(key,kwargs.get("value",False))
        st=KitchenUI()
        st.session_state["kitchen_auto_refresh"]=False
        tree=ast.parse((Path(__file__).resolve().parents[1]/"app.py").read_text())
        wanted={"kitchen","kitchen_queue","kitchen_action"}
        ctx={"st":st,"db":self.db,"rid":"r","STAGES":STAGES,"html":html,"RuleError":RuleError,
             "staff_service_panel":lambda:None,"kpi":lambda *a:None,"order_badge":lambda o:None,
             "status_badge":lambda *a:None,"details":lambda o:st.write(o["items"])}
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in wanted],type_ignores=[]),"app.py","exec"),ctx)
        ctx["kitchen"]()
        self.assertIsNone(st.intervals["kitchen_queue"][0])
        self.assertTrue(st.has("markdown","G0001 · 4 guests"))
        self.assertTrue(st.has("write",self.m["name"]))
        self.assertTrue(st.has("write","mild"))
        def control(label):
            return next(kw for name,args,kw in reversed(st.events) if name=="button" and args==(label,))
        def click(label):
            kw=control(label)
            self.assertFalse(kw.get("disabled",False))
            kw["on_click"](*kw["args"])
            st.events.clear()
            st.intervals["kitchen_queue"][1]()
        self.assertTrue(control("Start preparing")["disabled"])
        click("Acknowledge and check with guest")
        self.assertTrue(st.has("success","Allergy warning acknowledged"))
        click("Start preparing")
        self.assertEqual(self.current()["orders"][0]["status"],"PREPARING")
        click("Mark ready")
        self.assertEqual(self.current()["orders"][0]["status"],"READY")
        click("Mark served")
        self.assertEqual(self.current()["orders"][0]["status"],"SERVED")
        self.assertEqual(self.db.kitchen_orders("r"),[])
        st.session_state["kitchen_auto_refresh"]=True
        ctx["kitchen"]()
        self.assertEqual(st.intervals["kitchen_queue"][0],"10s")
    def test_group_pdf(self):
        o=self.submit(True); self.serve(o)
        self.db.request_bill(self.tid,self.g["join_code"],"ONLINE_TEST")
        g=self.current()
        source=ast.parse((Path(__file__).resolve().parents[1]/"dining_ui.py").read_text())
        ctx={"receipt_pdf":receipt_pdf}
        exec(compile(ast.Module(body=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=="group_pdf"],type_ignores=[]),"dining_ui.py","exec"),ctx)
        self.assertTrue(ctx["group_pdf"](g,"Cafe").startswith(b"%PDF"))

if __name__=="__main__": unittest.main()
