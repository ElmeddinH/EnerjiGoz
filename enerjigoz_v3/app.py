"""EnerjiGöz — enerji israfının idarəetmə paneli.   İşə salmaq (prototype qovluğundan):  streamlit run app.py"""
import datetime as dt
import hashlib
import html
import inspect
import io
import os
import tempfile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from enerjigoz import baseline, notify, pipeline, savings, secrets_store
from enerjigoz.diagnose import CATALOG, ESCALATE_DAYS as diagnose_escalate, severity as diag_severity


def _optional(module: str):
    """Optional modules: the app keeps working (with fewer features) if one is missing or fails to import."""
    try:
        return __import__(f'enerjigoz.{module}', fromlist=[module])
    except Exception:                                # noqa: BLE001
        return None


query = _optional('query')
assistant = _optional('assistant')
table = _optional('table')
validate = _optional('validate')
try:
    ASK_AS_OF = assistant is not None and 'as_of' in inspect.signature(assistant.Assistant.ask).parameters
except (AttributeError, TypeError, ValueError):
    ASK_AS_OF = False

st.set_page_config(page_title='EnerjiGöz', page_icon='⚡', layout='wide', initial_sidebar_state='expanded')
SAMPLE = os.environ.get('ENERJIGOZ_DATA') or os.path.join(os.path.dirname(__file__), 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx')

# ---------------- design tokens (chart palette validated: CVD ΔE ≥ 12,8, contrast ≥ 3:1 on the card surface) ----------------
BG, SURFACE, SURFACE2 = '#0B1626', '#12223A', '#1A2F4D'
TEXT, MUTED, GRID = '#EAF0F8', '#A7B6CC', 'rgba(255,255,255,0.07)'
ACCENT, ACCENT2 = '#F28C38', '#E76624'
C_ACTUAL, C_NORMAL, C_SAVED = '#338CED', '#E76624', '#00A888'
C_WASTE = '#DC3C3D'
SEV_COLOR = {'kritik': '#DC3C3D', 'yüksək': '#F18A59', 'orta': '#FBB315', 'məlumat': '#7F8EA3'}
SEV_SLUG = {'kritik': 'kritik', 'yüksək': 'yuksek', 'orta': 'orta', 'məlumat': 'melumat'}
SEV_WORD = {'kritik': 'Kritik', 'yüksək': 'Yüksək', 'orta': 'Orta', 'məlumat': 'Kiçik'}
SEV_ICON = {'kritik': '🔴', 'yüksək': '🟠', 'orta': '🟡', 'məlumat': '⚪'}
fmt = pipeline.fmt


def dec(x: float, n: int = 1) -> str:
    """6.4 -> '6,4' (onluq vergül)."""
    return f'{x:.{n}f}'.replace('.', ',')


def esc(x) -> str:
    return html.escape(str(x), quote=True)


TARIFF = str(savings.TARIFF_AZN_PER_KWH).replace('.', ',')
TARIFF_TEXT = f'qeyri-məişət istehlakçılar üçün («digər») tarif, {TARIFF} AZN/kVt·saat (Tarif Şurası, 29.12.2024, №19)'
H_KWH = f'kVt·saat — enerji vahidi. Pulla hesabda {TARIFF_TEXT} götürülür.'
H_KW = 'kVt — güc vahidi: bir anda nə qədər enerji işləndiyini göstərir. 1 kVt bir saat işləsə, 1 kVt·saat enerji sərf olunur.'
H_NORMAL = ('"Normal istehlak" — binanın eyni hava temperaturunda və eyni insan sayında adətən işlətdiyi enerji. '
            'Sistem bunu binanın öz keçmiş məlumatlarından öyrənir.')
H_EPISODE = '"İsraf halı" — bir və ya bir neçə gün ardıcıl davam edən, adi tərəddüddən böyük artıq istehlak.'
H_SEV = ('Ciddilik dərəcəsi israfın həcminə görədir: Kritik — 3 000 kVt·saatdan çox, Yüksək — 800-dən çox, '
         'Orta — 250-dən çox. Daha kiçik siqnallar ("Kiçik") adətən gizlədilir.')
GLOSSARY = [
    ('Setpoint', 'tapşırıq temperaturu: kondisioner və ya isitmə sisteminin saxlamalı olduğu temperatur.'),
    ('Çiller', 'binanı sərinlətmək üçün suyu soyudan böyük soyuducu qurğu.'),
    ('VRF', 'bir xarici blokdan çoxlu otaq blokunu idarə edən mərkəzi kondisioner sistemi.'),
    ('AHU', 'hava emal qurğusu: binaya təmiz havanı verən, onu qızdıran və ya soyudan ventilyasiya qurğusu.'),
    ('İnterlok', 'iki sistemin eyni vaxtda işləməsinə avtomatik mane olan qoruyucu (məs. isitmə və soyutma).'),
    ('Freon', 'soyuducu agent: kondisioner və çillerin içində dövr edən soyuducu maddə; azaldıqda səmərə düşür.'),
    ('Eskalasiya', 'problem vaxtında həll olunmadıqda xəbərdarlığın avtomatik olaraq növbəti (daha yüksək) məsula ötürülməsi.'),
]
H_Z = ('z-göstərici: günün normadan fərqi adi gündəlik tərəddüddən neçə dəfə böyükdür. '
       '2-dən böyükdürsə, fərq təsadüfi sayılmır.')

# ---------------- styles ----------------
st.markdown(f"""<style>
:root {{ --bg:{BG}; --s1:{SURFACE}; --s2:{SURFACE2}; --tx:{TEXT}; --mu:{MUTED}; --ac:{ACCENT}; --ac2:{ACCENT2};
        --bd:rgba(255,255,255,0.09); --crit:#DC3C3D; --high:#F18A59; --mid:#FBB315; --ok:#1FBF6A; --blue:{C_ACTUAL}; --teal:{C_SAVED}; }}
[data-testid="stAppViewContainer"] {{
  background: radial-gradient(1200px 600px at 85% -10%, rgba(242,140,56,0.13), transparent 60%),
              radial-gradient(900px 500px at -10% 10%, rgba(51,140,237,0.14), transparent 60%), var(--bg); }}
[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding: 1.6rem 2.2rem 3rem; max-width: 1440px; }}
@media (max-width: 1500px) {{ .st-key-nav [role="radiogroup"] label {{ padding:.45rem .5rem !important; }}
  .st-key-nav [role="radiogroup"] label p {{ font-size:.88rem !important; }} }}
html, body, [data-testid="stAppViewContainer"] {{ font-family: "Segoe UI", system-ui, -apple-system, sans-serif; }}
.stMarkdown p, .stMarkdown li {{ font-size: 1.02rem; line-height: 1.6; }}
@keyframes rise {{ from {{ opacity: 0; transform: translateY(8px); }} to {{ opacity: 1; transform: none; }} }}

/* ---- sidebar ---- */
section[data-testid="stSidebar"] {{ background: linear-gradient(180deg, #0E1C31 0%, #0A1526 100%); border-right: 1px solid var(--bd); }}
section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 {{ font-size: 1.0rem; letter-spacing: .02em; }}
.side-brand {{ display:flex; align-items:center; gap:.65rem; margin:.2rem 0 .3rem; }}
.side-brand .logo {{ width:42px; height:42px; border-radius:12px; display:grid; place-items:center; font-size:1.35rem;
  background: linear-gradient(135deg, var(--ac), var(--ac2)); box-shadow: 0 6px 18px rgba(242,140,56,.35); }}
.side-brand b {{ font-size:1.25rem; color: var(--tx); }} .side-brand span {{ display:block; font-size:.78rem; color: var(--mu); }}
.side-sec {{ margin: 1.1rem 0 .35rem; font-size: .74rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; color: var(--ac); }}

/* ---- top bar + navigation ---- */
.topbar {{ display:flex; justify-content:space-between; align-items:center; gap:1rem; flex-wrap:wrap; margin-bottom:.8rem; }}
.topbar .brand {{ display:flex; align-items:center; gap:.7rem; }}
.topbar .brand .logo {{ width:46px; height:46px; border-radius:14px; display:grid; place-items:center; font-size:1.5rem;
  background: linear-gradient(135deg, var(--ac), var(--ac2)); box-shadow: 0 8px 24px rgba(242,140,56,.35); }}
.topbar .brand b {{ font-size:1.45rem; letter-spacing:.01em; }} .topbar .brand span {{ display:block; color: var(--mu); font-size:.86rem; }}
.chips {{ display:flex; gap:.5rem; flex-wrap:wrap; }}
.chip {{ display:inline-flex; align-items:center; gap:.4rem; padding:.38rem .8rem; border-radius:999px; font-size:.88rem;
  background: rgba(255,255,255,.05); border:1px solid var(--bd); color: var(--tx); white-space:nowrap; }}
.chip .dot {{ width:8px; height:8px; border-radius:50%; background: var(--ok); box-shadow:0 0 0 0 rgba(31,191,106,.6); animation: pulse 2s infinite; }}
.chip.demo .dot {{ background: var(--ac); animation-name: pulseo; }}
@keyframes pulse {{ 0% {{ box-shadow:0 0 0 0 rgba(31,191,106,.55); }} 70% {{ box-shadow:0 0 0 8px rgba(31,191,106,0); }} 100% {{ box-shadow:0 0 0 0 rgba(31,191,106,0); }} }}
@keyframes pulseo {{ 0% {{ box-shadow:0 0 0 0 rgba(242,140,56,.55); }} 70% {{ box-shadow:0 0 0 8px rgba(242,140,56,0); }} 100% {{ box-shadow:0 0 0 0 rgba(242,140,56,0); }} }}
.st-key-nav [role="radiogroup"] {{ width:100%; }}
.st-key-nav [role="radiogroup"], .st-key-pills [role="radiogroup"] {{ display:flex; flex-wrap:wrap; gap:.35rem; padding:.35rem;
  background: rgba(18,34,58,.85); border:1px solid var(--bd); border-radius:16px; backdrop-filter: blur(8px); }}
.st-key-nav [role="radiogroup"] label, .st-key-pills [role="radiogroup"] label {{ margin:0 !important; padding:.6rem 1.05rem; border-radius:12px;
  cursor:pointer; transition: background .18s, transform .18s, box-shadow .18s; padding:.5rem .7rem; flex:1 1 auto; justify-content:center; }}
.st-key-nav [role="radiogroup"] label > div > div:first-child, .st-key-pills [role="radiogroup"] label > div > div:first-child {{ display:none; }}
.st-key-nav [role="radiogroup"] label p {{ font-size:.94rem; font-weight:600; color: var(--mu); white-space:nowrap; }}
.st-key-pills [role="radiogroup"] label p {{ font-size:.92rem; font-weight:600; color: var(--mu); }}
.st-key-nav [role="radiogroup"] label:hover, .st-key-pills [role="radiogroup"] label:hover {{ background: rgba(255,255,255,.07); transform: translateY(-1px); }}
.st-key-nav [role="radiogroup"] label[data-selected="true"], .st-key-pills [role="radiogroup"] label[data-selected="true"] {{
  background: linear-gradient(135deg, var(--ac), var(--ac2)); box-shadow: 0 6px 18px rgba(242,140,56,.35); }}
.st-key-nav [role="radiogroup"] label[data-selected="true"] p, .st-key-pills [role="radiogroup"] label[data-selected="true"] p {{ color:#fff; }}
.st-key-pills {{ max-width: 560px; }}
.st-key-pills [role="radiogroup"] label {{ flex: 0 1 auto !important; }}

/* ---- hero ---- */
.hero {{ position:relative; overflow:hidden; display:flex; gap:1.1rem; align-items:center; padding:1.35rem 1.5rem; margin:1rem 0 1.1rem;
  border-radius:20px; border:1px solid var(--bd); animation: rise .35s ease-out;
  background: linear-gradient(120deg, rgba(51,140,237,.20), rgba(18,34,58,.92) 45%, rgba(242,140,56,.16)); }}
.hero::after {{ content:""; position:absolute; right:-60px; top:-60px; width:220px; height:220px; border-radius:50%;
  background: radial-gradient(circle, rgba(242,140,56,.28), transparent 70%); }}
.hero .ic {{ flex:0 0 auto; width:58px; height:58px; border-radius:16px; display:grid; place-items:center; font-size:1.8rem;
  background: rgba(255,255,255,.07); border:1px solid var(--bd); }}
.hero h1 {{ margin:0; padding:0; font-size:1.75rem; font-weight:750; color: var(--tx); }}
.hero p {{ margin:.25rem 0 0; color: var(--mu); font-size:1.0rem; max-width: 900px; }}
.hero b {{ color: var(--tx); }}

/* ---- KPI cards ---- */
.kpi-grid {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: .9rem; margin: .2rem 0 1rem; }}
.kpi {{ position:relative; padding:1.05rem 1.15rem 1rem; border-radius:18px; background: linear-gradient(160deg, var(--s2), var(--s1));
  border:1px solid var(--bd); transition: transform .2s, box-shadow .2s, border-color .2s; animation: rise .4s ease-out both; }}
.kpi:hover {{ transform: translateY(-3px); box-shadow: 0 14px 30px rgba(0,0,0,.35); border-color: rgba(255,255,255,.18); }}
.kpi::before {{ content:""; position:absolute; left:0; top:14px; bottom:14px; width:4px; border-radius:0 4px 4px 0; background: var(--tone, var(--blue)); }}
.kpi .top {{ display:flex; align-items:center; gap:.55rem; color: var(--mu); font-size:.92rem; font-weight:600; }}
.kpi .icon {{ width:34px; height:34px; border-radius:10px; display:grid; place-items:center; font-size:1.05rem;
  background: color-mix(in srgb, var(--tone, var(--blue)) 18%, transparent); }}
.kpi .val {{ margin-top:.55rem; font-size: clamp(1.55rem, 2.2vw, 2.15rem); font-weight:750; color: var(--tx); white-space:nowrap; letter-spacing:-.01em; }}
.kpi .val small {{ font-size:.95rem; font-weight:600; color: var(--mu); margin-left:.3rem; }}
.kpi .sub {{ margin-top:.2rem; font-size:.9rem; color: var(--mu); }}
.kpi .sub b {{ color: var(--tone, var(--tx)); }}
.tip {{ position:relative; margin-left:auto; width:20px; height:20px; border-radius:50%; display:grid; place-items:center; cursor:help;
  font-size:.72rem; font-weight:700; color: var(--mu); border:1px solid var(--bd); }}
.tip:hover::after {{ content: attr(data-tip); position:absolute; z-index:50; right:-6px; top:28px; width: 290px; padding:.7rem .8rem; border-radius:12px;
  background:#0A1424; border:1px solid rgba(255,255,255,.16); color: var(--tx); font-size:.84rem; font-weight:400; line-height:1.45;
  box-shadow: 0 12px 30px rgba(0,0,0,.5); white-space: normal; }}

/* ---- status banner ---- */
.banner {{ display:flex; gap:1rem; align-items:center; padding:1rem 1.2rem; border-radius:16px; margin:.2rem 0 1rem; border:1px solid var(--bd);
  background: linear-gradient(90deg, color-mix(in srgb, var(--tone) 22%, transparent), rgba(18,34,58,.6)); animation: rise .4s ease-out; }}
.banner .big {{ flex:0 0 auto; min-width:104px; text-align:center; padding:.5rem .7rem; border-radius:14px; background: rgba(0,0,0,.22);
  font-size:1.6rem; font-weight:800; color: var(--tone); }}
.banner .big small {{ display:block; font-size:.72rem; font-weight:600; color: var(--mu); letter-spacing:.06em; text-transform:uppercase; }}
.banner .txt {{ color: var(--tx); font-size:1.02rem; line-height:1.5; }}

/* ---- cards / lists ---- */
.card-title {{ display:flex; align-items:center; gap:.5rem; font-weight:700; font-size:1.08rem; margin-bottom:.6rem; color: var(--tx); }}
.todo {{ display:flex; gap:.8rem; padding:.85rem .9rem; border-radius:14px; background: rgba(255,255,255,.035); border:1px solid var(--bd);
  margin-bottom:.6rem; transition: background .2s; }}
.todo:hover {{ background: rgba(255,255,255,.06); }}
.todo .bar {{ flex:0 0 5px; border-radius:4px; background: var(--tone); }}
.todo .h {{ font-weight:700; color: var(--tx); }} .todo .m {{ color: var(--mu); font-size:.93rem; margin-top:.15rem; }}
.todo .m b {{ color: var(--tx); font-weight:600; }}
.badge {{ display:inline-flex; align-items:center; gap:.3rem; padding:.12rem .55rem; border-radius:999px; font-size:.78rem; font-weight:700;
  color:#0B1626; background: var(--tone); margin-right:.35rem; }}
.badge.ghost {{ background: transparent; color: var(--mu); border:1px solid var(--bd); }}
.info-grid {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(220px,1fr)); gap:.7rem; margin:.3rem 0 .8rem; }}
.info-grid .cell {{ padding:.75rem .85rem; border-radius:12px; background: rgba(255,255,255,.04); border:1px solid var(--bd); }}
.info-grid .cell span {{ display:block; font-size:.76rem; letter-spacing:.08em; text-transform:uppercase; color: var(--ac); font-weight:700; margin-bottom:.2rem; }}
.info-grid .cell div {{ color: var(--tx); font-size:.95rem; line-height:1.45; }}
.steps {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(175px,1fr)); gap:.8rem; margin:.4rem 0 1.1rem; }}
.step {{ position:relative; padding:1rem 1.05rem; border-radius:16px; background: linear-gradient(160deg, var(--s2), var(--s1)); border:1px solid var(--bd);
  transition: transform .2s, border-color .2s; }}
.step:hover {{ transform: translateY(-3px); border-color: rgba(242,140,56,.5); }}
.step .n {{ font-size:1.6rem; font-weight:800; color: var(--ac); }} .step .t {{ font-weight:700; color: var(--tx); margin:.1rem 0 .25rem; }}
.step .d {{ color: var(--mu); font-size:.92rem; line-height:1.45; }}
.scen {{ position:relative; padding:1.1rem 1.15rem; border-radius:18px; border:1px solid var(--bd); background: linear-gradient(160deg, var(--s2), var(--s1));
  transition: transform .2s, box-shadow .2s; height:100%; }}
.scen:hover {{ transform: translateY(-3px); box-shadow: 0 14px 30px rgba(0,0,0,.35); }}
.scen.main {{ border-color: rgba(0,168,136,.7); box-shadow: 0 0 0 1px rgba(0,168,136,.35) inset; }}
.scen .lbl {{ color: var(--mu); font-weight:700; font-size:.82rem; letter-spacing:.08em; text-transform:uppercase; }}
.scen .v {{ font-size:2rem; font-weight:800; color: var(--tx); margin:.2rem 0; white-space:nowrap; }} .scen .v small {{ font-size:.9rem; color: var(--mu); }}
.scen .s {{ color: var(--teal); font-weight:700; }} .scen .d {{ color: var(--mu); font-size:.88rem; margin-top:.35rem; line-height:1.45; }}
.result {{ padding:1.4rem 1.5rem; border-radius:20px; border:1px solid rgba(0,168,136,.45);
  background: linear-gradient(140deg, rgba(0,168,136,.22), rgba(18,34,58,.9)); animation: rise .35s ease-out; }}
.result .lbl {{ color: var(--mu); font-size:.92rem; }} .result .v {{ font-size: clamp(2rem, 3.4vw, 2.9rem); font-weight:800; color:#fff; white-space:nowrap; }}
.result .row {{ display:flex; gap:.6rem; flex-wrap:wrap; margin-top:.6rem; }}
.foot {{ color: var(--mu); font-size:.86rem; line-height:1.5; margin-top:.4rem; }}

/* ---- streamlit widgets ---- */
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {{ border-radius:18px; }}
.stButton > button, .stDownloadButton > button {{ border-radius:12px; min-height:2.7rem; font-weight:650; transition: transform .15s, box-shadow .15s; }}
.stButton > button:hover, .stDownloadButton > button:hover {{ transform: translateY(-1px); box-shadow: 0 8px 18px rgba(0,0,0,.35); }}
.stButton > button[kind="primary"] {{ background: linear-gradient(135deg, var(--ac), var(--ac2)); border:0; }}
[data-testid="stExpander"] details {{ border-radius:16px; border:1px solid var(--bd); background: rgba(18,34,58,.75); transition: border-color .2s; }}
[data-testid="stExpander"] details:hover {{ border-color: rgba(255,255,255,.2); }}
[data-testid="stExpander"] summary p {{ font-size:1rem; }}
[class*="st-key-sev_kritik"] [data-testid="stExpander"] details {{ border-left: 5px solid var(--crit); }}
[class*="st-key-sev_yuksek"] [data-testid="stExpander"] details {{ border-left: 5px solid var(--high); }}
[class*="st-key-sev_orta"] [data-testid="stExpander"] details {{ border-left: 5px solid var(--mid); }}
[class*="st-key-sev_melumat"] [data-testid="stExpander"] details {{ border-left: 5px solid #7F8EA3; }}
[class*="st-key-sq"] button {{ border-radius:999px; background: rgba(255,255,255,.04); text-align:left; }}
[data-testid="stChatMessage"] {{ border-radius:16px; border:1px solid var(--bd); background: rgba(18,34,58,.7); padding: .9rem 1rem; animation: rise .3s ease-out; }}
[class*="st-key-msg_user"] [data-testid="stChatMessage"] {{ background: linear-gradient(90deg, rgba(242,140,56,.18), rgba(18,34,58,.6)); border-color: rgba(242,140,56,.35); margin-left: 12%; }}
[class*="st-key-msg_assistant"] [data-testid="stChatMessage"] {{ border-left: 4px solid var(--teal); margin-right: 4%; }}
[data-testid="stPlotlyChart"] {{ border-radius:18px; border:1px solid var(--bd); background: linear-gradient(160deg, rgba(26,47,77,.75), rgba(18,34,58,.75));
  padding:.5rem .6rem .2rem; }}
[data-testid="stDataFrame"] {{ border-radius:14px; overflow:hidden; }}
[data-testid="stCode"] pre {{ border-radius:12px; }}

/* ---- overview: the date range sits right next to the period pills ---- */
.st-key-ovdate {{ max-width:320px; }}
/* ---- floating assistant: round button + window (bottom right) ---- */
.st-key-fab_closed, .st-key-fab_open {{ position:fixed !important; right:26px; bottom:26px; width:66px !important; height:66px; z-index:1002; }}
.st-key-fab_closed [data-testid="stButton"], .st-key-fab_open [data-testid="stButton"] {{ width:66px; }}
.st-key-fab_closed button, .st-key-fab_open button {{ position:relative; width:66px !important; height:66px !important; min-height:66px !important;
  padding:0 !important; border-radius:50% !important; border:0 !important; font-size:0 !important; color:transparent !important;
  background: radial-gradient(circle at 30% 22%, #FFC08A 0%, var(--ac) 42%, var(--ac2) 100%) !important;
  box-shadow: 0 12px 30px rgba(231,102,36,.55), inset 0 2px 5px rgba(255,255,255,.4); transition: transform .2s, box-shadow .2s; }}
.st-key-fab_closed button p, .st-key-fab_open button p {{ display:none; }}
.st-key-fab_closed button::before, .st-key-fab_open button::before {{ content:''; position:absolute; inset:0; background-repeat:no-repeat; background-position:center; background-size:36px; }}
.st-key-fab_closed button::before {{ background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><path d='M16 4C9.4 4 4 8.8 4 14.8c0 3.2 1.6 6.1 4.1 8L7 28l5.4-2.9c1.1.3 2.4.5 3.6.5 6.6 0 12-4.8 12-10.8S22.6 4 16 4z' fill='white'/><path d='M17.6 8.2l-6 8.2h4l-1 5.6 6.1-8.3h-4z' fill='%23E76624'/></svg>"); }}
.st-key-fab_open button::before {{ background-size:26px; background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><path d='M8 8l16 16M24 8L8 24' stroke='white' stroke-width='3.6' stroke-linecap='round'/></svg>"); }}
.st-key-fab_closed button::after {{ content:''; position:absolute; inset:-5px; border-radius:50%; border:2px solid rgba(242,140,56,.6); animation: ring 2.6s ease-out infinite; pointer-events:none; }}
@keyframes ring {{ 0% {{ transform:scale(.9); opacity:.9; }} 100% {{ transform:scale(1.4); opacity:0; }} }}
.st-key-fab_closed button:hover, .st-key-fab_open button:hover {{ transform: scale(1.08) rotate(-5deg); box-shadow: 0 16px 36px rgba(231,102,36,.7), inset 0 2px 5px rgba(255,255,255,.4); }}
.st-key-chatwin {{ position:fixed !important; right:26px; bottom:106px; width:min(440px, calc(100vw - 32px)); max-height:calc(100vh - 130px); overflow-y:auto;
  z-index:1001; padding:1rem 1.05rem .8rem; border-radius:22px; border:1px solid rgba(242,140,56,.42);
  background: linear-gradient(170deg, #19314F, #0E1B30); box-shadow: 0 28px 70px rgba(0,0,0,.65), 0 0 0 1px rgba(255,255,255,.04); animation: pop .22s ease-out; gap:.55rem; }}
@keyframes pop {{ from {{ opacity:0; transform: translateY(14px) scale(.97); }} to {{ opacity:1; transform:none; }} }}
.cw-title {{ display:flex; gap:.65rem; align-items:center; }}
.cw-title .logo {{ width:40px; height:40px; border-radius:13px; display:grid; place-items:center; font-size:1.25rem; flex:none;
  background: linear-gradient(135deg, var(--ac), var(--ac2)); box-shadow: 0 6px 16px rgba(231,102,36,.4); }}
.cw-title b {{ display:block; font-size:1.02rem; }}
.cw-title span {{ color:var(--mu); font-size:.8rem; }}
.cw-hint {{ color:var(--mu); font-size:.8rem; }}
.cw-empty {{ text-align:center; padding:.4rem .4rem .2rem; color:var(--mu); font-size:.9rem; line-height:1.4; }}
.cw-empty b {{ display:block; color:var(--tx); font-size:1.05rem; margin-bottom:.2rem; }}
.st-key-chat_close button {{ border-radius:50%; width:2.3rem; min-height:2.3rem; padding:0; }}
.st-key-chatwin [data-testid="stChatMessage"] {{ padding:.7rem .8rem; }}
.st-key-chatwin [class*="st-key-msg_user"] [data-testid="stChatMessage"] {{ margin-left:8%; }}
.st-key-chatwin [class*="st-key-msg_assistant"] [data-testid="stChatMessage"] {{ margin-right:0; }}
.st-key-chatwin [data-testid="stExpander"] details {{ background: rgba(255,255,255,.03); }}
.st-key-chatwin [class*="st-key-sq"] button {{ min-height:2.05rem; padding:.2rem .8rem; font-size:.85rem; font-weight:560; }}
.st-key-chatmsgs [data-testid="stVerticalBlock"] {{ gap:.45rem; }}
</style>""", unsafe_allow_html=True)


# ---------------- small HTML helpers ----------------
def html_block(s: str):
    st.markdown(s, unsafe_allow_html=True)


def tip(text: str) -> str:
    return f'<span class="tip" data-tip="{esc(text)}">i</span>' if text else ''


def kpi(icon: str, label: str, value: str, sub: str = '', tone: str = C_ACTUAL, help: str = '', unit: str = '') -> str:
    u = f'<small>{esc(unit)}</small>' if unit else ''
    return (f'<div class="kpi" style="--tone:{tone}"><div class="top"><span class="icon">{icon}</span><span>{esc(label)}</span>'
            f'{tip(help)}</div><div class="val">{esc(value)}{u}</div><div class="sub">{sub}</div></div>')


def kpi_row(cards):
    html_block('<div class="kpi-grid">' + ''.join(cards) + '</div>')


def hero(icon: str, title: str, intro: str):
    html_block(f'<div class="hero"><div class="ic">{icon}</div><div><h1>{esc(title)}</h1><p>{intro}</p></div></div>')


def banner(tone: str, big: str, small: str, text: str):
    html_block(f'<div class="banner" style="--tone:{tone}"><div class="big">{esc(big)}<small>{esc(small)}</small></div>'
               f'<div class="txt">{text}</div></div>')


def style_fig(fig, title: str, height: int, unified: bool = True):
    fig.update_layout(template='plotly_dark', paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', height=height, separators=', ',
                      font=dict(family='Segoe UI, system-ui, sans-serif', size=14, color=MUTED),
                      title=dict(text=title, font=dict(size=17, color=TEXT), x=0.01, y=0.97),
                      hovermode='x unified' if unified else 'closest',
                      hoverlabel=dict(bgcolor='#0A1424', bordercolor='rgba(255,255,255,0.2)', font=dict(color=TEXT, size=14)),
                      legend=dict(orientation='h', y=1.0, yanchor='bottom', x=0.01, bgcolor='rgba(0,0,0,0)', font=dict(color=TEXT)),
                      margin=dict(l=8, r=8, t=78, b=8))
    fig.update_xaxes(gridcolor=GRID, linecolor='rgba(255,255,255,0.15)', showspikes=True, spikecolor=MUTED, spikethickness=1,
                     spikedash='dot', spikemode='across')
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor='rgba(255,255,255,0.15)', tickformat=',.0f')
    return fig


