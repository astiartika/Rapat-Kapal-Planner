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

def parse_closing(value):
    value = str(value or '').strip()
    try: return datetime.fromisoformat(value)
    except ValueError: pass
    for fmt in ('%d %b %Y, %H:%M', '%d %B %Y, %H:%M', '%d/%m/%Y %H:%M', '%d %b %Y %H:%M'):
        try: return datetime.strptime(value, fmt)
        except ValueError: pass
    raise ValueError('Closing must include date and time')

def format_date(value):
    return value.strftime('%d %b %Y, %H:%M')

def format_qc(value):
    value = str(value or '').strip()
    if not value: return ''
    match = re.fullmatch(r'(\d+)\s*/\s*(\d+)\s*(?:units)?', value, re.I)
    return f'{match[1]}/{match[2]} units' if match else value

def email_body(r):
    try: schedule = [(k,format_date(v)) for k,v in times(r).items()]
    except (ValueError, TypeError): schedule = [(k,'Invalid date') for k in ('ETB','ETC','ETCplt','ETD')]
    try: closing = format_date(parse_closing(r.get('closing')))
    except ValueError: closing = r.get('closing','')
    groups = [[('Wharf Meter',r['wharf']),('Ex. Vessel',r['ex_vessel']),('Berth',r['berth']),('Direction',r['direction'])],schedule+[('Closing',closing)],[('Disch/Load',f"{r['discharge']:,}/{r['load']:,}"),('Total',f"{r['discharge']+r['load']:,}"),('QC Deploy',format_qc(r.get('qc')))]]
    details = '\n\n'.join('\n'.join(f'{k:<12}: {v}' for k,v in group) for group in groups)
    return f"Dear Colleagues,\n\nHerewith we send to you the result meeting of your Good Vessel as follow:\n\n{r['vessel']}\n\n{details}\n\nThanks for your kind attention and you cooperation, please do not hesitate to contact us for further details.\n\nBest Regards,"

def validate(r):
    errors=[k for k in ('vessel','shipping_line','wharf','berth','direction','closing') if not str(r.get(k,'')).strip()]
    if r['direction'] not in DIRECTIONS: errors.append('invalid direction')
    try:
        if times(r)['ETD'] < times(r)['ETC']: errors.append('departure before commencement')
    except (ValueError, TypeError): errors.append('invalid schedule')
    try: parse_closing(r.get('closing'))
    except ValueError: errors.append('invalid closing date/time')
    if r.get('qc') and not re.fullmatch(r'\d+/\d+ units', format_qc(r['qc'])): errors.append('QC must be #/# units')
    if min(r['discharge'],r['load'])<0: errors.append('negative volume')
    return errors
