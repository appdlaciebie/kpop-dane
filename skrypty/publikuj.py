"""Wstawia na serwer (folder v1) to, co zatwierdzono w panelu.

python3 skrypty/publikuj.py <plik z propozycjami z panelu>
    status "tak"    trafia do aplikacji
    status "cofnij" znika z aplikacji
    inne statusy są pomijane
python3 skrypty/publikuj.py
    wstawia wszystko z zatwierdzone.json jeszcze raz, po podmianie v1/dane.json

Zatwierdzone wpisy zostają w zatwierdzone.json. Skrypt niczego sam nie wysyła.
"""
import hashlib, json, pathlib, re, sys
from datetime import date, datetime, timedelta, timezone

R = pathlib.Path(__file__).resolve().parent.parent
NEWS_DAYS = 90
TYPES = ('wiadomosc', 'ciekawostka', 'osiagniecie')


def read_export(text):
    """Dokumenty z panelu: lista JSON albo po jednym {"id", "data"} w wierszu."""
    try:
        rows = json.loads(text)
        rows = rows if isinstance(rows, list) else rows.get('documents') or rows.get('docs') or [rows]
    except json.JSONDecodeError:
        rows = []
        for line in text.splitlines():
            if line.strip().startswith('{'):
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return {r['id']: r['data'] for r in rows if isinstance(r, dict) and 'id' in r and isinstance(r.get('data'), dict)}


def check(p, data):
    """Zwraca opis błędu albo None."""
    artists = {a['id'] for a in data['artists']}
    known = artists | {g['id'] for g in data['agencies']}
    text = p.get('tytul')
    if p.get('typ') not in TYPES:
        return 'nieznany typ'
    if not isinstance(text, str) or not 5 <= len(text.strip()) <= 400:
        return 'tekst musi mieć od 5 do 400 znaków'
    if not re.match(r'https://[^\s/]+\.[^\s]+$', str(p.get('url', ''))):
        return 'adres musi zaczynać się od https://'
    if p['typ'] == 'osiagniecie' and p.get('kto') not in artists:
        return 'nie ma takiego artysty'
    if p['typ'] == 'ciekawostka' and p.get('kto') not in known:
        return 'nie ma takiego artysty ani wytwórni'
    if p['typ'] == 'wiadomosc':
        if p.get('rodzaj') not in ('soon', 'out', 'other'):
            return 'zły rodzaj wiadomości'
        try:
            date.fromisoformat(p.get('data', ''))
        except (TypeError, ValueError):
            return 'zła data'


def owner(data, who):
    return next((x for k in ('artists', 'agencies') for x in data[k] if x['id'] == who), None)


def remove(p, data, news):
    if p['typ'] == 'wiadomosc':
        news[:] = [n for n in news if (n['url'], n['title']) != (p['url'], p['tytul'])]
    elif o := owner(data, p['kto']):
        if p['typ'] == 'ciekawostka':
            o['facts'] = [f for f in o.get('facts', []) if f['text'] != p['tytul']]
        else:
            o['achievements'] = [t for t in o['achievements'] if t != p['tytul']]


def insert(p, data, news, today):
    if p['typ'] == 'wiadomosc':
        if p['data'] >= (today - timedelta(days=NEWS_DAYS)).isoformat():
            news.append(dict(date=p['data'], artist=p['kto'], title=p['tytul'], url=p['url'],
                             source=p['zrodlo'], kind=p['rodzaj']))
    elif o := owner(data, p['kto']):
        if p['typ'] == 'ciekawostka':
            if all(f['text'] != p['tytul'] for f in o.get('facts', [])):
                o.setdefault('facts', []).append(dict(text=p['tytul'], source=p['url']))
        elif p['tytul'] not in o['achievements']:
            o['achievements'].append(p['tytul'])


def publish(root, docs, now):
    v1, store = root / 'v1', root / 'zatwierdzone.json'
    raw = (v1 / 'dane.json').read_text()
    data, info = json.loads(raw), json.loads((v1 / 'wersja.json').read_text())
    news = json.loads((v1 / 'zapowiedzi.json').read_text())
    before = json.loads(store.read_text()) if store.exists() else {}
    after, done, gone, bad, touched = dict(before), [], [], {}, []
    for i, p in docs.items():
        if p.get('status') == 'cofnij':
            after.pop(i, None)
            gone.append(i)
        elif p.get('status') == 'tak':
            if why := check(p, data):
                bad[i] = why
                continue
            host = re.match(r'https://(?:www\.)?([^/]+)', p['url'])[1]
            after[i] = dict(typ=p['typ'], kto=p.get('kto') or '', tytul=p['tytul'].strip(), url=p['url'],
                            zrodlo=p.get('zrodlo') or host, data=p.get('data') or '',
                            rodzaj=p.get('rodzaj') or '')
            done.append(i)
    for p in before.values():
        remove(p, data, news)
    for p in after.values():
        insert(p, data, news, now.date())
    news.sort(key=lambda n: n['date'], reverse=True)
    for i, p in after.items():
        if p['typ'] != 'wiadomosc' and before.get(i) != p and (o := owner(data, p['kto'])):
            if o['name'] not in touched:
                touched.append(o['name'])

    # Taki sam zapis jak w tool/build_data.py aplikacji.
    if json.dumps(data, ensure_ascii=False, indent=1) != raw.strip():
        data['version'] = max(int(now.strftime('%Y%m%d%H%M')), data['version'] + 1)
        raw = json.dumps(data, ensure_ascii=False, indent=1)
        (v1 / 'dane.json').write_text(raw)
        info |= dict(version=data['version'], sha256=hashlib.sha256(raw.encode()).hexdigest())
        if touched:
            info['changes'] = ['nowe ciekawostki i osiągnięcia: ' + ', '.join(touched[:5])
                               + (' i inni' if len(touched) > 5 else '')]
        (v1 / 'wersja.json').write_text(json.dumps(info, ensure_ascii=False))
    (v1 / 'zapowiedzi.json').write_text(json.dumps(news, ensure_ascii=False))
    store.write_text(json.dumps(after, ensure_ascii=False, indent=1) + '\n')
    return dict(ids=done, zdjete=gone, bledy=bad)


if __name__ == '__main__':
    docs = read_export(pathlib.Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else {}
    if len(sys.argv) > 1 and not docs:
        sys.exit('W pliku nie ma żadnych propozycji.')
    out = publish(R, docs, datetime.now(timezone.utc))
    print(json.dumps(dict(zatwierdzone=len(out['ids']), zdjete=len(out['zdjete']), bledy=out['bledy']), ensure_ascii=False))