# ---------------- analysis (cached) ----------------
@st.cache_resource(show_spinner='Binanın normal istehlakı öyrənilir, israf axtarılır…')
def result_for(fid: str, name: str, building: str, _raw: bytes):
    """Full pipeline Result, once per (file, building): shared by the pages, query.py and the AI assistant."""
    # one temp file per distinct upload, so concurrent users never overwrite each other
    path = os.path.join(tempfile.gettempdir(), 'enerjigoz_' + fid[:16] + os.path.splitext(name)[1].lower())
    with open(path, 'wb') as f:
        f.write(_raw)
    return pipeline.run(path, building)


@st.cache_data(show_spinner=False)
def analyse(fid: str, name: str, building: str, _raw: bytes):
    r = result_for(fid, name, building, _raw)
    hourly = r.df.copy()
    hourly['base'] = r.bl.predict(hourly)
    alerts = r.alerts.copy()
    for c in ('start', 'alarm', 'end', 'diagnosis_day'):
        alerts[c] = pd.to_datetime(alerts[c])
    wk = {k: v for k, v in r.weekend.items() if k != 'daily_kwh'}
    reg = baseline.regime_of(r.df)
    excl = {}
    for k, ex in r.bl.excluded.items():
        seg = 'WH' if k == 'WH' else 'OFF'
        near = {pd.Timestamp(d) + pd.Timedelta(days=j) for ep in (r.episodes or []) if ep.seg == seg
                for d in ep.days for j in (-1, 0, 1)}
        excl[k] = dict(excluded=len(ex), days=int(r.df[reg == k].date.nunique()),
                       near_episode=sum(pd.Timestamp(d) in near for d in ex))
    return alerts, r.daily, r.summary, r.per_episode, wk, r.bl.metrics, \
        {k: m.coef | {'sigma': m.sigma} for k, m in r.bl.models.items()}, hourly, list(r.df.attrs.get('notes', [])), r.baseload, \
        excl, baseline.work_hours(r.df), list(r.bl.capped)


