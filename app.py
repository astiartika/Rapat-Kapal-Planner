import hashlib, json, re, hmac, smtplib, ssl
from email.message import EmailMessage
import streamlit as st
import requests, msal
from supabase import create_client
from core import extract_pdf, email_body, validate, DIRECTIONS, times
from datetime import datetime, timezone

st.set_page_config(page_title='Vessel Meeting Automation',page_icon='🚢',layout='wide')
st.title('Vessel Meeting Automation')
try:
    password=st.secrets['app']['password']
    db=create_client(st.secrets['supabase']['url'],st.secrets['supabase']['service_role_key'])
except Exception:
    st.error('Configure .streamlit/secrets.toml before starting. See README.'); st.stop()
if not st.session_state.get('authenticated'):
    with st.form('login'):
        entered=st.text_input('Application password',type='password')
        if st.form_submit_button('Sign in'):
            if hmac.compare_digest(entered,password): st.session_state.authenticated=True; st.rerun()
            else: st.error('Incorrect password')
    st.stop()
if st.sidebar.button('Sign out'):
    st.session_state.clear(); st.rerun()
page=st.sidebar.radio('Navigation',['Dashboard','Upload PPSA','Vessel Review','Email Distribution','Settings','History'])

def fetch(table): return db.table(table).select('*').order('id' if table!='shipping_line_recipients' else 'code').execute().data

def mappings(): return {x['code']:x for x in fetch('shipping_line_recipients')}

