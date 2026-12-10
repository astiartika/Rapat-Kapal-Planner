import io, re
from datetime import datetime, timedelta
import pdfplumber

HEADERS = ['NO','KAPAL','VOY','KADE METER','TAMBAT','BERANGKAT','EX KAPAL','BERTH','SL','BONGKAR','MUAT']
DIRECTIONS = ['Port Side Alongside','Starboard Side Alongside']

def extract_pdf(data):
    rows, warnings = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                if not table or [str(x or '').strip() for x in table[0]] != HEADERS: continue
                for raw in table[1:]:
                    if len(raw)!=11: warnings.append('Unexpected row layout'); continue
                    n,name,voy,wharf,etb,departure,ex,berth,sl,disch,load = [' '.join((x or '').split()) for x in raw]
                    if name in ('','0') or (sl=='0' and '1900' in etb): continue
                    try:
                        a,b = [datetime.strptime(x,'%d/%m/%Y %H:%M') for x in (etb,departure)]
                        match = re.match(r'([NW])\s*(\d+)',berth,re.I)
                        label = (('North' if match[1].upper()=='N' else 'West')+' Berth #'+match[2]+', JICT') if match else ('JICT' if berth.upper().startswith('JICT') else berth)
                        direction = next((d for d in DIRECTIONS if d.split(' Alongside')[0].lower() in berth.lower()),'')
                        rows.append(dict(vessel=name,voyage=voy,shipping_line=sl.upper(),wharf=wharf,ex_vessel=ex,berth=label,direction=direction,etb=a.isoformat(),departure=b.isoformat(),discharge=int(disch.replace(',','')),load=int(load.replace(',','')),closing='',qc=''))
                    except ValueError as e: warnings.append(f'Row {n} ({name}): {e}')
    if not rows: warnings.append('No valid vessel rows found. Check PDF layout; scanned PDFs are not supported.')
    return rows,warnings

def times(row):
    a,b = [datetime.fromisoformat(row[k]) for k in ('etb','departure')]
    return dict(ETB=a,ETC=a+timedelta(minutes=30),ETCplt=b-timedelta(hours=3),ETD=b-timedelta(hours=2,minutes=30))

def email_body(r):
    t=times(r)
    schedule='\n'.join(f'{k}: {v:%d %B %Y, %H:%M}' for k,v in t.items())
    return f'''Dear Colleagues,\n\nHerewith we send to you the result meeting of your Good Vessel as follow:\n\n{r['vessel']}\n\nWharf Meter: {r['wharf']}\nEx. Vessel: {r['ex_vessel']}\nBerth: {r['berth']}\nDirection: {r['direction']}\n\n{schedule}\nClosing: {r['closing']}\n\nDisch/Load: {r['discharge']:,}/{r['load']:,}\nTotal: {r['discharge']+r['load']:,}\nQC Deploy: {r['qc']}\n\nThanks for your kind attention and you cooperation, please do not hesitate to contact us for further details.\n\nBest Regards,'''

def validate(r):
    errors=[k for k in ('vessel','shipping_line','wharf','berth','direction','closing') if not str(r.get(k,'')).strip()]
    if r['direction'] not in DIRECTIONS: errors.append('invalid direction')
    if times(r)['ETD'] < times(r)['ETC']: errors.append('departure before commencement')
    if min(r['discharge'],r['load'])<0: errors.append('negative volume')
    return errors