# ---------------- sidebar: data, demo date, settings ----------------
PAGES = ['🏠 Ümumi vəziyyət', '🔔 Xəbərdarlıqlar', '📅 Hadisələr tarixçəsi', '💰 Qənaət', '⚙️ Texniki məlumat']
st.sidebar.markdown('<div class="side-brand"><div class="logo">⚡</div><div><b>EnerjiGöz</b>'
                    '<span>İsrafı tapır → səbəbini deyir → qarşısını alır</span></div></div>', unsafe_allow_html=True)
st.sidebar.markdown('<div class="side-sec">Bina məlumatları</div>', unsafe_allow_html=True)
up = st.sidebar.file_uploader('Bina məlumatları (.xlsx / .csv)', type=['xlsx', 'csv'],
                              help='Saatlıq elektrik istehlakı, hava temperaturu və binadakı insan sayı olan fayl.')
building = st.sidebar.text_input('Binanın adı', 'A binası')
if up is not None:
    raw, name = up.getvalue(), up.name
else:
    with open(SAMPLE, 'rb') as f:
        raw, name = f.read(), os.path.basename(SAMPLE)
    st.sidebar.caption('📁 Nümunə: hakaton məlumatları (A binası, 2025-ci il)')
fid = hashlib.sha1(raw).hexdigest()

try:
    alerts, daily, summary, per_ep, weekend, metrics, coefs, hourly, notes, baseload, excl, wh, capped = analyse(fid, name, building, raw)
    r = result_for(fid, name, building, raw)
except ValueError as e:                     # unreadable / too-short file: say what is wrong instead of a stack trace
    st.error(f'Fayl oxunmadı: {e}')
    st.stop()
days = sorted(hourly.date.dt.date.unique())
st.sidebar.markdown('<div class="side-sec">Nümayiş</div>', unsafe_allow_html=True)
demo = st.sidebar.checkbox('🎬 Nümayiş rejimi (ili günbəgün oynat)', value=True,
                           help='Yalnız nümayiş üçün: keçmiş ili gün-gün "yenidən oynadır" ki, sistemin həmin gün nə '
                                'bildiyini görəsiniz. Söndürüləndə məlumatın son günü göstərilir.')
if demo:
    today = st.sidebar.select_slider('📅 Nümayiş: "bu gün" hansı tarixdir', options=days, value=days[-1],
                                     format_func=lambda d: d.strftime('%d.%m.%Y'),
                                     help='Sistemin həmin gün nə bildiyini və nə göstərdiyini görmək üçün tarixi dəyişin.')
else:
    today = days[-1]
today = pd.Timestamp(today)
show_minor = st.sidebar.checkbox('Kiçik siqnalları da göstər', value=False,
                                 help='250 kVt·saatdan kiçik artıq istehlak halları. Adətən diqqət tələb etmir. «Xəbərdarlıqlar» bölməsində bunlar həmişə '
                                      'siyahıdadır (ciddilik süzgəci ilə gizlədilə bilər).')
for n in notes:
    st.sidebar.warning(n, icon='ℹ️')


def _save_secret(name: str, key: str):
    """Save the typed value into the code file enerjigoz/keys.py (button callback, runs before the widget is rebuilt)."""
    ok = secrets_store.save(name, st.session_state.get(key, ''))
    st.session_state[f'msg_{name}'] = 'ok' if ok else 'bad'
    if ok:
        st.session_state[key] = ''


def _forget(name: str, key: str):
    """Empty the value in the code file and clear the field."""
    st.session_state[f'msg_{name}'] = 'del' if secrets_store.delete(name) else 'bad'
    st.session_state[key] = ''


def secret_input(label: str, env_value: str, kind: str, name: str, **kw) -> str:
    """Secret field, never pre-filled. The value lives in the code (enerjigoz/keys.py), so anyone who opens the zip
    already has it; typing a new value and pressing "Yadda saxla" rewrites that file. Priority: typed > code > environment."""
    key = f'secret_{name}'
    saved = secrets_store.get(name)
    typed = st.text_input(f'{label} — yeni dəyər', value='', key=key, **kw).strip()
    st.button('💾 Yadda saxla', key=f'save_{name}', on_click=_save_secret, args=(name, key), disabled=not typed,
              use_container_width=True)
    st.button('🗑 Koddan sil', key=f'forget_{name}', on_click=_forget, args=(name, key), disabled=not saved,
              use_container_width=True)
    msg = st.session_state.pop(f'msg_{name}', '')
    if msg == 'ok':
        st.success(f'{kind} koda yazıldı (enerjigoz/keys.py).')
    elif msg == 'del':
        st.info(f'{kind} koddan silindi.')
    elif msg == 'bad':
        st.warning('Yadda saxlamaq alınmadı (dəyər yararsızdır və ya fayla yazmaq mümkün deyil).')
    if saved:
        t = secrets_store.tail(name)
        st.caption(f'✅ {kind} kodda yazılıb' + (f' (…{t})' if t else '') + ' — hər açılışda avtomatik işləyir.')
    elif env_value:
        st.caption(f'✅ {kind} sistem ayarlarından götürülüb.')
    else:
        st.caption(f'{kind} yazılmayıb.')
    return typed or saved or env_value or ''


st.sidebar.markdown('<div class="side-sec">Ayarlar</div>', unsafe_allow_html=True)
st.sidebar.subheader('⚙️ Administrator ayarları')
env_token, env_chat = notify.config()
with st.sidebar.expander('📨 Telegram (operatorun telefonu)', expanded=False):
    st.caption('@BotFather → /newbot → token. Operator bota /start yazır. «Yadda saxla» token və ID-ni koda '
               '(enerjigoz/keys.py) yazır, ekranda göstərilmir. İnternet lazımdır.')
    tg_token = secret_input('Bot tokeni', env_token, 'Token', 'telegram_token', type='password')
    tg_chat = secret_input('Administrator chat ID-ləri (vergüllə)', env_chat, 'Chat ID-lər', 'telegram_chat', type='password',
                           help='Mesaj yalnız bu ID-lərə gedir; bota /start yazan başqa adamlar heç nə almır.')
    b1, b2 = st.columns(2)
    if b1.button('Chat ID tap', disabled=not tg_token):
        ids, err = notify.chat_ids(tg_token)
        for cid, nm in ids:
            st.code(f'{cid}  ({nm})', language=None)
        if err:
            st.warning(err)
    if b2.button('Test mesajı', disabled=not (tg_token and tg_chat)):
        ok, info = notify.send(f'✅ EnerjiGöz — {building}: Telegram bağlantısı işləyir.', tg_token, tg_chat)
        (st.success if ok else st.error)(f'Test mesajı: {info}')
