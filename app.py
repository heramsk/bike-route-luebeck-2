import streamlit as st
import requests, time
from pathlib import Path
import os
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
from threading import Lock
from PIL import Image, ImageOps
import folium
from streamlit_folium import st_folium

st.set_page_config(page_title='Bike Route Lübeck', page_icon='🚲', layout='centered')
st.markdown('''<style>
.stApp {background:#f5f9ff;color:#18365b} .block-container{max-width:620px;padding-top:2rem;padding-bottom:3rem} h1,h2,h3{color:#18365b} .stButton button,.stLinkButton a{border-radius:24px;min-height:48px;width:100%} [data-testid="stVerticalBlockBorderWrapper"]{background:white;border-radius:20px} .hero{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0 24px}.hero h1{font-size:32px;line-height:1.15}.hero svg{width:42%;max-width:200px}.score{font-size:32px;font-weight:bold;color:#287647} </style>''',unsafe_allow_html=True)
for k,v in dict(page='Start',origin='Lübeck Holstentor',destination='Kanalstraße',preference='Fahrradfreundlich',routes=None,selected=0).items():
    if k not in st.session_state: st.session_state[k]=v

def go(page): st.session_state.page=page

def swap():
    st.session_state.origin,st.session_state.destination=st.session_state.destination,st.session_state.origin

def get_json(url, params, service):
    try:
        r = requests.get(url, params=params, headers={'User-Agent':'BikeRouteLuebeckEducationalPrototype/1.1','Accept':'application/json'}, timeout=35)
        r.raise_for_status()
    except requests.RequestException as e:
        raise ValueError(f'{service}: Netzwerkfehler ({e})') from e
    try:
        return r.json()
    except ValueError as e:
        raise ValueError(f'{service}: keine JSON-Antwort (HTTP {r.status_code}). Bitte später erneut versuchen.') from e

@st.cache_data(ttl=86400,show_spinner=False)
def locate(q):
    q=q.strip()
    if not q: raise ValueError('Bitte Start und Ziel eingeben.')
    query=q if 'lübeck' in q.lower() else q+', Lübeck, Deutschland'
    errors=[]
    try:
        data=get_json('https://photon.komoot.io/api/', {'q':query,'limit':5,'lat':53.867,'lon':10.687,'lang':'de'}, 'Photon')
        for f in data.get('features',[]):
            p=f.get('properties',{})
            if any('lübeck' in str(p.get(k,'')).lower() for k in ('city','county','district','name')):
                x,y=f['geometry']['coordinates'][:2]
                return [float(x),float(y)]
        errors.append('Photon: kein passender Treffer in Lübeck')
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        errors.append(str(e))
    try:
        data=get_json('https://nominatim.openstreetmap.org/search',{'q':query,'format':'jsonv2','limit':1,'countrycodes':'de'},'Nominatim')
        if data: return [float(data[0]['lon']),float(data[0]['lat'])]
        errors.append('Nominatim: Ort nicht gefunden')
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        errors.append(str(e))
    raise ValueError('Adresssuche für '+q+': '+' | '.join(errors))

@st.cache_data(ttl=3600,show_spinner=False)
def route(profile,a,b):
    data=get_json('https://brouter.de/brouter',{'profile':profile,'lonlats':'|'.join(','.join(map(str,p)) for p in (a,b)),'alternativeidx':0,'format':'geojson'},'BRouter '+profile)
    f=data['features'][0]; p=f['properties']
    return dict(coords=[[c[1],c[0]] for c in f['geometry']['coordinates']],km=float(p['track-length'])/1000,minutes=float(p['total-time'])/60)

@st.cache_resource(show_spinner=False)
def model():
    import tensorflow as tf
    base = Path(__file__).resolve().parent
    net = tf.keras.models.load_model(base / 'keras_model.h5', compile=False)
    labels = [line.strip().split(maxsplit=1)[1] for line in (base / 'labels.txt').read_text(encoding='utf-8').splitlines() if line.strip()]
    if net.output_shape[-1] != len(labels):
        raise ValueError('Modell und labels.txt passen nicht zusammen.')
    return net, labels, Lock()

