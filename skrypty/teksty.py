"""Teksty aplikacji, które można poprawiać w panelu.

python3 skrypty/teksty.py <plik wyjściowy>
    zapisuje listę wszystkich tekstów dla panelu

Każdy tekst ma stały klucz, na przykład artists/bts/members/RM/about. Klucz pozycji
na liście (ciekawostki, osiągnięcia) zawiera skrót jej pierwotnej treści, dlatego nie
zależy od kolejności. Poprawki leżą w poprawki.json, a publikuj.py nakłada je na dane
z paczki, więc przeżywają podmianę danych.
"""
import hashlib, json, pathlib, re, sys

R = pathlib.Path(__file__).resolve().parent.parent
MAX = 1500
PROFILE = [('path', 'Droga na scenę'), ('power', 'Mocne strony'), ('uphill', 'Trudności')]
# Te pola aplikacja pokazuje zawsze, więc nie mogą być puste.
REQUIRED = ('name', 'title', 'text', 'a')


def short(text):
    return hashlib.sha1(text.encode()).hexdigest()[:10]


class Slot:
    """Jedno pole: obiekt, w którym leży, i nazwa pola. path to pola do utworzenia po drodze."""

    def __init__(self, key, who, label, parent, name, group=None):
        self.key, self.who, self.label = key, who, label
        self.parent, self.name, self.group = parent, name, group

    @property
    def box(self):
        return self.parent if self.group is None else self.parent.get(self.group) or {}

    def get(self):
        if isinstance(self.box, list):
            return self.box[self.name]
        return self.box.get(self.name) or ''

    def set(self, value):
        if self.group is not None and self.group not in self.parent:
            self.parent[self.group] = {self.name: value}
        else:
            self.box[self.name] = value


class Item:
    """Pozycja listy: sam tekst albo obiekt z polem text. Można ją też usunąć."""

    def __init__(self, key, who, label, items, index):
        self.key, self.who, self.label, self.items, self.index = key, who, label, items, index

    def get(self):
        x = self.items[self.index]
        return x if isinstance(x, str) else x['text']

    def set(self, value):
        x = self.items[self.index]
        self.items[self.index] = value if isinstance(x, str) else {**x, 'text': value}


def _items(key, who, label, items):
    return [Item(f'{key}/{short(x if isinstance(x, str) else x["text"])}', who, label, items, i)
            for i, x in enumerate(items or [])]


def slots(data):
    """[(id wpisu, rodzaj, nazwa, [pola])] w kolejności, w jakiej pokazuje je panel."""
    out, agencies = [], {g['id'] for g in data['agencies']}
    for g in data['agencies']:
        k = 'agencies/' + g['id']
        out.append((g['id'], 'agencja', g['name'], [
            *(Slot(f'{k}/{n}', '', l, g, n) for n, l in [
                ('name', 'Nazwa'), ('hangul', 'Nazwa po koreańsku'), ('founder', 'Założyciel'),
                ('city', 'Miasto'), ('about', 'Opis')]),
            *_items(k + '/facts', '', 'Ciekawostka', g.get('facts'))]))
    for a in data['artists']:
        k = 'artists/' + a['id']
        f = [Slot(f'{k}/{n}', '', l, a, n) for n, l in [
            ('name', 'Nazwa'), ('hangul', 'Nazwa po koreańsku'), ('kind', 'Rodzaj'),
            ('about', 'Krótki opis'), ('story', 'Dłuższy opis')]]
        if a.get('profile') or not a['members']:
            f += [Slot(f'{k}/profile/{n}', '', l, a, n, 'profile') for n, l in PROFILE]
            f += _items(k + '/profile/facts', '', 'Ciekawostka z portretu', (a.get('profile') or {}).get('facts'))
        f += _items(k + '/facts', '', 'Ciekawostka', a.get('facts'))
        f += _items(k + '/achievements', '', 'Osiągnięcie', a['achievements'])
        if a.get('video'):
            f.append(Slot(k + '/video/title', '', 'Tytuł teledysku', a['video'], 'title'))
        for s in a['stints']:
            years = f"{s['from']}–{s['to'] or 'dziś'}"
            sk = f"{k}/stints/{s['from']}-{short(s['a'])}"
            if s['a'] not in agencies:
                f.append(Slot(sk + '/a', '', f'Agencja {years}', s, 'a'))
            f.append(Slot(sk + '/note', '', f'Dopisek o współpracy {years}', s, 'note'))
        for m in a['members']:
            who, mk = m['name'], f"{k}/members/{m['name']}"
            f += [Slot(f'{mk}/{n}', who, l, m, n) for n, l in [
                ('name', 'Pseudonim'), ('hangul', 'Pseudonim po koreańsku'), ('full', 'Imię i nazwisko'),
                ('place', 'Miejsce urodzenia'), ('role', 'Funkcja w zespole'), ('about', 'Opis')]]
            if m.get('roles') and not m.get('role'):
                f.append(Slot(mk + '/roles', who, 'Zajęcia', m, 'roles'))
            f += [Slot(f'{mk}/profile/{n}', who, l, m, n, 'profile') for n, l in PROFILE]
            f += _items(mk + '/profile/facts', who, 'Ciekawostka', (m.get('profile') or {}).get('facts'))
            if m.get('left'):
                f.append(Slot(mk + '/left/text', who, 'Odejście', m['left'], 'text'))
                if m['left'].get('died'):
                    f.append(Slot(mk + '/left/died', who, 'Data śmierci', m['left'], 'died'))
            for part, label in (('music', 'Muzyka solo'), ('screen', 'Film i telewizja')):
                for w in (m.get('solo') or {}).get(part, []):
                    f.append(Slot(f'{mk}/solo/{part}/{w[0]}-{short(w[1])}', who, f'{label} {w[0]}', w, 1))
        out.append((a['id'], 'artysta', a['name'], f))
    return out