tg_ready = bool(tg_token and tg_chat)

AUTO_MODEL = '🤖 Avtomatik seçim'
ai_key, ai_model = '', ''
with st.sidebar.expander('🤖 Süni intellekt köməkçisi (Gemini)', expanded=False):
    if assistant is None:
        st.caption('Köməkçi modulu hazırlanır.')
    else:
        env_key, env_model = assistant.config()
        st.caption('Açarı pulsuz əldə edin: aistudio.google.com → Get API key. «Yadda saxla» açarı koda '
                   '(enerjigoz/keys.py) yazır, ekranda göstərilmir. Açar olmadan köməkçi sadə suallara oflayn cavab verir.')
        st.caption('Dövlət qurumunda istehsal rejimində: ödənişli (məlumatla öyrətmə olmayan) rejim və ya qurumun öz '
                   'serverində açıq model.')
        ai_key = secret_input('Gemini API açarı', env_key, 'Açar', 'gemini_key', type='password')
        if st.button('📋 Modellərin siyahısını göstər', disabled=not ai_key, use_container_width=True,
                     help='Açarınızla istifadə oluna bilən Gemini modellərini Google-dan alır (yalnız siyahı, sual göndərilmir).'):
            try:
                names, err = assistant.list_models(ai_key)
            except Exception as e:                   # noqa: BLE001 — never show a raw trace (it could contain the key)
                names, err = [], f'Yoxlama alınmadı: {type(e).__name__}'
            if err:
                st.error(str(err).replace(ai_key, '***'))
            elif not names:
                st.warning('Bu açarla istifadə oluna bilən model tapılmadı.')
            else:
                st.session_state['ai_model_list'] = list(names)
                st.session_state['ai_model_picked'] = assistant.pick_model(names)
                st.session_state['ai_model_choice'] = AUTO_MODEL
        names = st.session_state.get('ai_model_list') or []
        if names:
            auto = st.session_state.get('ai_model_picked', '')
            st.selectbox(f'Model ({len(names)} model var)', [AUTO_MODEL, *names], key='ai_model_choice',
                         help=f'«{AUTO_MODEL}» — sistem pulsuz limiti ən böyük olan modeli özü seçir'
                              + (f' (indi: {auto}).' if auto else '.') + ' İstəsəniz siyahıdan özünüz seçin.')
            choice = st.session_state.get('ai_model_choice', AUTO_MODEL)
            ai_model = '' if choice == AUTO_MODEL else choice
            st.caption(f'İstifadə olunan model: **{ai_model or auto or "avtomatik"}**')
        elif env_model:
            ai_model = env_model
            st.caption(f'Model: {env_model} (sistem ayarından). Siyahını göstərib başqasını seçə bilərsiniz.')
        else:
            st.caption('Model avtomatik seçilir. Siyahını göstərib özünüz seçə bilərsiniz.')


def tg_button(col, text: str, key: str):
    """Xəbərdarlığı Telegram-a göndərən düymə; qurulmayıbsa necə qurulacağını deyir."""
    if col.button('📨 Telegram-a göndər', key=key, width='stretch'):
        if not tg_ready:
            st.info('Telegram qurulmayıb: sol paneldə "⚙️ Administrator ayarları → 📨 Telegram" bölməsinə bot tokeni '
                    'və chat ID yazın.')
        else:
            ok, info = notify.send(text, tg_token, tg_chat)
            (st.success if ok else st.error)(f'Telegram: {info}')


LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'outputs', 'operator_log.csv')
st.session_state.setdefault('ops', {})


def record(key: str, action: str, row: dict):
    """Operatorun qərarı: yadda saxla (bu sessiya) və jurnala yaz (outputs/operator_log.csv)."""
    ops = st.session_state['ops']
    st.session_state['last_op'] = key            # keep this alert open after the rerun
    if action == 'undo':
        ops.pop(key, None)
    elif key in ops and ops[key]['action'] == action:
        return                                   # artıq qeyd olunub: ikinci klik heç nə dəyişmir
    else:
        no = f"İS-{row['alarm']:%y%m%d}-{row['seg']}" if action == 'order' else ''
        ops[key] = {'action': action, 'no': no, 'time': pd.Timestamp.now().strftime('%d.%m.%Y %H:%M')}
    entry = pd.DataFrame([{'vaxt': pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S'), 'bina': row['building'],
                           'xəbərdarlıq_tarixi': f"{row['alarm']:%Y-%m-%d}", 'hissə': row['seg'], 'səbəb': row['title'],
                           'əməliyyat': {'order': 'iş sifarişi açıldı', 'fp': 'yanlış siqnal', 'undo': 'geri alındı'}[action],
                           'sifariş_no': ops.get(key, {}).get('no', ''), 'məsul': row['owner']}])
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        entry.to_csv(LOG, mode='a', header=not os.path.exists(LOG), index=False, encoding='utf-8-sig')
    except OSError:
        ops.setdefault('_log_error', True)


def ops_buttons(c1, c2, a):
    """'Qəbul et' və 'Yanlış siqnal' düymələri: nəticə dərhal görünür və jurnala yazılır."""
    key = f'{a.alarm:%Y%m%d}{a.seg}'
    row = {'alarm': a.alarm, 'seg': a.seg, 'building': a.building, 'title': a.title, 'owner': CATALOG[a.code]['owner']}
    op = st.session_state['ops'].get(key)
    if op is None:
        c1.button('✅ Qəbul et, iş sifarişi aç', key=f'ok{key}', on_click=record, args=(key, 'order', row), type='primary',
                  width='stretch')
        c2.button('↩ Yanlış siqnal', key=f'fp{key}', on_click=record, args=(key, 'fp', row), width='stretch')
        return
    c1.button('↺ Geri al', key=f'undo{key}', on_click=record, args=(key, 'undo', row), width='stretch')
    if op['action'] == 'order':
        st.success(f"🛠 İş sifarişi {op['no']} açıldı ({op['time']}). Məsul: {row['owner']}. "
                   f"Status: icrada. Tədbirdən {diagnose_escalate} gün sonra israf davam edərsə, avtomatik eskalasiya.")
    else:
        st.info(f"↩ Operator bu xəbərdarlığı yanlış siqnal kimi qeyd etdi ({op['time']}). "
                "Rəy jurnalda saxlanılır: sistemin hansı siqnallarda səhv etdiyini ölçmək üçün.")
    if st.session_state['ops'].get('_log_error'):
        st.caption('Jurnal faylına yazmaq mümkün olmadı (qovluq yazmağa bağlıdır); qərar yalnız bu sessiyada saxlanılır.')


def op_tag(a) -> str:
    op = st.session_state['ops'].get(f'{a.alarm:%Y%m%d}{a.seg}')
    return '' if op is None else (f" · 🛠 {op['no']}" if op['action'] == 'order' else ' · ↩ yanlış siqnal')


def code_as_of(a) -> str:
    """Diagnosis known on `today` (the initial one until the trend confirmed the final cause)."""
    return a.code if (today >= a.diagnosis_day or a.code_initial == a.code) else a.code_initial


# ---------------- what was known on "today" (shared by pages 1 and 2) ----------------
seen = alerts[alerts.alarm <= today].copy()
# everything shown is what was known on `today`: waste so far and severity from it (not the episode's final total)
seen['so_far'] = [daily[(daily.seg == a.seg) & daily.date.between(a.start, min(a.end, today))].excess.clip(lower=0).sum()
                  for a in seen.itertuples()]
seen['sev_now'] = [diag_severity(x) for x in seen.so_far]
seen_all = seen.copy()          # the alerts page always lists every alert (small ones included) and filters them itself
if not show_minor:
    seen = seen[seen.sev_now != 'məlumat']
open_eps = seen[seen.end >= today]

# ---------------- top bar + navigation ----------------
live = (f'<span class="chip demo"><span class="dot"></span>Nümayiş: {today:%d.%m.%Y}</span>' if demo and today < pd.Timestamp(days[-1])
        else f'<span class="chip"><span class="dot"></span>Son məlumat: {today:%d.%m.%Y}</span>')
html_block(f'<div class="topbar"><div class="brand"><div class="logo">⚡</div><div><b>EnerjiGöz</b>'
           f'<span>Enerji israfının idarəetmə paneli</span></div></div><div class="chips">'
           f'<span class="chip">🏢 {esc(building)}</span><span class="chip">📈 {len(days)} gün məlumat</span>'
           f'<span class="chip">🔔 {len(open_eps)} açıq hal</span>{live}</div></div>')
with st.container(key='nav'):
    page = st.radio('Bölmələr', PAGES, key='page', horizontal=True, label_visibility='collapsed')


