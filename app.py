"""EnerjiGöz — canlı nümayiş tətbiqi.   İşə salmaq:  streamlit run app.py"""
import hashlib
import os
import tempfile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from enerjigoz import building, export, findings, loop, mv, notify, pipeline, savings
from enerjigoz.diagnose import CATALOG, ESCALATE_DAYS, severity as diag_severity

st.set_page_config(page_title='EnerjiGöz', page_icon='⚡', layout='wide')
SAMPLE = os.environ.get('ENERJIGOZ_DATA') or os.path.join(os.path.dirname(__file__), 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')
ROOT = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.environ.get('ENERJIGOZ_STATE_DIR') or os.path.join(ROOT, 'outputs')   # testlər üçün dəyişdirilə bilər
SEV_COLOR = {'kritik': '#C00000', 'yüksək': '#E07B00', 'orta': '#B8A000', 'məlumat': '#7F7F7F'}
fmt = pipeline.fmt


@st.cache_data(show_spinner='Baza model öyrədilir, israf axtarılır…')
def analyse(raw: bytes, name: str, building_name: str, floors: int = building.FLOORS, rooms: int = building.ROOMS_PER_FLOOR,
            area: float = 0.0, eq_raw: bytes | None = None):
    building_ = building_name
    # one temp file per distinct upload, so concurrent users never overwrite each other
    path = os.path.join(tempfile.gettempdir(), 'enerjigoz_' + hashlib.sha1(raw).hexdigest()[:16] + os.path.splitext(name)[1].lower())
    with open(path, 'wb') as f:
        f.write(raw)
    r = pipeline.run(path, building_)
    bld = building.Building(area_m2=area or building.read_area(path) or building.AREA_M2, floors=floors, rooms_per_floor=rooms)
    if eq_raw:
        ep = os.path.join(tempfile.gettempdir(), 'enerjigoz_eq_' + hashlib.sha1(eq_raw).hexdigest()[:16] + '.xlsx')
        with open(ep, 'wb') as f:
            f.write(eq_raw)
        sh = building.read_shares(ep)
        if sh:
            bld.shares, bld.shares_source = sh, 'yüklənmiş avadanlıq faylı'
    hourly = r.df.copy()
    hourly['base'] = r.bl.predict(hourly)
    alerts = r.alerts.copy()
    for c in ('start', 'alarm', 'end', 'diagnosis_day'):
        alerts[c] = pd.to_datetime(alerts[c])
    wk = {k: v for k, v in r.weekend.items() if k != 'daily_kwh'}
    fd = findings.analyze(r.df, r.bl, bld=bld)
    bsum = None
    if fd.bld is not None and fd.bld.sim is not None and 'r2' in fd.bld.fit:
        bsum = dict(summary=fd.bld.summary(float(r.df.kwh.sum())), shares=building.share_table(fd.bld), fit=fd.bld.fit,
                    profiles=building.typical_profiles(r.df, fd.bld))
    off = dict(official=fd.official(), details=export.details(fd), verdict=fd.verdict, table=fd.table,
               savings=export.savings_summary(fd), savings_rows=fd.savings, xlsx=export.to_xlsx(fd), building=bsum,
               acts=mv.prepare(fd) if len(fd.table) else [])
    return alerts, r.daily, r.summary, r.per_episode, wk, r.bl.metrics, \
        {k: m.coef | {'sigma': m.sigma} for k, m in r.bl.models.items()}, hourly, off


# ---------------- sidebar ----------------
st.sidebar.title('⚡ EnerjiGöz')
st.sidebar.caption('İsrafı tap → səbəbini de → məsul şəxsə göndər → qənaəti ölç')
up = st.sidebar.file_uploader('Bina datası (.xlsx / .csv)', type=['xlsx', 'csv'])
building_name = st.sidebar.text_input('Bina', 'A binası')
with st.sidebar.expander('🏢 Bina parametrləri və avadanlıq faylı'):
    floors = st.number_input('Mərtəbə sayı', 1, 100, building.FLOORS)
    rooms = st.number_input('Hər mərtəbədə otaq', 1, 500, building.ROOMS_PER_FLOOR)
    area = st.number_input('Sahə, m² (0 = fayldan)', 0.0, 1e6, 0.0, step=100.0)
    eq_up = st.file_uploader('Avadanlıqlar üzrə illik istehlak (.xlsx, istəyə bağlı)', type=['xlsx'], key='eq')
if up is not None:
    raw, name = up.getvalue(), up.name
else:
    with open(SAMPLE, 'rb') as f:
        raw, name = f.read(), os.path.basename(SAMPLE)
    st.sidebar.info('Nümunə: hakaton datası (A binası, 2025)')

alerts, daily, summary, per_ep, weekend, metrics, coefs, hourly, off = analyse(
    raw, name, building_name, int(floors), int(rooms), float(area), eq_up.getvalue() if eq_up is not None else None)
days = sorted(hourly.date.dt.date.unique())
today = st.sidebar.select_slider('📅 "Bu gün" (ili yenidən oynat)', options=days, value=days[-1],
                                 format_func=lambda d: d.strftime('%d.%m.%Y'))
today = pd.Timestamp(today)
show_minor = st.sidebar.checkbox('Kiçik siqnalları da göstər', value=False)

# ---------------- Telegram ----------------
ss = st.session_state
ss.setdefault('tg_sent', set()); ss.setdefault('tg_log', [])
with st.sidebar.expander('📨 Telegram bildirişləri', expanded=False):
    env_token = notify.load_token(ROOT)
    if env_token:
        token = env_token
        st.caption(f'Token: mühitdən / .env ({notify.mask(token)}) ✅')
    else:
        token = st.text_input('Bot tokeni', type='password', key='tg_token_input',
                              help=f'Yalnız bu sessiyada saxlanır. Daimi: {notify.TOKEN_ENV} mühit dəyişəni və ya .env faylı.').strip() or None
    tg_state = notify.load_state(STATE_DIR)

    def status_text():
        """/status cavabı: "bu gün"ə qədər açıq epizodlar, ilin əvvəlindən israf, rəsmi qənaət, operator cavabları."""
        seen_ = alerts[(alerts.alarm <= today) & (alerts.severity != 'məlumat')]
        open_ = seen_[seen_.end >= today]
        ytd_ = daily[daily.date <= today]
        w_ = ytd_.excess.clip(lower=0)[ytd_.z > 2].sum()
        sv_ = off['savings'].set_index('Ssenari')
        lines = [f'📊 EnerjiGöz — {building_name}, {today:%d.%m.%Y}',
                 f'Açıq israf halı: {len(open_)}' + (':' if len(open_) else '')]
        for a_ in open_.itertuples():
            lines.append(f'  • {a_.alarm:%d.%m}-dən: {a_.title}')
        lines += [f'İlin əvvəlindən israf: {fmt(w_)} kVt·saat ≈ {fmt(w_ * savings.TARIFF_AZN_PER_KWH)} AZN',
                  f"Rəsmi cədvəl: {len(off['table'])} sətir; qənaət (konservativ / baza): "
                  f"{fmt(sv_.loc['konservativ', 'Qənaət, kVt·saat/il'])} / {fmt(sv_.loc['baza', 'Qənaət, kVt·saat/il'])} kVt·saat/il",
                  loop.stats_text(loop.load(STATE_DIR))]
        return '\n'.join(lines)

    def tg_sync(quiet=False):
        """Abunəçilər + düymə cavabları. Cavab sistemə tətbiq olunur (loop.py): tədbir tarixi = "bu gün"."""
        try:
            r_ = notify.sync(token, STATE_DIR, status_fn=status_text)
        except notify.TelegramError as e:
            if not quiet:
                st.error(f'Telegram: {e}')
            return
        tg_state['chats'] = r_['chats']
        for fb in r_['feedback']:
            loop.record(STATE_DIR, fb['ref'], fb['verdict'], fb['kim'], today, source='telegram')
        if r_['new_chats']:
            st.success('Yeni abunəçi: ' + ', '.join(r_['new_chats']))
        if r_['feedback']:
            st.info(f"{len(r_['feedback'])} yeni cavab: " + '; '.join(f"{f['kim']} — {f['nəticə']}" for f in r_['feedback']))

    if token:
        c_a, c_b = st.columns(2)
        if c_a.button('🔄 Yenilə', help='Yeni abunəçilər (/start) və düymə cavabları'):
            tg_sync()
        elif ss.get('tg_auto_on'):
            tg_sync(quiet=True)      # avtomatik rejimdə hər yenilənmədə cavabları oxu
        if c_b.button('🤖 Botu yoxla'):
            try:
                ss['tg_bot'] = notify.bot_info(token)
            except notify.TelegramError as e:
                st.error(f'Telegram: {e}')
        if ss.get('tg_bot'):
            st.markdown(f"Bot: [@{ss['tg_bot']['username']}]({ss['tg_bot']['link']}) — qoşulmaq üçün botda **/start** yazın")
    st.caption(f"Abunəçi: {len(tg_state['chats'])}" + (' — ' + ', '.join(v['name'] for v in tg_state['chats'].values())
                                                      if tg_state['chats'] else ''))
    tg_auto = st.checkbox('Yeni xəbərdarlıqları avtomatik göndər', value=False, disabled=not (token and tg_state['chats']),
                          help='"Bu gün" sürgüsü irəli çəkiləndə həmin günlərdə yaranan xəbərdarlıqlar və eskalasiyalar göndərilir; '
                               'düymə cavabları avtomatik oxunur, "düzəldildi" cavabından sonra qənaət aktı özü gəlir.')
    ss['tg_auto_on'] = bool(tg_auto)
    fb_rows = notify.read_feedback(STATE_DIR)
    if fb_rows:
        st.caption('Son cavablar')
        st.dataframe(pd.DataFrame(fb_rows[-8:][::-1]), hide_index=True, width='stretch')
tg_ready = bool(token and tg_state['chats'])
acts_state = loop.load(STATE_DIR)
iv = loop.interventions(acts_state, off['table'], alerts)
st.sidebar.caption('🔁 ' + loop.stats_text(acts_state) + (f' · tədbir qeyd olunan tapıntı: {len(iv)}' if iv else ''))


def tg_send(text, ref, label):
    ok, errs = notify.broadcast(token, tg_state['chats'], text, ref)
    ss['tg_log'].append(f"{label}: {ok} alıcı" + (f" · xəta: {'; '.join(errs)}" if errs else ''))
    return ok, errs

tab0, tab1, tab2, tab3, tab4 = st.tabs(['📋 Rəsmi cədvəl', '📡 Canlı monitorinq', '🔍 Tapıntılar', '💰 Qənaət', '⚙️ Model'])

# ---------------- tab 0: official findings table ----------------
with tab0:
    st.markdown(f'**Hökm:** {off["verdict"]}')
    st.caption('Bütün israf hallarını avtomatik tapır, tapşırığın formatında yazır (≤25 sətir), sübutu və səbəbi ilə. '
               'Günün hissəsi: gecə 23–04 · səhər tezdən 05–07 · iş saatları 08–17 · axşam 18–22 · bütün gün · qeyri-iş günü.')
    st.download_button('⬇️ Tapıntılar cədvəli (.xlsx)', off['xlsx'], file_name='Tapintilar_cedveli.xlsx',
                       mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    st.dataframe(off['official'], hide_index=True, width='stretch')
    if tg_ready:
        b1, b2 = st.columns(2)
        if b1.button('📨 Cədvəlin xülasəsini Telegrama göndər'):
            ok, errs = tg_send(notify.summary_text(off['verdict'], off['table'], building_name), None, 'Cədvəl xülasəsi')
            (st.error if errs else st.success)(f'{ok} alıcıya göndərildi' + (f" · {'; '.join(errs)}" if errs else ''))
        if b2.button('📨 Hər sətri yoxlama siyahısı ilə göndər'):
            n = 0
            for row in off['table'].itertuples():
                ok, _ = tg_send(notify.finding_text(row, building_name, findings.TARIFF), notify.finding_ref(row), 'Tapıntı')
                n += ok
            st.success(f'{len(off["table"])} sətir, {n} mesaj göndərildi')
    c1, c2 = st.columns([2, 3])
    c1.markdown('**Qənaət (geriyə test, tapıntılar üzrə)**')
    c1.dataframe(off['savings'], hide_index=True, width='stretch')
    with c2.expander('Ətraflı: orta kVt, saatlar, kod, etibarlılıq'):
        st.dataframe(off['details'], hide_index=True, width='stretch')
    if off['acts']:
        st.markdown('**🧾 Qənaət aktları** — tapıntı bağlandıqdan sonra israfın həqiqətən dayandığını ölçür (IPMVP Seçim C)')
        st.dataframe(mv.act_table(off['acts'], interventions=iv or None), hide_index=True, width='stretch')
        if iv:
            st.caption('Operator "düzəldildi" dedikdə ölçmə tədbir tarixindən başlayır; tədbirdən sonra israf davam edirsə akt təsdiqlənmir.')
        k = st.selectbox('Akt', range(len(off['acts'])), format_func=lambda i: f"№{i + 1} · {off['acts'][i]['start']:%d.%m}–"
                         f"{off['acts'][i]['end']:%d.%m} · {off['acts'][i]['part']}")
        txt = mv.act_text(mv.act_from(off['acts'][k], intervention=iv.get(k, {}).get('day'), who=iv.get(k, {}).get('who', '')),
                          building_name)
        st.code(txt, language=None)
        if tg_ready and st.button('📨 Aktı Telegrama göndər', key=f'act{k}'):
            ok, errs = tg_send(txt, None, f'Qənaət aktı №{k + 1}')
            (st.error if errs else st.success)(f'{ok} alıcıya göndərildi' + (f" · {'; '.join(errs)}" if errs else ''))

# ---------------- tab 1: live replay ----------------
with tab1:
    seen = alerts[alerts.alarm <= today].copy()
    # everything shown is what was known on `today`: waste so far and severity from it (not the episode's final total)
    seen['so_far'] = [daily[(daily.seg == a.seg) & daily.date.between(a.start, min(a.end, today))].excess.clip(lower=0).sum()
                      for a in seen.itertuples()]
    seen['sev_now'] = [diag_severity(x) for x in seen.so_far]
    if not show_minor:
        seen = seen[seen.sev_now != 'məlumat']
    open_eps = seen[seen.end >= today]
    d_today = daily[daily.date == today]
    ytd = daily[daily.date <= today]
    waste_ytd = ytd.excess.clip(lower=0)[ytd.z > 2].sum()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('Bu gün artıq, kVt·saat', fmt(d_today.excess.sum()),
              f"{d_today.excess.sum() / max(d_today.base.sum(), 1) * 100:+.0f}% normaya görə", delta_color='inverse')
    c2.metric('Açıq israf epizodları', len(open_eps))
    c3.metric('İlin əvvəlindən israf, kVt·saat', fmt(waste_ytd), f"≈{fmt(waste_ytd * savings.TARIFF_AZN_PER_KWH)} AZN", delta_color='off')
    c4.metric('Xəbərdarlıq sayı', len(seen))

    win = hourly[(hourly.ts > today - pd.Timedelta(days=14)) & (hourly.ts < today + pd.Timedelta(days=1))]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=win.ts, y=win.base, name='Normal (baza)', line=dict(color='#E07B00', dash='dash')))
    fig.add_trace(go.Scatter(x=win.ts, y=win.kwh, name='Faktiki', line=dict(color='#1F4E78')))
    fig.add_trace(go.Scatter(x=win.ts, y=np.maximum(win.kwh, win.base), fill=None, line=dict(width=0), showlegend=False, hoverinfo='skip'))
    fig.add_trace(go.Scatter(x=win.ts, y=win.base, fill='tonexty', fillcolor='rgba(192,0,0,0.25)', line=dict(width=0),
                             name='Artıq', hoverinfo='skip'))
    fig.update_layout(height=330, margin=dict(l=10, r=10, t=70, b=10), title=dict(text='Son 14 gün, saatlıq kVt·saat', y=0.97),
                      legend=dict(orientation='h', y=1.02, yanchor='bottom'))
    st.plotly_chart(fig, width='stretch')

    st.subheader('🔔 Xəbərdarlıqlar (operatora gedən mesaj)')
    # avtomatik göndərmə: yalnız sürgü irəli çəkiləndə yaranan yeni xəbərdarlıqlar (köhnələr toplu göndərilmir)
    prev = ss.get('tg_prev_today')
    ss['tg_prev_today'] = today
    if tg_auto and tg_ready and prev is not None and today > prev:
        fresh = seen[(seen.alarm > prev) & (seen.alarm <= today)].sort_values('alarm').head(5)
        for _, a in fresh.iterrows():
            ref = notify.alert_ref(a.alarm, a.seg)
            sup = loop.suppressed(acts_state, alerts, a)
            if sup:
                ss['tg_log'].append(f"Xəbərdarlıq {a.alarm:%d.%m}: göndərilmədi — operator {sup['day']} «yanlış həyəcan» deyib")
                ss['tg_sent'].add(ref)
                continue
            if ref not in ss['tg_sent']:
                tg_send(pipeline.alert_text(a, as_of=today), ref, f'Xəbərdarlıq {a.alarm:%d.%m}')
                ss['tg_sent'].add(ref)
        for _, a in seen.iterrows():
            esc_day = a.alarm + pd.offsets.BDay(int(CATALOG[a.code].get('lag_days', 1)) + ESCALATE_DAYS)
            ref = 'E' + notify.alert_ref(a.alarm, a.seg)
            if loop.verdict(acts_state, ref) in (loop.FOUND, loop.FALSE):
                continue          # operator cavab verib: tədbir görülüb və ya yanlış həyəcan — eskalasiya lazım deyil
            if prev < esc_day <= today and a.end >= esc_day and ref not in ss['tg_sent']:
                known = today >= a.diagnosis_day or a.code_initial == a.code
                tg_send(notify.escalation_text(a, building_name, a.title if known else CATALOG[a.code_initial]['title']),
                        ref, f'Eskalasiya {a.alarm:%d.%m}')
                ss['tg_sent'].add(ref)
        for i_, p_ in enumerate(off['acts']):
            if i_ in iv:
                continue          # operatorun tədbiri var — akt aşağıdakı dövrə blokunda tədbir tarixindən ölçülür
            close_day = p_['end'] + pd.Timedelta(days=10)
            ref = f"A{p_['start']:%Y%m%d}-{p_['no']}"
            if prev < close_day <= today and ref not in ss['tg_sent']:
                a_ = mv.act_from(p_, today)
                if a_['status'] not in ('davam edir',):
                    tg_send(mv.act_text(a_, building_name), None, f"Qənaət aktı №{p_['no']}")
                    ss['tg_sent'].add(ref)
    # qapalı dövrə: operator cavablarının nəticələri (bir dəfə göndərilir; actions.json-da qeyd olunur)
    if tg_auto and tg_ready:
        for _, a in seen.iterrows():
            ref = notify.alert_ref(a.alarm, a.seg)
            e_ = acts_state.get(ref)
            if e_ and e_['verdict'] == loop.NOTFOUND and 'N' not in e_.get('sent', []):
                tg_send(loop.notfound_text(a, building_name, a.title), 'N' + ref, f'Eskalasiya (səbəb tapılmadı) {a.alarm:%d.%m}')
                loop.mark_sent(STATE_DIR, ref, 'N')
        for i_, v_ in iv.items():
            a_ = mv.act_from(off['acts'][i_], today, intervention=v_['day'], who=v_['who'])
            if a_['status'] in ('gözlənilir', 'davam edir'):
                continue
            tag = f'akt{i_}'
            if tag not in acts_state.get(v_['ref'], {}).get('sent', []):
                tg_send(mv.act_text(a_, building_name), None, f'Qənaət aktı №{i_ + 1} (tədbirdən sonra)')
                if a_['status'] == 'təsdiqlənmədi':
                    tg_send(loop.failed_text(a_, building_name), None, f'Tədbir işləmədi №{i_ + 1}')
                loop.mark_sent(STATE_DIR, v_['ref'], tag)
    if ss['tg_log']:
        with st.expander(f"📨 Telegram jurnalı ({len(ss['tg_log'])})"):
            st.text('\n'.join(ss['tg_log'][-20:][::-1]))
    if seen.empty:
        st.success('Bu tarixə qədər israf aşkarlanmayıb.')
    for _, a in seen.sort_values('alarm', ascending=False).iterrows():
        status = '🟢 bağlanıb' if a.end < today else '🔴 açıq'
        known = today >= a.diagnosis_day or a.code_initial == a.code
        title = a.title if known else CATALOG[a.code_initial]['title']
        ref = notify.alert_ref(a.alarm, a.seg)
        e_ = acts_state.get(ref)
        sup = None if e_ else loop.suppressed(acts_state, alerts, a)
        tag = f" · operator: {loop.LABEL[e_['verdict']]} {pd.Timestamp(e_['day']):%d.%m}" if e_ else (' · 🔕 operator susdurub' if sup else '')
        with st.expander(f"{a.alarm:%d.%m} · {a.sev_now.upper()} · {title} · {status} · indiyədək {fmt(a.so_far)} kVt·saat{tag}",
                         expanded=bool(a.end >= today)):
            msg = pipeline.alert_text(a, as_of=today)
            st.code(msg, language=None)
            ot = off['table']
            if len(ot):
                parts_ok = ('iş saatları', 'bütün gün') if a.seg == 'WH' else ('gecə', 'səhər tezdən', 'axşam', 'bütün gün', 'qeyri-iş günü')
                hit = ot[(ot.start <= a.end) & (ot.end >= a.start) & ot.part.isin(parts_ok)]
                for j, rr in hit.iterrows():
                    same = rr.code in (a.code, a.code_initial) or (a.code == 'OFFHOURS_RUN' and rr.code in ('WEEKEND', 'NIGHT_SCHED', 'NIGHT_AC', 'NIGHT_HEAT'))
                    st.caption(f"📋 Rəsmi cədvəl №{j + 1}: {rr.start:%d.%m}–{rr.end:%d.%m} · {rr.part} · {pipeline.fmt(rr.kwh)} kVt·saat — "
                               f"{'yekun səbəb' if not same else 'səbəb'}: {rr.cause.split(':')[0]}"
                               + ('' if same else ' (canlı xəbərdarlıq ilk günün fərziyyəsidir; yekun cədvəl bütün dövrə baxır)'))
            if e_:
                st.caption(f"🔁 Operator ({e_['who']}, {e_['source']}): {loop.LABEL[e_['verdict']]} — {pd.Timestamp(e_['day']):%d.%m.%Y}"
                           + (' → qənaət aktı bu tarixdən ölçülür (Rəsmi cədvəl tabı)' if e_['verdict'] == loop.FOUND else '')
                           + (' → oxşar xəbərdarlıqlar 14 gün avtomatik göndərilmir' if e_['verdict'] == loop.FALSE else '')
                           + (' → dərhal növbəti məsula ötürülür' if e_['verdict'] == loop.NOTFOUND else ''))
            elif sup:
                st.caption(f"🔕 Avtomatik göndərilmir: oxşar xəbərdarlığa {sup['day']} «yanlış həyəcan» cavabı verilib ({sup['who']})")
            cc = st.columns(4)
            if cc[0].button('📨 Telegram-a göndər', key=f'tg{ref}', disabled=not tg_ready,
                            help=None if tg_ready else 'Sol paneldə token daxil edin və abunəçiləri yeniləyin'):
                ok, errs = tg_send(msg, ref, f'Xəbərdarlıq {a.alarm:%d.%m}')
                ss['tg_sent'].add(ref)
                (st.error if errs else st.success)(f'{ok} alıcıya göndərildi' + (f" · {'; '.join(errs)}" if errs else ''))
            for col, (vk, lab_) in zip(cc[1:], [(loop.FOUND, '✅ Düzəldildi'), (loop.NOTFOUND, '❓ Tapılmadı'), (loop.FALSE, '↩ Yanlış')]):
                if col.button(lab_, key=f'{vk}{ref}'):
                    notify.record_feedback(STATE_DIR, ref, vk, 'operator paneli', source='panel')
                    loop.record(STATE_DIR, ref, vk, 'operator paneli', today, source='panel')
                    st.rerun()

