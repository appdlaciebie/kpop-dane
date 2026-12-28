"""Obsługuje panel online. Uruchamia go GitHub Actions (.github/workflows/panel.yml), bez Claude i bez tokenów.

python3 skrypty/panel.py             wstawia na serwer zmiany z panel/wyslij.json, zapisuje wynik
                                     w panel/wynik.json i odświeża listę tekstów panel/teksty.json
python3 skrypty/panel.py <plik>      dopisuje propozycje z pliku do panel/propozycje.json

Plik z propozycjami: {"at": czas startu przeglądu, "propozycje": [{"id": ..., "data": {...}}]}.
"""
import json, pathlib, re, sys
from datetime import datetime, timedelta, timezone

import publikuj, teksty

DAYS = 60


def send(root, now):
    """Wstawia zmiany z panelu. Zlecenie, które ma już wynik, nie jest powtarzane."""
    box = root / 'panel'
    box.mkdir(exist_ok=True)
    order, done = publikuj.load(box / 'wyslij.json', {}), publikuj.load(box / 'wynik.json', {})
    new = order.get('at', '') > done.get('at', '')
    docs = {r['id']: r['data'] for r in order.get('zmiany', [])} if new else {}
    out = publikuj.publish(root, docs, now)
    if new:
        (box / 'wynik.json').write_text(json.dumps(dict(at=order['at'], bledy=out['bledy']), ensure_ascii=False) + '\n')
    rows = teksty.export(publikuj.approved_data(root), publikuj.load(root / 'poprawki.json', {}),
                         publikuj.load(root / 'napisy.json', []))
    teksty.save(rows, box / 'teksty.json')
    return out


def propose(root, new, now):
    """Zwraca {id: opis błędu} dla propozycji, które nie weszły. Znane id zostają bez zmian."""
    box = root / 'panel'
    box.mkdir(exist_ok=True)
    data = json.loads((root / 'v1/dane.json').read_text())
    old = publikuj.load(box / 'propozycje.json', {})
    since = (now - timedelta(days=DAYS)).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = [r for r in old.get('propozycje', []) if r['data'].get('dodano', '') >= since]
    known, bad = {r['id'] for r in rows}, {}
    for r in new['propozycje']:
        p = r['data']
        why = publikuj.check(p, data)
        if not re.fullmatch(r'[\w-]{3,80}', r['id'], re.A):
            why = 'id może mieć tylko litery bez polskich znaków, cyfry, - i _'
        if r['id'] in known:
            why = 'jest już w panelu'
        if why:
            bad[r['id']] = why
            continue
        known.add(r['id'])
        rows.append(dict(id=r['id'], data=p | dict(status='czeka', dodano=new['at'])))
    out = dict(at=max(new['at'], old.get('at', '')), propozycje=rows)
    (box / 'propozycje.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    return bad


if __name__ == '__main__':
    now = datetime.now(timezone.utc)
    if len(sys.argv) == 2:
        new = json.loads(pathlib.Path(sys.argv[1]).read_text())
        bad = propose(publikuj.R, new, now)
        print(json.dumps(dict(dopisane=len(new['propozycje']) - len(bad), pominiete=bad), ensure_ascii=False))
    elif len(sys.argv) == 1:
        out = send(publikuj.R, now)
        print(json.dumps(dict(zatwierdzone=len(out['ids']), zdjete=len(out['zdjete']), bledy=out['bledy']), ensure_ascii=False))
    else:
        sys.exit(__doc__)