# ---------------- page 1: overview ----------------
def page_overview():
    hero('🏠', 'Ümumi vəziyyət', f'Binanın <b>{today:%d.%m.%Y}</b> tarixinə olan vəziyyəti: bu gün normadan nə qədər çox '
                                 'enerji işlənib, hansı israf halları açıqdır və nə etmək lazımdır.')
    d_today = daily[daily.date == today]
    ytd = daily[daily.date <= today]
    waste_ytd = ytd.excess.clip(lower=0)[ytd.z > 2].sum()
    ex, base = d_today.excess.sum(), d_today.base.sum()
    pct = ex / max(base, 1) * 100
    wk_year = weekend['excess_kwh_year'] if weekend.get('days') and weekend.get('gap_kw', 0) >= 0.5 else 0
    wk_note = (f'Həftə sonu gecələrinin təkrarlanan israfı (≈{fmt(wk_year)} kVt·saat/il) buraya daxil deyil — o, '
               '«Hadisələr tarixçəsi» bölməsində ayrıca göstərilir.' if wk_year > 0 else
               'Həftə sonu gecələrinin təkrarlanan israfı ayrıca yoxlanılır («Hadisələr tarixçəsi» bölməsi).')
    significant = bool((d_today.z > 2).any())
    tone_today = SEV_COLOR['kritik'] if significant and ex > 0 else ('#1FBF6A' if ex <= 0 else C_ACTUAL)
    kpi_row([
        kpi('⚡', 'Bu gün normadan fərq', ('+' if ex > 0 else '') + fmt(ex), f'<b>{pct:+.0f}%</b> normaya görə', tone_today,
            H_KWH + ' ' + H_NORMAL, 'kVt·saat'),
        kpi('🔥', 'Açıq israf halları', str(len(open_eps)), 'bu gün də davam edir' if len(open_eps) else 'hamısı bağlanıb',
            SEV_COLOR['yüksək'] if len(open_eps) else '#1FBF6A', H_EPISODE + ' "Açıq" — israf bu gün də davam edir.'),
        kpi('📉', 'Aşkarlanan israf (ilin əvvəlindən)', fmt(waste_ytd), f'<b>≈{fmt(waste_ytd * savings.TARIFF_AZN_PER_KWH)} AZN</b> itki',
            SEV_COLOR['kritik'], 'Normadan statistik olaraq əhəmiyyətli çox olan günlərin artıq istehlakı. ' + wk_note + ' ' + H_KWH,
            'kVt·saat'),
        kpi('🔔', 'Xəbərdarlıq sayı', str(len(seen)), 'məsul şəxslərə göndərilib', ACCENT,
            'Bu tarixə qədər məsul şəxslərə göndərilmiş xəbərdarlıqlar. ' + H_SEV),
    ])

    if significant and ex > 0:
        banner(SEV_COLOR['kritik'], f'+{pct:.0f}%', 'bu gün', f'<b>Diqqət: bu gün bina normadan {pct:.0f}% çox enerji işlədir</b> — '
               f'artıq {fmt(ex)} kVt·saat (≈{fmt(ex * savings.TARIFF_AZN_PER_KWH)} AZN). Bu fərq adi gündəlik tərəddüddən böyükdür.')
    elif len(open_eps):
        banner(SEV_COLOR['orta'], f'{pct:+.0f}%', 'bu gün', f'<b>Bu gün istehlak normaya yaxındır</b> ({pct:+.0f}%), amma '
               f'{len(open_eps)} israf halı hələ bağlanmayıb. Aşağıdakı «Nə etməli?» siyahısına baxın.')
    elif ex > 0:
        banner('#1FBF6A', f'{pct:+.0f}%', 'bu gün', f'<b>Bu gün bina normal işləyir.</b> Normadan fərq ({pct:+.0f}%) adi gündəlik '
               'tərəddüd həddindədir.')
    else:
        banner('#1FBF6A', f'{pct:+.0f}%', 'bu gün', f'<b>Bu gün bina normal işləyir</b> (normadan {abs(pct):.0f}% az enerji işlədir).')

    # ---- date range for both charts: quick presets or any dates the user picks (like the history page) ----
    lo, hi = days[0], today.date()
    presets = {'7 gün': 7, '14 gün': 14, '30 gün': 30, '90 gün': 90, 'Bütün il': None}
    st.session_state.setdefault('ov_preset', '14 gün')

    def _custom():                                     # dates picked by hand: no preset is highlighted any more
        st.session_state['ov_preset'] = None

    if st.session_state['ov_preset'] is not None:      # presets follow "today" (also when the demo date moves)
        n = presets[st.session_state['ov_preset']]
        st.session_state['ov_range'] = (lo if n is None else max(lo, hi - dt.timedelta(days=n - 1)), hi)
    else:                                              # custom dates: keep them inside the known period
        cur = tuple(st.session_state.get('ov_range') or (lo, hi))      # a half-picked range has a single date: leave it
        fixed = tuple(min(max(x, lo), hi) for x in cur)
        if fixed != cur:
            st.session_state['ov_range'] = fixed
    c1, c2, _ = st.columns([4.6, 3, 2.4], gap='small', vertical_alignment='bottom')
    with c1, st.container(key='pills'):
        st.radio('Qrafik üçün dövr', list(presets), index=None, key='ov_preset', horizontal=True,
                 help='Hazır dövrlərdən birini seçin və ya yanındakı sahədə istənilən tarix aralığını göstərin.')
    with c2, st.container(key='ovdate'):
        picked = st.date_input('Tarix aralığı', key='ov_range', min_value=lo, max_value=hi, format='DD.MM.YYYY',
                               on_change=_custom, help='Başlanğıc və son tarixi seçin. Qrafiklər dərhal yenilənir.')
    r0, r1 = (picked[0], picked[-1]) if len(picked) else (lo, hi)
    t0, t1 = pd.Timestamp(r0), pd.Timestamp(r1)
    span = (t1 - t0).days + 1
    if len(picked) == 1:
        st.caption('Aralığın son tarixini də seçin; hələlik yalnız bir gün göstərilir.')

    left, right = st.columns([1.75, 1], gap='medium')
    with left:
        win = hourly[(hourly.ts >= t0) & (hourly.ts < t1 + pd.Timedelta(days=1))]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=win.ts, y=win.base, name='Normal istehlak', line=dict(color=C_NORMAL, dash='dash', width=2),
                                 hovertemplate='%{y:.0f} kVt·saat'))
        fig.add_trace(go.Scatter(x=win.ts, y=np.maximum(win.kwh, win.base), fill=None, line=dict(width=0), showlegend=False,
                                 hoverinfo='skip'))
        fig.add_trace(go.Scatter(x=win.ts, y=win.base, fill='tonexty', fillcolor='rgba(220,60,61,0.28)', line=dict(width=0),
                                 name='Artıq (israf)', hoverinfo='skip'))
        fig.add_trace(go.Scatter(x=win.ts, y=win.kwh, name='Faktiki istehlak', line=dict(color=C_ACTUAL, width=2 if span <= 31 else 1.2),
                                 hovertemplate='%{y:.0f} kVt·saat'))
        rng = f'{t0:%d.%m.%Y}' if span == 1 else f'{t0:%d.%m.%Y} – {t1:%d.%m.%Y}'
        style_fig(fig, f'{rng}: hər saatda işlənən enerji, kVt·saat', 400)
        fig.update_xaxes(tickformat='%d.%m %H:%M' if span <= 3 else '%d.%m', hoverformat='%d.%m.%Y, %H:00')
        st.plotly_chart(fig, width='stretch')
        st.caption('Göy xətt — faktiki istehlak, narıncı qırıq xətt — normal istehlak, qırmızı sahə — normadan artıq işlənən enerji. '
                   'Siçanı qrafikin üzərində saxlayın — hər saatın rəqəmi görünür; sahəni seçib böyütmək olar.')
    with right:
        last = daily[(daily.date >= t0) & (daily.date <= t1)].groupby('date').agg(
            excess=('excess', 'sum'), z=('z', 'max')).reset_index()
        colors = [SEV_COLOR['kritik'] if (e > 0 and z > 2) else ('rgba(220,60,61,0.45)' if e > 0 else C_SAVED)
                  for e, z in zip(last.excess, last.z)]
        fig = go.Figure(go.Bar(x=last.date, y=last.excess, marker=dict(color=colors, cornerradius=4 if span <= 120 else 0),
                               hovertemplate='%{x|%d.%m.%Y}<br>%{y:+.0f} kVt·saat<extra></extra>'))
        style_fig(fig, 'Seçilmiş dövr: gündəlik fərq', 400, unified=False)
        fig.update_xaxes(tickformat='%d.%m', showspikes=False)
        fig.update_layout(bargap=0.25 if span <= 120 else 0.05)
        st.plotly_chart(fig, width='stretch')
        st.caption('Qırmızı — normadan çox (tünd: təsadüfi deyil), yaşıl — normadan az.')

    html_block('<div class="card-title">📋 Nə etməli?</div>')
    if open_eps.empty:
        html_block('<div class="todo" style="--tone:#1FBF6A"><div class="bar"></div><div><div class="h">Hazırda açıq israf halı yoxdur.</div>'
                   '<div class="m">Əlavə tədbir tələb olunmur.</div></div></div>')
    for _, a in open_eps.sort_values('alarm', ascending=False).iterrows():
        c = CATALOG[code_as_of(a)]
        html_block(f'<div class="todo" style="--tone:{SEV_COLOR[a.sev_now]}"><div class="bar"></div><div>'
                   f'<div class="h"><span class="badge">{SEV_WORD[a.sev_now]}</span>{esc(c["title"])}</div>'
                   f'<div class="m">{a.start:%d.%m.%Y} tarixindən; indiyədək <b>{fmt(a.so_far)} kVt·saat</b> '
                   f'(≈{fmt(a.so_far * savings.TARIFF_AZN_PER_KWH)} AZN)</div>'
                   f'<div class="m"><b>Nə edilməli:</b> {esc(c["action"])}</div><div class="m"><b>Məsul:</b> {esc(c["owner"])}</div>'
                   f'</div></div>')
    st.caption('Ətraflı məlumat və təsdiq düymələri «🔔 Xəbərdarlıqlar» bölməsindədir.')


# ---------------- page 2: alerts ----------------
def page_alerts():
    hero('🔔', 'Xəbərdarlıqlar', f'<b>{today:%d.%m.%Y}</b> tarixinə qədər məsul şəxslərə göndərilmiş xəbərdarlıqlar. '
                                'Hər birini qəbul edib iş sifarişi aça və ya yanlış siqnal kimi qeyd edə bilərsiniz.')
    allx = seen_all
    n_open, n_closed = int((allx.end >= today).sum()), int((allx.end < today).sum())
    big = allx.loc[allx.so_far.idxmax()] if len(allx) else None
    kpi_row([
        kpi('🔥', 'Açıq', str(n_open), 'israf hələ davam edir', SEV_COLOR['yüksək'] if n_open else '#1FBF6A'),
        kpi('✔️', 'Bağlanıb', str(n_closed), 'israf dayanıb', '#1FBF6A'),
        kpi('🏆', 'Ən böyük hal', fmt(big.so_far) if big is not None else '—',
            f'<b>{esc(CATALOG[code_as_of(big)]["title"])}</b>' if big is not None else 'hələ yoxdur', SEV_COLOR['kritik'],
            'Bu tarixə qədər ən çox enerji itirilən israf halı (indiyədək). ' + H_KWH, 'kVt·saat' if big is not None else ''),
        kpi('🛠', 'Operator qərarı verilib', str(sum(1 for k, v in st.session_state['ops'].items() if not k.startswith('_'))),
            'iş sifarişi və ya yanlış siqnal', ACCENT),
    ])
    st.caption('Ciddilik: 🔴 Kritik — 3 000 kVt·saatdan çox israf · 🟠 Yüksək — 800-dən çox · 🟡 Orta — 250-dən çox. '
               '"Açıq" — israf hələ davam edir, "bağlanıb" — israf dayanıb.')
    if len(allx):
        cnt = allx.sev_now.value_counts()
        st.caption('Cəmi ' + f'**{len(allx)}** xəbərdarlıq: ' + ' · '.join(
            f'{SEV_ICON[k]} {SEV_WORD[k]} **{int(cnt[k])}**' for k in ('kritik', 'yüksək', 'orta', 'məlumat') if k in cnt.index))
    with st.container(key='pills'):
        flt = st.radio('Göstər', ['Hamısı', 'Yalnız açıq', 'Yalnız bağlanmış'], key='alert_filter', horizontal=True,
                       label_visibility='collapsed')
    # filters: category (severity), month, cause. Empty choice = no filter on that field.
    MONTHS_AZ = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'İyun', 'İyul', 'Avqust', 'Sentyabr', 'Oktyabr', 'Noyabr', 'Dekabr']
    allx = allx.assign(cause_now=[CATALOG[code_as_of(a)]['title'] for a in allx.itertuples()],
                       month_key=[f'{a.alarm.year}-{a.alarm.month:02d}' for a in allx.itertuples()])
    sev_opts = [f'{SEV_ICON[k]} {SEV_WORD[k]}' for k in ('kritik', 'yüksək', 'orta', 'məlumat') if k in set(allx.sev_now)]
    mon_map = {f'{MONTHS_AZ[int(k[5:]) - 1]} {k[:4]}': k for k in sorted(set(allx.month_key))}
    cause_opts = sorted(set(allx.cause_now))
    for k, opts in (('af_sev', sev_opts), ('af_mon', list(mon_map)), ('af_cause', cause_opts)):
        st.session_state[k] = [x for x in st.session_state.get(k, []) if x in opts]     # options change with the demo date
    f1, f2, f3 = st.columns(3, gap='small')
    sev_sel = f1.multiselect('Kateqoriya (ciddilik)', sev_opts, key='af_sev', placeholder='Hamısı')
    mon_sel = f2.multiselect('Ay', list(mon_map), key='af_mon', placeholder='Hamısı')
    cause_sel = f3.multiselect('Səbəb', cause_opts, key='af_cause', placeholder='Hamısı')
    with st.expander('📖 Terminlər (xəbərdarlıq mətnində rast gəlinən sözlər)'):
        st.markdown('\n'.join(f'- **{k}** — {v}' for k, v in GLOSSARY))
    if baseload['detected'] and today >= baseload['start'] + pd.Timedelta(days=13):
        with st.expander('⚠️ Gecə baza yükü yavaş-yavaş artır · mühəndis yoxlaması', expanded=True):
            st.code(pipeline.baseload_text(baseload, building), language=None, wrap_lines=True)
            tg_button(st, pipeline.baseload_text(baseload, building), 'tg_baseload')
    shown = allx if flt == 'Hamısı' else (allx[allx.end >= today] if flt == 'Yalnız açıq' else allx[allx.end < today])
    if sev_sel:
        shown = shown[shown.sev_now.isin([k for k in SEV_WORD if f'{SEV_ICON[k]} {SEV_WORD[k]}' in sev_sel])]
    if mon_sel:
        shown = shown[shown.month_key.isin([mon_map[x] for x in mon_sel])]
    if cause_sel:
        shown = shown[shown.cause_now.isin(cause_sel)]
    if allx.empty:
        st.success('Bu tarixə qədər israf aşkarlanmayıb.')
    elif shown.empty:
        st.info('Bu seçimə uyğun xəbərdarlıq yoxdur. Süzgəcləri dəyişin.')
    else:
        st.caption(f'Göstərilir: **{len(shown)}** / {len(allx)}')
    for i, (_, a) in enumerate(shown.sort_values('alarm', ascending=False).iterrows()):
        status = '⏳ açıq' if a.end >= today else '✔️ bağlanıb'
        code = code_as_of(a)
        c = CATALOG[code]
        with st.container(key=f'sev_{SEV_SLUG[a.sev_now]}_{i}'):
            with st.expander(f"{SEV_ICON[a.sev_now]} **{SEV_WORD[a.sev_now]}** · {a.alarm:%d.%m.%Y} · {c['title']} · {status} · "
                             f"indiyədək {fmt(a.so_far)} kVt·saat{op_tag(a)}",
                             expanded=bool(a.end >= today) or st.session_state.get('last_op') == f'{a.alarm:%Y%m%d}{a.seg}'):
                html_block('<div class="info-grid">'
                           f'<div class="cell"><span>Ehtimal olunan səbəb</span><div>{esc(c["title"])}</div></div>'
                           f'<div class="cell"><span>Nə edilməli</span><div>{esc(c["action"])}</div></div>'
                           f'<div class="cell"><span>Məsul</span><div>{esc(c["owner"])}</div></div>'
                           f'<div class="cell"><span>İndiyədək itki</span><div><b>{fmt(a.so_far)} kVt·saat</b> · '
                           f'≈{fmt(a.so_far * savings.TARIFF_AZN_PER_KWH)} AZN</div></div></div>')
                msg = pipeline.alert_text(a, as_of=today)
                st.markdown('**Məsul şəxsə gedən mesaj:**')
                st.code(msg, language=None, wrap_lines=True)
                cc = st.columns([1.35, 1, 1, 0.6])
                decided = f'{a.alarm:%Y%m%d}{a.seg}' in st.session_state['ops']
                tg_button(cc[1] if decided else cc[2], msg, f'tg{a.alarm}{a.seg}')
                ops_buttons(cc[0], cc[1], a)


