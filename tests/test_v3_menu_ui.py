"""Streamlit AppTest for original mobile menu browsing and persistent cart."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import streamlit as st
from streamlit.testing.v1 import AppTest
from v3_store import V3Store

APP=Path(__file__).resolve().parents[1]/"app.py"

class MenuV3UI(unittest.TestCase):
    def test_search_cart_and_rule_based_recommendation(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev=Path.cwd()
            os.chdir(tmp)
            try:
                with patch.dict(os.environ,{"SMARTDINE_V2_DEV_DATABASE_URL":"","RESTAURANT_ID":"menu-v3","RESTAURANT_NAME":"V3 Restaurant","OWNER_PASSWORD":"owner-test","PAYMENT_MODE":"simulation","APP_URL":"http://localhost:8501"}),patch.object(st,"secrets",{}):
                    st.cache_resource.clear()
                    db=V3Store(path="smart_dine_v2_demo.db")
                    db.init_v3("menu-v3","V3 Restaurant",False,"owner-test")
                    session=db.login("menu-v3","owner","owner-test")
                    owner=db.staff("menu-v3",session)
                    owner.save_category("menu-v3","Main Course",10)
                    owner.save_category("menu-v3","Juices",20)
                    juice=owner.save_item("menu-v3","Fresh Lime","Juices","Cool drink",5000,10,diet="VEG")
                    biryani=owner.save_item("menu-v3","Chicken Biryani","Main Course","Aromatic rice",20000,10,diet="NON_VEG",recommend_ids=[juice])
                    owner.add_table("menu-v3","Table 07")
                    table=db.tables("menu-v3")[0]
                    owner.set_capacity("menu-v3",table["id"],4)
                    phone=AppTest.from_file(str(APP))
                    phone.query_params["table"]=table["token"]
                    phone.run(timeout=25)
                    next(b for b in phone.button if b.label=="Individual order").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    search=next(i for i in phone.text_input if i.label=="Search dishes")
                    search.set_value("biryani").run(timeout=25)
                    self.assertFalse(phone.exception)
                    next(b for b in phone.button if b.label=="ADD +").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    self.assertEqual(next(m.value for m in phone.metric if m.label=="Order subtotal"),"₹200.00")
                    self.assertTrue(any(b.label=="Add side +" for b in phone.button))
                    next(b for b in phone.button if b.label=="Add side +").click().run(timeout=25)
                    self.assertEqual(next(m.value for m in phone.metric if m.label=="Order subtotal"),"₹250.00")
                    next(i for i in phone.text_input if i.label=="Search dishes").set_value("lime").run(timeout=25)
                    self.assertEqual(next(m.value for m in phone.metric if m.label=="Order subtotal"),"₹250.00")
                    next(b for b in phone.button if b.label=="Send order directly to kitchen").click().run(timeout=25)
                    self.assertFalse(phone.exception)
                    order=db.kitchen_orders("menu-v3")[0]
                    self.assertEqual(order["total_paise"],25000)
                    self.assertEqual({x["item_id"] for x in order["items"]},{biryani,juice})
            finally:
                st.cache_resource.clear()
                os.chdir(prev)

if __name__=="__main__":unittest.main()
