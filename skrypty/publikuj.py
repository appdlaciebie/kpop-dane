"""Wstawia na serwer (folder v1) to, co zatwierdzono w panelu.

python3 skrypty/publikuj.py <pliki z dokumentami z panelu>
    status "tak"    trafia do aplikacji
    status "cofnij" znika z aplikacji
    inne statusy są pomijane
python3 skrypty/publikuj.py
    wstawia wszystko jeszcze raz, po podmianie v1/dane.json przez nową paczkę

W panelu są dwa rodzaje dokumentów: propozycje nowości (zatwierdzone.json) i poprawki
tekstów, czyli te z polem klucz (poprawki.json). v1/dane.json zawsze powstaje od nowa:
baza/dane.json (ostatnia paczka) + zatwierdzone + poprawki. Skrypt niczego sam nie wysyła.
"""
import hashlib, json, pathlib, re, sys
from datetime import date, datetime, timedelta, timezone

import teksty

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


def load(path, empty):
    return json.loads(path.read_text()) if path.exists() else empty


def dump(data):
    """Taki sam zapis jak w tool/build_data.py aplikacji."""
    return json.dumps(data, ensure_ascii=False, indent=1)


def approved_data(root):
    """Dane z paczki z zatwierdzonymi wpisami, przed poprawkami tekstów."""
    data = json.loads((root / 'baza/dane.json').read_text())
    for p in load(root / 'zatwierdzone.json', {}).values():
        insert(p, data, [], date.today())
    return data


def publish(root, docs, now):
    v1, base = root / 'v1', root / 'baza'
    base.mkdir(exist_ok=True)
    raw = (v1 / 'dane.json').read_text()
    info, news = json.loads((v1 / 'wersja.json').read_text()), json.loads((v1 / 'zapowiedzi.json').read_text())
    before = load(root / 'zatwierdzone.json', {})
    fixes, labels = load(root / 'poprawki.json', {}), load(root / 'napisy.json', [])
    old_fixes = dict(fixes)

    # Inna treść niż po naszym ostatnim zapisie oznacza nową paczkę.
    mark = base / 'wynik.txt'
    if not mark.exists() or mark.read_text().strip() != hashlib.sha256(raw.encode()).hexdigest():
        fresh = json.loads(raw)
        for p in before.values():
            remove(p, fresh, [])
        (base / 'dane.json').write_text(dump(fresh))
    data = json.loads((base / 'dane.json').read_text())

    after, done, gone, bad, touched = dict(before), [], [], {}, []
    for i, p in docs.items():
        if p.get('status') not in ('tak', 'cofnij'):
            continue
        key = p.get('klucz')
        if p['status'] == 'cofnij':
            after.pop(i, None)
            fixes.pop(key, None)
            gone.append(i)
        elif key:
            fixes[key] = str(p.get('nowe', '')).strip()
            done.append(i)
        elif why := check(p, data):
            bad[i] = why
        else:
            host = re.match(r'https://(?:www\.)?([^/]+)', p['url'])[1]
            after[i] = dict(typ=p['typ'], kto=p.get('kto') or '', tytul=p['tytul'].strip(), url=p['url'],
                            zrodlo=p.get('zrodlo') or host, data=p.get('data') or '',
                            rodzaj=p.get('rodzaj') or '')
            done.append(i)
    for p in before.values():
        if p['typ'] == 'wiadomosc':
            remove(p, data, news)
    for p in after.values():
        insert(p, data, news, now.date())
    news.sort(key=lambda n: n['date'], reverse=True)

    names = {o['id']: o['name'] for k in ('artists', 'agencies') for o in data[k]}
    ids = {p['klucz']: i for i, p in docs.items() if p.get('klucz')}
    for key, why in teksty.apply(data, fixes, {x['k'] for x in labels}).items():
        bad[ids.get(key, key)] = why
        if ids.get(key) in done:
            done.remove(ids[key])
            fixes.pop(key)
    changed = [p['kto'] for i, p in after.items() if p['typ'] != 'wiadomosc' and before.get(i) != p]
    changed += [k.split('/')[1] for k, t in fixes.items() if old_fixes.get(k) != t and not k.startswith('napisy/')]
    for i in changed:
        if i in names and names[i] not in touched:
            touched.append(names[i])

    data['version'] = json.loads(raw)['version']
    if dump(data) != raw.strip():
        data['version'] = max(int(now.strftime('%Y%m%d%H%M')), data['version'] + 1)
        raw = dump(data)
        (v1 / 'dane.json').write_text(raw)
        info |= dict(version=data['version'], sha256=hashlib.sha256(raw.encode()).hexdigest())
        if touched:
            info['changes'] = ['nowe i poprawione opisy: ' + ', '.join(touched[:5])
                               + (' i inni' if len(touched) > 5 else '')]
        (v1 / 'wersja.json').write_text(json.dumps(info, ensure_ascii=False))
    mark.write_text(hashlib.sha256(raw.encode()).hexdigest() + '\n')
    (v1 / 'zapowiedzi.json').write_text(json.dumps(news, ensure_ascii=False))
    for name, value in (('zatwierdzone.json', after), ('poprawki.json', fixes)):
        (root / name).write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n')
    return dict(ids=done, zdjete=gone, bledy=bad)


if __name__ == '__main__':
    docs = {}
    for name in sys.argv[1:]:
        docs |= read_export(pathlib.Path(name).read_text())
    if len(sys.argv) > 1 and not docs:
        sys.exit('W plikach nie ma żadnych dokumentów z panelu.')
    out = publish(R, docs, datetime.now(timezone.utc))
    print(json.dumps(dict(zatwierdzone=len(out['ids']), zdjete=len(out['zdjete']), bledy=out['bledy']), ensure_ascii=False))