# ---------------- page 3: history ----------------
def day_story(ds):
    """Plain-words story of one day from query.day() and the episodes on it."""
    if query is None:
        st.info('Gün üzrə izah hazırlanır.')
        return
    d = query.day(r, f'{ds:%Y-%m-%d}')
    if not isinstance(d, dict) or d.get('error'):
        st.warning((d or {}).get('error', 'Bu gün üçün məlumat tapılmadı.') if isinstance(d, dict) else 'Bu gün üçün məlumat tapılmadı.')
        return
    ex, pct = d.get('excess_kwh') or 0.0, d.get('excess_pct')
    kind = 'iş günü' if d.get('working_day') else 'qeyri-iş günü'
    temp = d.get('temp_mean')
    lines = [f"**{ds:%d.%m.%Y}, {d.get('weekday', '')}** ({kind})"
             + (f". Orta hava temperaturu {dec(temp)} °C." if temp is not None else '.'),
             f"Bina {fmt(d.get('actual_kwh') or 0)} kVt·saat enerji işlədib; normal istehlak "
             f"{fmt(d.get('normal_kwh') or 0)} kVt·saat olardı."]
    if ex > 0:
        lines.append(f"Fərq: **{fmt(ex)} kVt·saat çox**" + (f" (+{pct:.0f}%)" if pct is not None else '')
                     + f", ≈{fmt(ex * savings.TARIFF_AZN_PER_KWH)} AZN.")
    else:
        lines.append(f"Bina normadan {fmt(-ex)} kVt·saat **az** enerji işlədib.")
    top = [t for t in (d.get('top_hours') or []) if (t.get('excess_kwh') or 0) > 0]
    if ex > 0 and top:
        lines.append('Ən çox artıq işlənən saatlar: ' + ', '.join(f"{int(t['hour']):02d}:00 (+{fmt(t['excess_kwh'])} kVt·saat)"
                                                              for t in top) + '.')
    st.markdown('  \n'.join(lines))
    ids = d.get('episode_ids') or []
    if not ids:
        st.success('Bu gün heç bir israf halı qeydə alınmayıb.')
    quiet = {x.get('id') for x in (d.get('episodes') or []) if isinstance(x, dict) and x.get('abnormal_this_day') is False}
    for eid in ids:
        e = query.episode(r, eid)
        if not isinstance(e, dict) or e.get('error'):
            continue
        sev = e.get('severity', '')
        start, end = pd.Timestamp(e['start']), pd.Timestamp(e['end'])
        txt = (f"**{SEV_ICON.get(sev, '')} {SEV_WORD.get(sev, sev)} israf halı — {e.get('cause_title', '')}** "
               f"({start:%d.%m.%Y} – {end:%d.%m.%Y}, {e.get('part', '')}; cəmi {fmt(e.get('excess_kwh') or 0)} kVt·saat)  \n"
               f"**Ehtimal olunan səbəb:** {e.get('cause', '')}  \n"
               f"**Nə edilməli:** {e.get('action', '')}  \n**Məsul:** {e.get('owner', '')}")
        if eid in quiet:
            txt += '  \nℹ️ Bu gün israf halının tarix aralığına düşür, amma bu günün özündə artıq istehlak adi həddə olub.'
        if e.get('needs_inspection'):
            txt += '  \n🔧 Səbəb sayğacdan dəqiq bilinmir: mühəndis yerində yoxlamalıdır.'
        (st.warning if sev in ('kritik', 'yüksək') else st.info)(txt)


def _export_bytes(tbl, r_, fid_: str) -> bytes:
    """Excel bytes of the official findings table: table.export(r, path) (formatted), else plain pandas + openpyxl."""
    if hasattr(table, 'export'):
        path = os.path.join(tempfile.gettempdir(), f'enerjigoz_findings_{fid_[:16]}_{os.getpid()}.xlsx')
        try:
            table.export(r_, path)
            with open(path, 'rb') as f:
                return f.read()
        except Exception:                            # noqa: BLE001 — fall back to an unformatted workbook
            pass
        finally:
            if os.path.exists(path):
                os.remove(path)
    bio = io.BytesIO()
    pd.DataFrame(tbl).to_excel(bio, index=False, engine='openpyxl')
    return bio.getvalue()


@st.cache_resource(show_spinner='Rəsmi cədvəl hazırlanır…')
def findings_for(fid: str, name: str, building: str, _raw: bytes):
    r_ = result_for(fid, name, building, _raw)
    tbl = table.findings_table(r_)
    return tbl, _export_bytes(tbl, r_, fid)