# ---------------- tab 2: findings ----------------
with tab2:
    d = daily.groupby('date').agg(kwh=('kwh', 'sum'), base=('base', 'sum')).reset_index()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d.date, y=d.base, name='Normal (baza)', line=dict(color='#E07B00', dash='dash')))
    fig.add_trace(go.Scatter(x=d.date, y=d.kwh, name='Faktiki', line=dict(color='#1F4E78')))
    for _, a in alerts[alerts.severity != 'məlumat'].iterrows():
        fig.add_vrect(x0=a.start - pd.Timedelta(hours=12), x1=a.end + pd.Timedelta(hours=12),
                      fillcolor=SEV_COLOR[a.severity], opacity=0.12, line_width=0)
    fig.update_layout(height=380, margin=dict(l=10, r=10, t=70, b=10), title=dict(text='Gündəlik istehlak: faktiki və normal', y=0.97),
                      legend=dict(orientation='h', y=1.02, yanchor='bottom'))
    st.plotly_chart(fig, width='stretch')
    tbl = alerts.copy()
    if not show_minor:
        tbl = tbl[tbl.severity != 'məlumat']
    tbl = tbl.assign(**{'Başlanğıc': tbl.start.dt.strftime('%d.%m.%Y'), 'Son': tbl.end.dt.strftime('%d.%m.%Y'),
                        'Xəbərdarlıq günü': tbl.alarm.dt.strftime('%d.%m.%Y'),
                        'Hissə': np.where(tbl.seg == 'WH', 'iş saatları', 'iş vaxtından kənar'),
                        'Artıq, kVt·saat': tbl.excess_kwh.round(0), 'AZN': tbl.excess_azn.round(0),
                        'Səbəb': tbl.title, 'Ciddilik': tbl.severity, 'Orta T, °C': tbl.temp.round(1)})
    st.dataframe(tbl[['Başlanğıc', 'Son', 'Xəbərdarlıq günü', 'Hissə', 'Ciddilik', 'Artıq, kVt·saat', 'AZN', 'Orta T, °C', 'Səbəb']],
                 width='stretch', hide_index=True)
    if weekend.get('significant'):
        st.markdown(f"**Təkrarlanan israf — qeyri-iş günləri:** binada 2–6 nəfər olarkən gecə yükü {weekend['nw_night_kw']:.1f} kVt, "
                    f"iş günü gecəsi isə {weekend['wd_night_kw']:.1f} kVt (eyni insan sayı). Eyni saat və temperaturda fərq "
                    f"+{weekend['gap_kw']:.1f} kVt → ildə ≈{fmt(weekend['excess_kwh_year'])} kVt·saat. "
                    f"Gecə fərqi {weekend['months']} ayın {weekend['months_positive']}-də müsbətdir.")
    hm = hourly.assign(res=hourly.kwh - hourly.base).pivot_table(index='h', columns='date', values='res')
    fig = go.Figure(go.Heatmap(z=hm.values, x=hm.columns, y=hm.index, colorscale='RdBu_r', zmid=0, zmin=-150, zmax=150,
                               colorbar=dict(title='kVt')))
    fig.update_layout(height=330, margin=dict(l=10, r=10, t=30, b=10), title='İsraf xəritəsi: gün × saat (qırmızı = normadan çox)',
                      yaxis=dict(title='saat', dtick=2))
    st.plotly_chart(fig, width='stretch')