def addresses(s):
    out=list(dict.fromkeys(x.strip() for x in re.split(r'[,;\n]',s) if x.strip()))
    if any(not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',x) for x in out): raise ValueError('Invalid email address')
    return out

def send_graph(to,cc,subject,body):
    g=st.secrets['graph']
    client=msal.ConfidentialClientApplication(g['client_id'],authority='https://login.microsoftonline.com/'+g['tenant_id'],client_credential=g['client_secret'])
    token=client.acquire_token_for_client(scopes=['https://graph.microsoft.com/.default'])
    if 'access_token' not in token: raise RuntimeError('Graph authentication failed')
    from urllib.parse import quote
    response=requests.post('https://graph.microsoft.com/v1.0/users/'+quote(g['sender'],safe='')+'/sendMail',headers={'Authorization':'Bearer '+token['access_token']},json={'message':{'subject':subject,'body':{'contentType':'Text','content':body},'toRecipients':[{'emailAddress':{'address':x}} for x in to],'ccRecipients':[{'emailAddress':{'address':x}} for x in cc]},'saveToSentItems':True},timeout=30)
    return response.status_code

def provider_ready(provider):
    section = st.secrets.get('gmail' if provider == 'gmail' else 'graph', {})
    fields = ('sender', 'app_password') if provider == 'gmail' else ('sender', 'tenant_id', 'client_id', 'client_secret')
    return all(str(section.get(k, '')).strip() for k in fields)

def send_gmail(to, cc, subject, body):
    g = st.secrets['gmail']
    msg = EmailMessage()
    msg['From'] = g['sender']
    msg['To'] = ', '.join(to)
    if cc: msg['Cc'] = ', '.join(cc)
    msg['Subject'] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL('smtp.gmail.com', 465, context=ssl.create_default_context(), timeout=30) as smtp:
        smtp.login(g['sender'], g['app_password'].replace(' ', ''))
        refused = smtp.send_message(msg)
    return ('unknown', 'Some recipients refused; verify before retrying') if refused else ('accepted', 'Accepted by Gmail SMTP')

if page=='Dashboard':
    a,b,c=st.columns(3)
    a.metric('Saved vessels',len(fetch('vessel_schedules'))); b.metric('Shipping lines',len(mappings())); c.metric('Accepted emails',sum(x['status']=='accepted' for x in fetch('email_logs')))
    st.info('Upload PPSA → Review vessels → Configure recipients → Preview and send.')
elif page=='Upload PPSA':
    f=st.file_uploader('Daily PPSA PDF',type=['pdf'])
    if f and st.button('Extract PDF'):
        data=f.getvalue(); uid=hashlib.sha256(data).hexdigest()
        try:
            rows,warnings=extract_pdf(data)
            st.session_state.extraction=(uid,f.name,rows,warnings)
        except Exception as e: st.error(f'Extraction failed: {e}')
    if 'extraction' in st.session_state:
        uid,name,rows,warnings=st.session_state.extraction
        for w in warnings: st.warning(w)
        st.dataframe(rows)
        if rows and st.button('Save extracted vessels'):
            db.table('upload_history').upsert({'id':uid,'filename':name}).execute()
            for i,r in enumerate(rows):
                db.table('vessel_schedules').upsert({'id':f'{uid}:{i}','upload_id':uid,'data':r},ignore_duplicates=True).execute()
            st.success('Saved. Existing reviewed rows were not overwritten.')
elif page=='Settings':
    st.subheader('Shipping line recipient mapping')
    m=mappings(); choice=st.selectbox('Select mapping',['New shipping line']+list(m))
    old=m.get(choice,{})
    with st.form('mapping'):
        code=st.text_input('Shipping line code (PDF SL)',old.get('code',''),disabled=bool(old))
        name=st.text_input('Shipping line name',old.get('name',''))
        to=st.text_area('To (comma, semicolon or newline separated)', '\n'.join(old.get('recipients',[])))
        cc=st.text_area('CC (optional)','\n'.join(old.get('cc',[])))
        if st.form_submit_button('Save mapping'):
            try:
                recipients=addresses(to); copies=addresses(cc)
                if not code.strip() or not name.strip() or not recipients: raise ValueError('Code, name and To are required')
                db.table('shipping_line_recipients').upsert(dict(code=code.strip().upper(),name=name.strip(),recipients=recipients,cc=copies)).execute(); st.success('Mapping saved')
            except ValueError as e: st.error(str(e))
    st.dataframe(list(m.values()))
elif page in ('Vessel Review','Email Distribution'):
    records=fetch('vessel_schedules'); uploads=fetch('upload_history')
    if not uploads or not records: st.info('Upload a PPSA first.'); st.stop()
    upload=st.selectbox('PPSA document',uploads,format_func=lambda x:f"{x['filename']} | {x['created_at'][:19]}")
    records=[x for x in records if x['upload_id']==upload['id']]
    if not records: st.stop()
    if page=='Vessel Review':
        rec=st.selectbox('Vessel',records,format_func=lambda x:x['data']['vessel']+' / '+x['data']['voyage']); r=dict(rec['data'])
        with st.form('review_'+rec['id']):
            for k in ('vessel','voyage','shipping_line','wharf','ex_vessel','berth','etb','departure','closing','qc'):
                r[k]=st.text_input(k.replace('_',' ').title()+(' (YYYY-MM-DDTHH:MM)' if k in ('etb','departure') else ''),r[k])
            r['direction']=st.selectbox('Direction',['']+DIRECTIONS,index=(['']+DIRECTIONS).index(r['direction']))
            for k in ('discharge','load'): r[k]=st.number_input(k.title(),min_value=0,value=r[k],step=1)
            if st.form_submit_button('Save reviewed vessel'):
                try:
                    errors=validate(r)
                    if errors: st.error('Check: '+', '.join(errors))
                    else:
                        r['shipping_line']=r['shipping_line'].strip().upper(); r['reviewed']=True
                        db.table('vessel_schedules').update({'data':r,'updated_at':datetime.now(timezone.utc).isoformat()}).eq('id',rec['id']).execute(); st.success('Reviewed vessel saved')
                except ValueError: st.error('Invalid date/time format')
        st.write('Calculated schedule',times(rec['data'])); st.code(email_body(rec['data']),language=None)
    else:
        m = mappings(); jobs = []
        config = st.secrets.get('email', {})
        providers = ['gmail', 'outlook']
        default = config.get('default_provider', 'gmail')
        provider = st.radio('Email provider', providers, index=providers.index(default) if default in providers else 0, format_func=lambda p: 'Gmail' if p == 'gmail' else 'Microsoft Outlook', horizontal=True)
        ready = provider_ready(provider)
        enabled = config.get('live_enabled', False) is True
        section = st.secrets.get('gmail' if provider == 'gmail' else 'graph', {})
        st.caption('Sender: ' + str(section.get('sender', '') or 'Not configured'))
        st.info('Credentials configured (not verified)' if ready else 'Provider not configured')
        live = st.toggle('Live sending', value=False, disabled=not (ready and enabled))
        if not enabled: st.caption('Live sending disabled in Streamlit Secrets.')
        for rec in records:
            r = rec['data']; mapping = m.get(r['shipping_line'], {}); errors = validate(r)
            with st.expander(r['vessel']+' | '+r['shipping_line']):
                to = st.text_area('To', '\n'.join(mapping.get('recipients', [])), key='to'+rec['id'])
                cc = st.text_area('CC (optional)', '\n'.join(mapping.get('cc', [])), key='cc'+rec['id'])
                try:
                    recipients = addresses(to); copies = addresses(cc)
                    if not recipients: errors.append('To required')
                except ValueError:
                    recipients = []; copies = []; errors.append('Invalid email address')
                if not r.get('reviewed'): errors.append('Review required')
                st.code(email_body(r), language=None)
                if errors: st.warning('Not ready: '+', '.join(errors))
                picked = st.checkbox('Include vessel', value=False, disabled=bool(errors), key='pick'+rec['id'])
                if picked and not errors: jobs.append((rec, dict(recipients=recipients, cc=copies)))
        st.caption(f'{len(jobs)} vessel(s) selected')
        confirm = st.checkbox('I verified the vessel details and recipients') if live else False
        if st.button('Send selected emails' if live else 'Run dry test', disabled=not jobs or (live and not confirm)):
            for rec, mapping in jobs:
                r=rec['data']; subject=f"Meeting Result - {r['vessel']} - {r['voyage']}"; body=email_body(r)
                if not live: st.success('Dry run only: '+subject); continue
                if not (enabled and ready and confirm): st.error('Live sending not authorized'); break
                payload=dict(vessel_id=rec['id'],recipients=mapping['recipients'],cc=mapping['cc'],subject=subject,body=body)
                key=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
                try: db.table('email_logs').insert(dict(id=key,status='pending',**payload)).execute()
                except Exception: st.warning('Could not claim send (duplicate or database error): '+subject); continue
                try:
                    if provider == 'gmail': result, detail = send_gmail(mapping['recipients'],mapping['cc'],subject,body)
                    else:
                        status=send_graph(mapping['recipients'],mapping['cc'],subject,body)
                        result='accepted' if status==202 else 'rejected'; detail=f'Outlook HTTP {status}'
                except Exception: result='unknown'; detail='Authentication or transport error; verify before retrying'
                try: db.table('email_logs').update(dict(status=result,detail=provider+': '+detail)).eq('id',key).execute()
                except Exception: st.error('Log update failed; check Sent Items before retrying'); continue
                if result=='accepted': st.success(subject+' accepted by '+provider)
                else: st.error(subject+' — '+detail)

else:
    st.subheader('Email history'); st.dataframe(fetch('email_logs'))
    st.subheader('Upload history'); st.dataframe(fetch('upload_history'))