def index(data):
    out = {}
    for _, _, _, fields in slots(data):
        for s in fields:
            out.setdefault(s.key, s)
    return out


def variables(text):
    return sorted(re.findall(r'\{\w+\}', text))


def check(key, old, new):
    """Zwraca opis błędu albo None."""
    if not isinstance(new, str) or len(new) > MAX:
        return f'tekst może mieć najwyżej {MAX} znaków'
    item = re.search(r'/(facts|achievements)/\w+$', key)
    if not new.strip() and not item:
        name = 'title' if '/solo/' in key else key.rsplit('/', 1)[1]
        if name in REQUIRED or key.startswith('napisy/'):
            return 'ten tekst nie może być pusty'
    if key.startswith('napisy/') and variables(old) != variables(new):
        return 'napis musi zawierać te same pola w nawiasach: ' + (', '.join(variables(old)) or 'żadnych')
    # Po tym słowie aplikacja poznaje, że ma pokazać telefon zaufania.
    if key.endswith('/left/text') and 'samobójcz' in old and 'samobójcz' not in new:
        return 'musi zostać słowo „samobójcza”, bo po nim aplikacja pokazuje telefon zaufania'


def apply(data, fixes, labels):
    """Nakłada poprawki {klucz: nowy tekst}. Zwraca {klucz: opis błędu}; takie poprawki są pominięte."""
    where, bad, gone = index(data), {}, []
    for key, new in fixes.items():
        if key.startswith('napisy/'):
            old = key[7:]
            missing = old not in labels
        else:
            missing = key not in where
            old = None if missing else where[key].get()
        if missing:
            bad[key] = 'tego tekstu nie ma już w danych aplikacji'
        elif why := check(key, old, new):
            bad[key] = why
        elif key.startswith('napisy/'):
            data.setdefault('napisy', {})[old] = new
        elif isinstance(where[key], Item) and not new.strip():
            gone.append(where[key])
        else:
            where[key].set(new)
    # Od końca, żeby usuwanie nie przesuwało pozostałych pozycji.
    for x in sorted(gone, key=lambda x: -x.index):
        del x.items[x.index]
    return bad


def export(data, fixes, labels):
    """Wiersz to [klucz, osoba, pole, obecny tekst]. data to dane przed nałożeniem poprawek."""
    rows = [dict(id=i, rodzaj=kind, nazwa=name, t=[[s.key, s.who, s.label, fixes.get(s.key, s.get())] for s in fields])
            for i, kind, name, fields in slots(data)]
    if labels:
        rows.append(dict(id='napisy', rodzaj='napisy', nazwa='Napisy aplikacji', t=[
            ['napisy/' + x['k'], x.get('gdzie', ''), 'Napis', fixes.get('napisy/' + x['k'], x['k'])] for x in labels]))
    return rows


def save(rows, path):
    # Jeden wpis w wierszu, zwarty zapis: panel pobiera ten plik w całości.
    path.write_text('[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in rows) + '\n]\n')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    import publikuj
    rows = export(publikuj.approved_data(R), publikuj.load(R / 'poprawki.json', {}), publikuj.load(R / 'napisy.json', []))
    save(rows, pathlib.Path(sys.argv[1]))
    print(len(rows), 'wpisów,', sum(len(r['t']) for r in rows), 'tekstów')