# ---------------- tab 3: savings ----------------
with tab3:
    st.markdown('**Sual:** EnerjiGöz bu datanın əvvəlindən işləsəydi, nə qədər qənaət olunardı? '
                'Rəsmi tapıntılar cədvəlinin hər sətri üçün: xəbərdarlıq israf sistemə görünən gün çıxır, tədbir səbəbə uyğun reaksiya '
                'müddətindən sonra tətbiq olunur; yalnız ondan sonrakı israf qarşısı alınmış sayılır.')
    sv = off['savings'].set_index('Ssenari')
    cols = st.columns(3)
    for c, nm, lab_ in zip(cols, ['konservativ', 'baza', 'aşkar israf (tavan)'],
                           ['Konservativ', 'Baza', 'Aşkar israf (tavan)']):
        row = sv.loc[nm]
        c.metric(lab_, f"{fmt(row['Qənaət, kVt·saat/il'])} kVt·saat", f"{fmt(row['AZN/il'])} AZN · {row['t CO₂/il']:.1f} t CO₂",
                 delta_color='off')
    pe = off['savings_rows']
    if len(pe):
        fig = go.Figure()
        lab = [f"{a:%d.%m}–{b:%d.%m} {p}" for a, b, p in zip(pd.to_datetime(pe.start), pd.to_datetime(pe.end), pe.part)]
        fig.add_trace(go.Bar(x=lab, y=pe.waste_kwh, name='Faktiki israf', marker_color='#BFBFBF'))
        fig.add_trace(go.Bar(x=lab, y=pe['avoided_baza'], name='EnerjiGöz ilə qarşısı alınardı (baza)', marker_color='#2E7D32'))
        fig.update_layout(barmode='overlay', height=360, margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation='h', y=1.02, yanchor='bottom'))
        st.plotly_chart(fig, width='stretch')
    else:
        st.info('Əhəmiyyətli israf tapılmadığı üçün qənaət sıfırdır — sistem yanlış "qənaət" iddia etmir.')
    st.caption(f'Fərziyyələr: tarif {findings.TARIFF} AZN/kVt·saat (Tarif Şurası, 29.12.2024 №19, qeyri-məişət "digər"); '
               f'CO₂ {export.CO2} kq/kVt·saat. Baza: kataloq reaksiya müddətləri, tədbirdən sonra israf 100% aradan qalxır. '
               'Konservativ: reaksiya 2× gec, tədbir 70% effektiv. Tavan: aşkar israfın hamısı.')
    with st.expander('Canlı xəbərdarlıq rejimi üzrə geriyə test (eskalasiya və qoruyucularla, müqayisə üçün)'):
        s = summary.set_index('scenario')
        st.dataframe(pd.DataFrame({'Ssenari': s.index, 'kVt·saat/il': s.total_kwh.round(0).values,
                                   'AZN/il': s.azn.round(0).values, 't CO₂': s.t_co2.round(1).values}), hide_index=True)
        st.caption('Gündəlik xəbərdarlıq mühərriki (canlı monitorinq tabı) ilə hesablanır; "yüksək" ssenari qoruyucuların '
                   'səbəbin özünün qarşısını aldığını fərz edir.')
    st.subheader('Miqyaslama')
    n = st.slider('Oxşar dövlət binalarının sayı', 1, 500, 100, 10)
    share = st.slider('Hər binada israfın payı (illik istehlakın %-i)', 2.0, 15.0, 6.0, 0.5)
    annual = hourly.kwh.sum()
    found = float(sv.loc['aşkar israf (tavan)', 'Qənaət, kVt·saat/il'])
    capture = float(sv.loc['baza', 'Qənaət, kVt·saat/il']) / found if found else 0.0
    k = n * annual * share / 100 * capture
    st.metric(f'{n} bina üçün illik qənaət (baza)', f"{fmt(k / 1000)} MVt·saat",
              f"{fmt(k * findings.TARIFF)} AZN · {fmt(k * export.CO2 / 1000)} t CO₂", delta_color='off')
    st.caption(f'Hesab: bina sayı × illik istehlak ({fmt(annual / 1000)} MVt·saat, bu bina qədər) × israf payı × tutma əmsalı. '
               f'Bu binada aşkar israf illik istehlakın {found / annual * 100:.1f}%-i, EnerjiGöz onun {capture * 100:.1f}%-nin qarşısını alardı (baza ssenari).')