page=st.session_state.page
if page=='Start':
    st.markdown('''<div class="hero"><div><h1>🚲<br>BIKE ROUTE<br>LÜBECK</h1>Fahrradfreundliche Routen für Lübeck</div><svg viewBox="0 0 180 190" fill="none" stroke="#18365b" stroke-width="3" stroke-linejoin="round"><path d="M8 178V92L34 12 60 92V178ZM120 178V92L146 12 172 92V178ZM60 178V83H70V70H80V57H90V45H100V57H110V70H120V178ZM8 112H60M8 145H60M120 112H172M120 145H172M78 178V151Q90 130 102 151V178M72 96H108M72 120H108"/><path d="M28 100v9m12-9v9m100-9v9m12-9v9m-72-7v12m10-12v12m10-12v12"/></svg></div>''',unsafe_allow_html=True)
    with st.container(border=True):
        st.text_input('◉ Start',key='origin');st.button('⇅ Start und Ziel tauschen',on_click=swap);st.text_input('📍 Ziel',key='destination')
    with st.container(border=True): st.radio('Route bevorzugen',['Fahrradfreundlich','Schnell'],horizontal=True,key='preference')
    if st.button('➤ Route finden',type='primary'):
        try:
            with st.spinner('Route wird berechnet …'):
                a=locate(st.session_state.origin);time.sleep(1.1);b=locate(st.session_state.destination)
                results=[]; labels=[]; errors=[]
                for profile,label in [('trekking','🚲 Fahrradfreundliche Route'),('fastbike','⚡ Zügige Fahrradroute')]:
                    try:
                        results.append(route(profile,a,b)); labels.append(label)
                    except Exception as exc: errors.append(str(exc))
                if not results: raise ValueError(' | '.join(errors))
                st.session_state.routes=results; st.session_state.route_labels=labels; st.session_state.route_errors=errors
                st.session_state.ends=[a,b];st.session_state.selected=int(len(results)==2 and st.session_state.preference=='Schnell');go('Karte');st.rerun()
        except Exception as e: st.error(f'Routenplanung fehlgeschlagen: {e}')
elif page=='Karte':
    st.title('Route')
    for error in st.session_state.get('route_errors',[]): st.warning(error)
    m=folium.Map(location=[53.867,10.687],zoom_start=13)
    routes=st.session_state.routes
    if routes:
        r=routes[st.session_state.selected];folium.PolyLine(r['coords'],color='#2369bb',weight=6).add_to(m);m.fit_bounds(r['coords'])
        for p,label in zip(st.session_state.ends,['Start','Ziel']): folium.Marker(p[::-1],tooltip=label).add_to(m)
    st_folium(m,height=340,use_container_width=True,returned_objects=[],key='map'+str(st.session_state.selected))
    if routes:
        for i,(r,label) in enumerate(zip(routes,st.session_state.get('route_labels',['🚲 Fahrradfreundliche Route','⚡ Zügige Fahrradroute']))):
            with st.container(border=True):
                st.button(label,key=f'route{i}',type='primary' if i==st.session_state.selected else 'secondary',on_click=lambda j=i:st.session_state.update(selected=j));st.write(f"◷ {r['minutes']:.0f} min  ·  {r['km']:.1f} km");st.caption('Radweganteil nicht verfügbar')
        a,b=st.session_state.ends
        st.link_button('➤ Navigation starten',f'https://www.google.com/maps/dir/?api=1&origin={a[1]},{a[0]}&destination={b[1]},{b[0]}&travelmode=bicycling');st.caption('Externe Navigation kann eine andere Route berechnen.')
    else: st.info('Wähle zuerst Start und Ziel.')
else:
    st.title('📷 KI-Scan')
    mode=st.radio('Bildquelle',['Foto hochladen','Kamera'],horizontal=True)
    file=st.file_uploader('Straßenbild auswählen',type=['jpg','jpeg','png']) if mode=='Foto hochladen' else st.camera_input('Straßenbild aufnehmen')
    st.caption('Nur im Stillstand fotografieren. Möglichst keine erkennbaren Personen oder Kennzeichen aufnehmen.')
    if file:
        try:
            im=Image.open(file)
            if im.width*im.height>25000000: raise ValueError('Bild zu groß')
            im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1800,1800));st.image(im,use_container_width=True)
            if st.button('Bild analysieren',type='primary'):
                with st.spinner('Deine KI analysiert das Bild …'):
                    import numpy as np
                    net, labels, lock = model()
                    img = ImageOps.fit(im, (224, 224), Image.Resampling.LANCZOS)
                    batch = np.asarray(img, dtype=np.float32)[None, ...] / 127.5 - 1.0
                    with lock:
                        probs = net(batch, training=False).numpy()[0]
                    idx = int(np.argmax(probs))
                    label = labels[idx]
                    with st.container(border=True):
                        st.subheader('KI-Bewertung')
                        st.metric(label, f'{probs[idx]*100:.1f} % Modellwahrscheinlichkeit', delta_color='off')
                        for name, prob in zip(labels, probs):
                            st.progress(float(np.clip(prob, 0, 1)), text=f'{name}: {prob*100:.1f} %')
                        st.caption('Modellwahrscheinlichkeit ist keine garantierte Trefferquote.')
        except Exception as e: st.error('KI oder Bildverarbeitung fehlgeschlagen.');st.exception(e)
    st.info('Die KI bewertet einzelne Bilder, nicht die Verkehrssicherheit oder die gesamte Route.')
st.divider()
for col,(label,target) in zip(st.columns(3),[('⌂ Start','Start'),('▤ Karte','Karte'),('◎ KI-Scan','KI-Scan')]):
    col.button(label,key='nav'+target,on_click=go,args=(target,),type='primary' if page==target else 'secondary')
