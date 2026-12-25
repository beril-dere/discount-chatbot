"""The store website and the test lab. Start with: streamlit run app.py"""
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
st.set_page_config(page_title="The Makeup Shop", page_icon=str(ROOT / "assets" / "lipstick.svg"), layout="wide")
st.html(ROOT / "assets" / "style.css")

page = st.navigation(
    [st.Page("store_page.py", title="The Makeup Shop", default=True),
     st.Page("lab_page.py", title="Test lab", url_path="lab")],
    position="hidden",
)
page.run()