# ---------------- tab 4: model ----------------
with tab4:
    st.markdown('**Baza model** — binanın öz datasından öyrənilir, anomal günləri özü kənarlaşdırır (əl ilə etiket lazım deyil). '
                'Hər rejim: saat sabiti + insan sayı + isitmə (T < Th) + soyutma (T > Tc).')
    rows = []
    names = {'WH': 'İş günü, 08–17', 'WO': 'İş günü, digər saatlar', 'NW': 'Qeyri-iş günü'}
    for k, c in coefs.items():
        m = metrics[k]
        rows.append({'Rejim': names[k], 'Th, °C': c['Th'], 'Tc, °C': c['Tc'], 'İsitmə, kVt/°C': round(c['heat'], 2),
                     'Soyutma, kVt/°C': round(c['cool'], 2), 'Hər nəfər, kVt': round(c['occ'], 3),
                     'CV(RMSE), %': round(m['cvrmse_pct'], 1), 'NMBE, %': round(m['nmbe_pct'], 2),
                     'ASHRAE G14 (≤30% / ±10%)': '✅' if m['cvrmse_pct'] <= 30 and abs(m['nmbe_pct']) <= 10 else '❌'})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    if off.get('building'):
        b = off['building']
        st.markdown('**Bina və avadanlıq iş saatları (simulyasiya)**')
        sm = b['summary']
        st.caption(f"{fmt(sm['sahə_m2'])} m² · {sm['mərtəbə']} mərtəbə × {sm['otaq_mərtəbədə']} otaq = {sm['otaq_cəmi']} otaq "
                   f"(mərtəbə {fmt(sm['mərtəbə_sahəsi_m2'])} m², otaq ≈{sm['otaq_sahəsi_m2']} m²) · EUI {sm.get('EUI_kVt_saat_m2_il', 0)} kVt·saat/m²·il. "
                   f"Qrafiklər iş rejiminə görə simulyasiya olunub və alt-sayğacların illik paylarına kalibrlənib "
                   f"(saatlıq R² = {b['fit']['r2']:.2f}).")
        c1, c2 = st.columns([2, 3])
        c1.dataframe(b['shares'], hide_index=True, width='stretch')
        which = c2.radio('Profil', list(b['profiles'].keys()), horizontal=True, label_visibility='collapsed')
        pr = b['profiles'][which]
        fig = go.Figure()
        for g in pr.columns:
            fig.add_trace(go.Scatter(x=pr.index, y=pr[g], name=building.SHORT[g], stackgroup='one', mode='none'))
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), xaxis=dict(title='saat', dtick=2), yaxis=dict(title='kVt'),
                          legend=dict(orientation='h', y=1.02, yanchor='bottom'))
        c2.plotly_chart(fig, width='stretch')
    st.markdown('**Səbəb kataloqu ("israf barmaq izləri")**')
    st.dataframe(pd.DataFrame([{'Kod': k, 'Səbəb': v['title'], 'Tədbir': v['action'], 'Məsul': v['owner'],
                                'Qoruyucu': v['guard'], 'Reaksiya, iş günü': v['lag_days']} for k, v in CATALOG.items() if k != 'UNKNOWN']),
                 hide_index=True, width='stretch')