def official_table():
    """Findings table in the official format + Excel download (only if enerjigoz.table is available)."""
    if table is None or not hasattr(table, 'findings_table'):
        return
    try:
        tbl, xlsx = findings_for(fid, name, building, raw)
    except Exception as e:                           # noqa: BLE001 — optional feature must not break the page
        st.caption(f'Rəsmi formatda cədvəl hazırlanmadı ({type(e).__name__}).')
        return
    st.download_button('⬇️ Tapıntılar cədvəlini yüklə (Excel, rəsmi format)', xlsx,
                       file_name=f'EnerjiGoz_tapintilar_{building}.xlsx'.replace(' ', '_'),
                       mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', type='primary')
    with st.expander('📄 Tapıntılar cədvəli (rəsmi format)'):
        st.dataframe(tbl, width='stretch', hide_index=True)


def _picked_from_chart(ev):
    """Date of the point the user clicked on the history chart (None if nothing selected)."""
    try:
        pts = ev['selection']['points']
    except (KeyError, TypeError):
        try:
            pts = ev.selection.points
        except AttributeError:
            return None
    if not pts:
        return None
    try:
        return pd.Timestamp(pts[0]['x']).date()
    except (KeyError, TypeError, ValueError):
        return None


def page_history():
    hero('📅', 'Hadisələr tarixçəsi', 'İl boyu baş verən israf halları və istənilən günün izahı. '
                                      '<b>Qrafikdə istənilən günün üzərinə basın</b> — həmin günün izahı aşağıda açılır.')
    d = daily.groupby('date').agg(kwh=('kwh', 'sum'), base=('base', 'sum')).reset_index()
    fig = go.Figure()
    for _, a in alerts[alerts.severity != 'məlumat'].iterrows():
        fig.add_vrect(x0=a.start - pd.Timedelta(hours=12), x1=a.end + pd.Timedelta(hours=12),
                      fillcolor=SEV_COLOR[a.severity], opacity=0.16, line_width=0)
    fig.add_trace(go.Scatter(x=d.date, y=d.base, name='Normal istehlak', line=dict(color=C_NORMAL, dash='dash', width=2),
                             hoverinfo='skip'))
    fig.add_trace(go.Scatter(x=d.date, y=d.kwh, name='Faktiki istehlak', mode='lines+markers', line=dict(color=C_ACTUAL, width=2),
                             marker=dict(size=6, color=C_ACTUAL), customdata=np.c_[d.base, d.kwh - d.base],
                             hovertemplate='<b>%{x|%d.%m.%Y}</b><br>Faktiki: %{y:,.0f} kVt·saat<br>Normal: %{customdata[0]:,.0f} kVt·saat'
                                           '<br>Fərq: %{customdata[1]:+,.0f} kVt·saat<br><i>basın — izah aşağıda</i><extra></extra>'))
    style_fig(fig, 'Hər gün işlənən enerji: faktiki və normal, kVt·saat', 460)
    fig.update_xaxes(tickformat='%d.%m', hoverformat='%d.%m.%Y',
                     rangeselector=dict(buttons=[dict(count=1, label='1 ay', step='month', stepmode='backward'),
                                                 dict(count=3, label='3 ay', step='month', stepmode='backward'),
                                                 dict(step='all', label='Bütün il')],
                                        bgcolor=SURFACE2, activecolor=ACCENT, font=dict(color=TEXT), x=0.99, xanchor='right', y=1.0,
                                        yanchor='bottom'),
                     rangeslider=dict(visible=True, thickness=0.07, bgcolor='rgba(255,255,255,0.03)'))
    fig.update_layout(legend=dict(x=0.01), hovermode='closest')
    ev = st.plotly_chart(fig, width='stretch', key='hist_chart', on_select='rerun', selection_mode='points')
    st.caption('Rəngli zolaqlar — israf halları (qırmızı — Kritik, narıncı — Yüksək, sarı — Orta). Yuxarıdakı düymələrlə '
               'dövrü seçin, aşağıdakı sürgü ilə qrafiki sürüşdürün.')

    clicked = _picked_from_chart(ev)
    if clicked is not None and st.session_state.get('_hist_click') != clicked:
        st.session_state['_hist_click'] = clicked
        st.session_state['pick_day'] = clicked
    cur = st.session_state.get('pick_day')
    if cur is None or not (days[0] <= cur <= days[-1]):
        st.session_state['pick_day'] = min(max(today.date(), days[0]), days[-1])

    left, right = st.columns([1.3, 1], gap='medium')
    with left:
        with st.container(border=True):
            html_block('<div class="card-title">🔎 Gün üzrə izah</div>')
            pick = st.date_input('Tarix seçin', key='pick_day', min_value=days[0], max_value=days[-1], format='DD.MM.YYYY',
                                 help='Seçilmiş gün bina nə qədər enerji işlədib, normadan fərq nə qədər olub və səbəb nədir.')
            day_story(pd.Timestamp(pick))
    with right:
        by = per_ep[per_ep.waste_kwh >= 250].groupby('title').waste_kwh.sum()
        if weekend['days'] and weekend['gap_kw'] >= 0.5:
            by.loc['Həftə sonu rejimi işləmir (təkrarlanan)'] = weekend['excess_kwh_year']
        by = by.sort_values()
        if len(by):
            fig = go.Figure(go.Bar(x=by.values, y=[t if len(t) <= 34 else t[:33] + '…' for t in by.index], orientation='h',
                                   marker=dict(color=C_WASTE, cornerradius=4), text=[fmt(v) for v in by.values],
                                   textposition='outside', textfont=dict(color=TEXT), cliponaxis=False,
                                   customdata=list(by.index), hovertemplate='%{customdata}<br>%{x:,.0f} kVt·saat<extra></extra>'))
            style_fig(fig, 'İsraf səbəblər üzrə, kVt·saat', 120 + 46 * len(by), unified=False)
            fig.update_xaxes(showspikes=False, showgrid=False, showticklabels=False)
            fig.update_yaxes(showspikes=False, tickfont=dict(color=TEXT))
            fig.update_layout(margin=dict(l=8, r=60, t=60, b=8))
            st.plotly_chart(fig, width='stretch')

    html_block('<div class="card-title" style="margin-top:.6rem">📑 Bütün israf halları</div>')
    tbl = alerts.copy()
    if not show_minor:
        tbl = tbl[tbl.severity != 'məlumat']
    tbl = tbl.assign(**{'Başlanğıc': tbl.start.dt.strftime('%d.%m.%Y'), 'Son': tbl.end.dt.strftime('%d.%m.%Y'),
                        'Xəbərdarlıq günü': tbl.alarm.dt.strftime('%d.%m.%Y'),
                        'Hissə': np.where(tbl.seg == 'WH', 'iş saatları', 'iş vaxtından kənar'),
                        'Artıq, kVt·saat': tbl.excess_kwh.round(0), 'AZN': tbl.excess_azn.round(0),
                        'Səbəb': tbl.title, 'Ciddilik': tbl.severity.map(SEV_WORD), 'Orta T, °C': tbl.temp.round(1)})
    mx = float(tbl['Artıq, kVt·saat'].max()) if len(tbl) else 1.0
    st.dataframe(tbl[['Başlanğıc', 'Son', 'Xəbərdarlıq günü', 'Hissə', 'Ciddilik', 'Artıq, kVt·saat', 'AZN', 'Orta T, °C', 'Səbəb']],
                 width='stretch', hide_index=True,
                 column_config={'Artıq, kVt·saat': st.column_config.ProgressColumn('Artıq, kVt·saat', format='%d', min_value=0,
                                                                                    max_value=max(mx, 1.0))})
    official_table()

    if weekend['days'] and weekend['gap_kw'] < 0.5:
        st.caption(f"Qeyri-iş günləri: gecə yükü {dec(weekend['nw_night_kw'])} kVt, iş günü gecəsi {dec(weekend['wd_night_kw'])} kVt — "
                   f"həftə sonu rejimi qaydasındadır, təkrarlanan israf yoxdur.")
    elif weekend['days']:
        simple = weekend['nw_night_kw'] - weekend['wd_night_kw']
        with st.container(border=True):
            st.markdown(f"**🔁 Təkrarlanan israf — həftə sonu və bayram günləri.** Həftə sonu gecə yükü orta hesabla "
                        f"{dec(weekend['nw_night_kw'])} kVt, iş günü gecəsi {dec(weekend['wd_night_kw'])} kVt "
                        f"(sadə fərq {dec(simple)} kVt). Eyni saat və hava temperaturu nəzərə alınanda fərq "
                        f"{dec(weekend['gap_kw'])} kVt-dır → ildə ≈{fmt(weekend['excess_kwh_year'])} kVt·saat "
                        f"(≈{fmt(weekend['excess_kwh_year'] * savings.TARIFF_AZN_PER_KWH)} AZN). "
                        f"Bu fərq {weekend['months']} ayın {weekend['months_positive']}-də müsbətdir.",
                        help=H_KW)
            if up is None:      # hackathon sample: explain the 15 500 figure of the submitted findings document
                st.caption('Qeyd: hakatona təqdim olunmuş tapıntılar sənədində bu israf üçün ehtiyatlı qiymət — 15 500 '
                           'kVt·saat/il — götürülüb: 5 fərqli hesablama üsulu 12–19 MVt·saat/il verir, sənəddə onların '
                           'ortası, burada (və yüklənən cədvəldə) isə model üsulu göstərilir. Qənaət hesabı model üsulu ilə '
                           'aparılır.')
    if baseload['detected']:
        st.warning(pipeline.baseload_text(baseload, building))
    elif baseload['night_kw']:
        st.caption(f"Gecə baza yükü (iş günü gecələri ≈{baseload['night_kw']:.0f} kVt) il boyu sabit qalıb: yavaş artım "
                   f"(sızma, daimi qoşulu yeni avadanlıq) aşkarlanmayıb. Həssaslıq: ≈{dec(baseload['threshold_kw'])} kVt.")

    hm = hourly.assign(res=hourly.kwh - hourly.base).pivot_table(index='h', columns='date', values='res')
    fig = go.Figure(go.Heatmap(z=hm.values, x=hm.columns, y=hm.index, zmid=0, zmin=-150, zmax=150,
                               colorscale=[[0, '#257DE0'], [0.5, '#2B3A50'], [1, '#EC4647']],
                               colorbar=dict(title='kVt', outlinewidth=0, tickfont=dict(color=MUTED)),
                               hovertemplate='%{x|%d.%m.%Y}, %{y:02d}:00<br>normadan fərq: %{z:+.0f} kVt<extra></extra>'))
    style_fig(fig, 'İsraf xəritəsi: gün × saat (qırmızı — normadan çox, göy — normadan az)', 380, unified=False)
    fig.update_yaxes(title='saat', dtick=2, showspikes=False)
    fig.update_xaxes(tickformat='%d.%m', showspikes=False)
    st.plotly_chart(fig, width='stretch')


# ---------------- page 4: savings ----------------
def page_savings():
    hero('💰', 'Qənaət', 'EnerjiGöz bu binada bütün il işləsəydi, nə qədər enerji və pul qənaət olunardı. '
                        '<b>Sadə izah:</b> sistem israfı tapan kimi məsul şəxsə xəbər verir; tədbirdən sonrakı israf '
                        '«qarşısı alınmış» sayılır — qənaət budur.')
    st.markdown(f'**Sual:** EnerjiGöz {days[0]:%d.%m.%Y}-dən işləsəydi, nə qədər qənaət olunardı? '
                'Hər israf halında tədbir xəbərdarlıq günündən sonra səbəbə uyğun reaksiya müddəti keçəndə tətbiq olunur; '
                'ondan sonrakı israf qarşısı alınmış sayılır.')
    short = bool(r.df.attrs.get('short'))
    if short:
        st.warning(f'Faylda cəmi {len(days)} günlük məlumat var. 60 gündən az məlumatla illik qənaət hesabı etibarlı '
                   'deyil, ona görə ssenarilər və miqyaslama göstərilmir. Aşağıda yalnız aşkarlanmış israf halları üzrə '
                   'hesab verilir.', icon='⚠️')
    s = summary.set_index('scenario')
    helps = {'konservativ': 'Ən ehtiyatlı hesab: məsul şəxslər 2 dəfə gec reaksiya verir, tədbir yalnız 70% təsir edir.',
             'baza': 'Əsas hesab: səbəb kataloqundakı reaksiya müddətləri.',
             'yüksək': 'Qoruyucu tədbirlər də tətbiq olunur və eyni səbəb təkrarlanmır.'}
    if not short:
        cards = ''.join(
            f'<div class="scen{" main" if nm == "baza" else ""}"><div class="lbl">Ssenari: {esc(nm)}'
            f'{" · əsas" if nm == "baza" else ""}</div><div class="v">{fmt(row.total_kwh)} <small>kVt·saat/il</small></div>'
            f'<div class="s">{fmt(row.azn)} AZN · {dec(row.t_co2)} t CO₂</div><div class="d">{esc(helps.get(nm, ""))}</div></div>'
            for nm, row in s.iterrows())
        html_block(f'<div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(260px,1fr))">{cards}</div>')
    pe = per_ep[per_ep.waste_kwh >= 250][['start', 'end', 'title', 'waste_kwh', 'avoided_baza']]
    aud = r.audit
    if aud is not None and aud.findings:
        # schedule-audit findings: waste repeated every day (HVAC schedule, weekend block, base-load steps)
        av = savings.audit_avoided_each(aud, savings.SCENARIOS['baza']['weekend_share'], savings.SCENARIOS['baza']['guards'])
        pa = pd.DataFrame([dict(start=f.start, end=f.end, title=(query.AUDIT_NAMES if query else {}).get(f.kind, f.kind), waste_kwh=f.kwh,
                                avoided_baza=v) for f, v in zip(aud.findings, av) if f.kwh >= 250])
        pe = pd.concat([pe, pa], ignore_index=True) if len(pa) else pe
        pe = pe.assign(_s=pd.to_datetime(pe.start)).sort_values('_s').drop(columns='_s')
    lab = pd.to_datetime(pe.start).dt.strftime('%d.%m') + '–' + pd.to_datetime(pe.end).dt.strftime('%d.%m')
    fig = go.Figure()
    fig.add_trace(go.Bar(x=lab, y=pe.waste_kwh, name='Faktiki israf', marker=dict(color='#5B6B82', cornerradius=4),
                         customdata=pe.title, hovertemplate='<b>%{customdata}</b><br>Faktiki israf: %{y:,.0f} kVt·saat<extra></extra>'))
    fig.add_trace(go.Bar(x=lab, y=pe['avoided_baza'], name='EnerjiGöz ilə qarşısı alınardı (baza)',
                         marker=dict(color=C_SAVED, cornerradius=4), customdata=pe.title,
                         hovertemplate='<b>%{customdata}</b><br>Qarşısı alınardı: %{y:,.0f} kVt·saat<extra></extra>'))
    style_fig(fig, 'Hər israf halı: itirilən və qarşısı alınacaq enerji, kVt·saat', 430, unified=False)
    fig.update_layout(barmode='group', bargap=0.25, bargroupgap=0.08)
    fig.update_xaxes(showspikes=False)
    st.plotly_chart(fig, width='stretch')
    st.caption('Boz sütun — israf halında faktiki itirilən enerji; yaşıl sütun — EnerjiGöz olsaydı qarşısı alınacaq hissə.')
    st.caption(f'Fərziyyələr: {TARIFF_TEXT}; '
               f'CO₂ {dec(savings.CO2_KG_PER_KWH, 2)} kq/kVt·saat (Ember, Azərbaycan şəbəkəsi). Ssenarilər: konservativ — reaksiya 2× gec, 70% effekt, həftə sonu 50%; '
               'baza — kataloq müddətləri, həftə sonu 90%; yüksək — üstəgəl qoruyucular (mövsüm interloku, setpoint kilidi, təqvim sinxronizasiyası) səbəbin özünün qarşısını alır. '
               'Hər gün təkrarlanan israf (HVAC cədvəli, həftə sonu bloku, bayram, baza yükü pilləsi) həftəlik cədvəl yoxlaması ilə tapılır; '
               'cədvəl düzəlişi ilk tapıntıdan ≈2 həftə sonra tətbiq olunmuş sayılır, eyni faizlərlə (50% / 90% / 100%).')
    if short:
        return
    html_block('<div class="card-title" style="margin-top:1rem">🏛 Bütün dövlət binalarında nə qədər qənaət olar?</div>')
    annual = hourly.kwh.sum()
    found = per_ep.waste_kwh.sum() + (r.audit.total_kwh if r.audit is not None and any(f.kind == 'weekend' for f in r.audit.findings)
                                      else max(weekend['excess_kwh_year'], 0) + (r.audit.total_kwh if r.audit is not None else 0.0))
    capture = s.loc['baza', 'total_kwh'] / found if found else 0.0
    own_mwh = int(round(annual / 1000))
    left, right = st.columns([1, 1.1], gap='large')
    with left:
        with st.container(border=True):
            n = st.slider('Oxşar dövlət binalarının sayı', 1, 500, 100, 10)
            share = st.slider('Hər binada israfın payı (illik istehlakın %-i)', 2.0, 15.0, 6.0, 0.5,
                              help='Fərziyyədir: hər bina portfeli üçün ayrıca təyin edilməlidir.')
            mwh = st.number_input('Bir binanın orta illik istehlakı, MVt·saat', min_value=1, max_value=1_000_000, value=max(own_mwh, 1),
                                  step=50, help=f'Standart dəyər — yüklənmiş binanın («{building}») illik istehlakı, yuvarlaqlaşdırılmış.')
    per_building = annual if mwh == own_mwh else mwh * 1000      # default: the exact annual kWh of this building
    k = n * per_building * share / 100 * capture
    size = f'hər bina «{building}» ölçüsündə fərz edilir' if mwh == own_mwh else f'hər binanın istehlakı {fmt(mwh)} MVt·saat/il fərz edilir'
    with right:
        html_block(f'<div class="result"><div class="lbl">{n} bina üçün illik qənaət, baza ssenari ({esc(size)})</div>'
                   f'<div class="v">{fmt(k / 1000)} MVt·saat</div><div class="row">'
                   f'<span class="chip">💵 {fmt(k * savings.TARIFF_AZN_PER_KWH)} AZN/il</span>'
                   f'<span class="chip">🌿 {fmt(k * savings.CO2_KG_PER_KWH / 1000)} t CO₂/il</span>'
                   f'<span class="chip">🏢 {n} bina</span></div>'
                   f'<div class="foot">1 MVt·saat = 1 000 kVt·saat. Sürgüləri dəyişin — nəticə dərhal yenilənir.</div></div>')
    st.caption(f'Hesab: bina sayı × bir binanın illik istehlakı ({fmt(mwh)} MVt·saat) × israf payı × tutma əmsalı. '
               f'Bu binada aşkar israf illik istehlakın {dec(found / annual * 100)}%-i, EnerjiGöz onun '
               f'{dec(capture * 100)}%-nin qarşısını alardı (baza ssenari). İsraf payı ({dec(share)}%) fərziyyədir — '
               'hər bina portfeli üçün ayrıca təyin edilməlidir.')


# ---------------- page 5: AI assistant ----------------
DISCLAIMER = ('Cavabı süni intellekt hazırlayır; rəqəmlər sistemin öz hesablamasından götürülür. '
              'Səbəblər ehtimaldır, yerində yoxlanmalıdır.')
DISCLAIMER_OFFLINE = ('Bu cavabı internet olmadan sistemin özü hazırlayıb (süni intellekt istifadə olunmayıb); '
                      'rəqəmlər sistemin hesablamasından götürülür. Səbəblər ehtimaldır, yerində yoxlanmalıdır.')


def get_bot(key: str, model: str):
    """One Assistant per (file, building, key, model) in this session."""
    sig = (fid, building, hashlib.sha256(key.encode()).hexdigest()[:16] if key else '', model)
    cur = st.session_state.get('bot')
    if cur is None or cur[0] != sig:
        cur = (sig, assistant.Assistant(r, building, key or None, model=model or None))
        st.session_state['bot'] = cur
    return cur[1]


def _set_chat(opened=None):
    """Open/close the floating assistant (button callback)."""
    st.session_state['chat_open'] = (not st.session_state.get('chat_open')) if opened is None else opened


def _ask(q: str):
    st.session_state['chat_q'] = q                # a suggested-question button: answered on the rerun this click triggers


def chat_widget():
    """Round button at the bottom right; opens a medium chat window. Same assistant and checks as before."""
    if assistant is None or query is None:
        return
    st.session_state.setdefault('chat', [])
    opened = st.session_state.setdefault('chat_open', False)
    with st.container(key='fab_open' if opened else 'fab_closed'):
        st.button('Köməkçi', key='fab_btn', on_click=_set_chat,
                  help='Pəncərəni bağla' if opened else 'Köməkçidən soruşun: enerji haqqında sualınızı adi dillə yazın')
    if not opened:
        return
    model = ai_model or st.session_state.get('ai_model_picked', '')
    bot = get_bot(ai_key, model)
    with st.container(key='chatwin'):
        h1, h2 = st.columns([6, 1], vertical_alignment='center')
        h1.markdown('<div class="cw-title"><div class="logo">⚡</div><div><b>EnerjiGöz köməkçisi</b>'
                    '<span>Enerji haqqında adi dillə soruşun</span></div></div>', unsafe_allow_html=True)
        h2.button('✕', key='chat_close', on_click=_set_chat, args=(False,), help='Bağla')
        status = st.empty()                          # filled after the question is answered (the model may be chosen then)
        msgs = st.container(height=330, border=False, key='chatmsgs', autoscroll=True)
        question = st.session_state.pop('chat_q', None)
        typed = st.chat_input('Sualınızı yazın…', key='chat_in')
        question = typed or question
        note = '🔒 Gemini-yə yalnız sual və sistemin hesabladığı yekunlar göndərilir; saatlıq xam məlumat göndərilmir.'
        if today < pd.Timestamp(days[-1]):
            note += (f' 📅 Cavablar {today:%d.%m.%Y} tarixinə qədər məlum olanlara əsaslanır.' if ASK_AS_OF else
                     f' 📅 Nümayiş tarixi {today:%d.%m.%Y}-dir, amma cavab bütün dövrün məlumatına əsaslanır.')
        st.caption(note)

        if question:
            history = [{'role': m['role'], 'text': m['text']} for m in st.session_state['chat']]
            st.session_state['chat'].append({'role': 'user', 'text': question})
            with msgs, st.spinner('Köməkçi cavab hazırlayır…'):
                try:
                    rep = bot.ask(question, history, as_of=today) if ASK_AS_OF else bot.ask(question, history)
                    msg = {'role': 'assistant', 'text': rep.text or '', 'ok': bool(rep.ok), 'tools': list(rep.tools_used or []),
                           'offline': bool(rep.offline), 'error': rep.error, 'had_key': bool(ai_key)}
                except Exception as e:               # noqa: BLE001 — a broken answer must not break the page
                    err = f'{type(e).__name__}: {e}'
                    if ai_key:
                        err = err.replace(ai_key, '***')
                    msg = {'role': 'assistant', 'text': 'Cavab hazırlanarkən xəta baş verdi. ' + err, 'ok': False,
                           'tools': [], 'offline': True, 'error': None, 'had_key': bool(ai_key)}
            st.session_state['chat'].append(msg)

        last = next((m for m in reversed(st.session_state['chat']) if m['role'] == 'assistant'), None)
        if not ai_key:
            status.markdown('<span class="chip demo"><span class="dot"></span><b>Oflayn</b></span><br>'
                            '<span class="cw-hint">Sadə suallara cavab verir. Tam rejim üçün sol paneldə «⚙️ Administrator '
                            'ayarları» bölməsinə Gemini açarını yazın.</span>',
                            unsafe_allow_html=True)
        elif last is not None and last.get('offline') and last.get('had_key'):
            status.markdown('<span class="chip demo"><span class="dot"></span><b>Oflayn — Gemini hazırda əlçatan deyil, '
                            'sadə suallara cavab verilir.</b></span>', unsafe_allow_html=True)
        else:
            status.markdown(f"<span class=\"chip\"><span class=\"dot\"></span><b>Onlayn — Gemini "
                            f"({esc(getattr(bot, 'model', None) or model or 'avtomatik seçim')})</b></span>", unsafe_allow_html=True)

        with msgs:
            if not st.session_state['chat']:
                html_block('<div class="cw-empty"><b>👋 Salam! Mən EnerjiGöz köməkçisiyəm.</b>'
                           '<span>Hazır suallardan birinə basın və ya öz sualınızı yazın.</span></div>')
                for i, q in enumerate(getattr(assistant, 'SUGGESTED_QUESTIONS', [])):
                    st.button(q, key=f'sq{i}', on_click=_ask, args=(q,), width='stretch')
            for i, m in enumerate(st.session_state['chat']):
                with st.container(key=f"msg_{m['role']}_{i}"), st.chat_message(m['role'], avatar='🧑' if m['role'] == 'user' else '⚡'):
                    if m['role'] != 'assistant':
                        st.markdown(m['text'])
                        continue
                    if m.get('ok', True):
                        st.markdown(m['text'].replace('\n', '  \n'))     # keep the assistant's line breaks
                        if m.get('offline') and m.get('had_key') and m.get('error'):
                            st.info(f"{m['error']} Cavab oflayn rejimdə hazırlandı.")
                    else:
                        st.warning(m['text'] or m.get('error') or 'Cavab alınmadı.')
                    src = ', '.join(dict.fromkeys(m.get('tools') or [])) or ('oflayn cavab' if m.get('offline') else 'hesablama yoxdur')
                    st.caption(f'Mənbə: sistemin hesablamaları ({src})')
                    st.caption(DISCLAIMER_OFFLINE if m.get('offline') else DISCLAIMER)
        if st.session_state['chat']:
            if st.button('🗑 Söhbəti təmizlə', key='chat_clear'):
                st.session_state['chat'] = []
                st.rerun()


# ---------------- page 6: technical ----------------
@st.cache_resource(show_spinner='Modelin dəqiqliyi hesablanır (30–60 saniyə çəkə bilər)…')
def accuracy_for(fid: str, name: str, building: str, _raw: bytes):
    return validate.accuracy_report(result_for(fid, name, building, _raw))


def accuracy_view(rep: dict, names: dict):
    """(table, explanation) from validate.accuracy_report(): per regime train / all / lomo → CV(RMSE)% and NMBE%."""
    rows = []
    for k in ('WH', 'WO', 'NW'):
        m = rep.get(k)
        if not isinstance(m, dict):
            continue
        rows.append({'Rejim': names.get(k, k),
                     'Öyrənmə günləri, CV%': round(m['train']['cvrmse_pct'], 1),
                     'Bütün günlər (israf daxil), CV%': round(m['all']['cvrmse_pct'], 1),
                     'Ay-ay çarpaz yoxlama, CV%': round(m['lomo']['cvrmse_pct'], 1),
                     'Ay-ay çarpaz yoxlama, NMBE%': round(m['lomo']['nmbe_pct'], 2)})
    return pd.DataFrame(rows), rep.get('text', '')


def accuracy_section(names: dict):
    if validate is None or not hasattr(validate, 'accuracy_report'):
        return
    with st.container(border=True):
        html_block('<div class="card-title">🎯 Modelin dəqiqliyi (görmədiyi günlərdə)</div>')
        key = ('acc', fid, building)
        if key not in st.session_state.setdefault('acc_done', set()):
            st.caption('Model öyrənmədə istifadə olunmayan günlərdə də yoxlanılır (ay-ay çarpaz yoxlama). Hesab 30–60 saniyə çəkə bilər.')
            if not st.button('Dəqiqliyi hesabla', type='primary'):
                return
        try:
            rep = accuracy_for(fid, name, building, raw)
        except Exception as e:                       # noqa: BLE001 — optional feature must not break the page
            st.warning(f'Dəqiqliyi hesablamaq alınmadı ({type(e).__name__}).')
            return
        st.session_state['acc_done'].add(key)
        df, text = accuracy_view(rep, names)
        st.dataframe(df, hide_index=True, width='stretch')
        if text:
            st.caption(text)


def page_technical():
    hero('⚙️', 'Texniki məlumat', 'Sistemin necə işlədiyi və hesablamaların dəqiqliyi (mütəxəssislər üçün).')
    html_block('<div class="steps">'
               '<div class="step"><div class="n">1</div><div class="t">Öyrənir</div><div class="d">Binanın normal istehlakını öz keçmiş '
               'məlumatlarından öyrənir: saat, hava temperaturu, insan sayı.</div></div>'
               '<div class="step"><div class="n">2</div><div class="t">Müqayisə edir</div><div class="d">Hər gün faktiki istehlakı normal '
               'istehlakla müqayisə edir və adi tərəddüddən böyük fərqi tapır.</div></div>'
               '<div class="step"><div class="n">3</div><div class="t">Səbəbi təyin edir</div><div class="d">İsrafın formasına (saat, '
               'temperatur, trend) görə ehtimal olunan səbəbi kataloqdan seçir.</div></div>'
               '<div class="step"><div class="n">4</div><div class="t">Göndərir və ölçür</div><div class="d">Xəbərdarlığı məsul şəxsə '
               'göndərir, tədbirdən sonra israfın dayandığını və qənaəti ölçür.</div></div></div>')

    st.markdown('**Baza model** — binanın öz datasından öyrənilir, anomal günləri özü kənarlaşdırır (əl ilə etiket lazım deyil). '
                'Hər rejim: saat sabiti + insan sayı + isitmə (T < Th) + soyutma (T > Tc).')
    rows = []
    names = {'WH': f'İş günü, {wh[0]:02d}:00–{wh[-1] + 1:02d}:00', 'WO': 'İş günü, digər saatlar', 'NW': 'Qeyri-iş günü'}
    for k, c in coefs.items():
        m = metrics[k]
        rows.append({'Rejim': names[k], 'Th, °C': c['Th'], 'Tc, °C': c['Tc'], 'İsitmə, kVt/°C': round(c['heat'], 2),
                     'Soyutma, kVt/°C': round(c['cool'], 2), 'Hər nəfər, kVt': round(c['occ'], 3),
                     'CV(RMSE), %': round(m['cvrmse_pct'], 1), 'NMBE, %': round(m['nmbe_pct'], 2),
                     'ASHRAE G14 (≤30% / ±10%)': '✅ uyğundur' if m['cvrmse_pct'] <= 30 and abs(m['nmbe_pct']) <= 10 else '❌ uyğun deyil'})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.caption('CV(RMSE) — modelin orta xətası, NMBE — sistematik meyl. ASHRAE Guideline 14 həddi: CV(RMSE) ≤ 30%, |NMBE| ≤ 10%. '
               + H_Z)
    accuracy_section(names)
    st.markdown('**Hansı günlər "normal" sayılmayıb və niyə?** Model öyrənərkən anomal günləri (və onlara qonşu 1 günü) '
                'kənarlaşdırır ki, israf "normal"ın içinə qarışmasın. Kənarlaşdırılan günlərin çoxu aşkarlanmış israf '
                'epizodlarının özüdür:')
    st.dataframe(pd.DataFrame([{'Rejim': names[k], 'Gün': e['days'], 'Kənarlaşdırılıb': e['excluded'],
                                'Pay, %': round(e['excluded'] / max(e['days'], 1) * 100, 1),
                                'Onlardan israf epizodunda / yanında': e['near_episode']} for k, e in excl.items()]),
                 hide_index=True, width='stretch')
    st.caption('Yoxlama: model yalnız epizoddan əvvəlki datada öyrədildikdə də eyni artıq ölçülür (fərq −2,4%…+0,8%), '
               'yəni nəticə "datanın yarısını atmaqdan" asılı deyil. Kənarlaşdırma bir rejimdə 60%-i keçərsə, model '
               'yarısını saxlayaraq yenidən öyrənir və bina rejimini dəyişib deyə xəbərdarlıq verir'
               + (f" (bu faylda: {', '.join(names[k] for k in capped)})." if capped else '.'))
    st.markdown('**Səbəb kataloqu ("israf barmaq izləri")**')
    st.dataframe(pd.DataFrame([{'Kod': k, 'Səbəb': v['title'], 'Tədbir': v['action'], 'Məsul': v['owner'],
                                'Qoruyucu': v['guard'], 'Reaksiya, iş günü': v['lag_days']} for k, v in CATALOG.items() if k != 'UNKNOWN']),
                 hide_index=True, width='stretch')


{PAGES[0]: page_overview, PAGES[1]: page_alerts, PAGES[2]: page_history, PAGES[3]: page_savings,
 PAGES[4]: page_technical}[page]()
chat_widget()
