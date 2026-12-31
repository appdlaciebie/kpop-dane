"""Zbiera nowe filmy z oficjalnych kanałów YouTube. Bez Claude i bez tokenów.

python3 skrypty/zbieraj.py            dopisuje nowości do robocze/kandydaci.json
python3 skrypty/zbieraj.py --lista 2026-12-20T00:00:00Z
                                      wypisuje w skrócie to, co doszło od tej chwili

Lista kandydatów jest tylko materiałem do przeglądu. Aplikacja jej nie czyta.
Do aplikacji trafia v1/nowosci.json: wszystkie filmy z kanałów z ostatnich 31 dni,
żeby telefon nie musiał sam pytać każdego kanału. Pola "filmy":
id, d (data), t (tytuł), a (id artysty), g (id wytwórni, gdy to jej kanał), s (krótki film).
"czas" to chwila, w której co najmniej 80% kanałów było sprawdzone w ciągu doby.
Grupowanie tytułów jest takie samo jak w aplikacji (lib/news.dart).
"""
import collections, concurrent.futures, html, json, pathlib, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

R = pathlib.Path(__file__).resolve().parent.parent
OUT = R / 'robocze/kandydaci.json'
APP = R / 'v1/nowosci.json'
FIXED = R / 'skrypty/kanaly.json'  # kanały, których w danych aplikacji brakuje albo są pomylone
SEEN = R / 'robocze/kanaly.json'  # kiedy który kanał ostatnio odpowiedział
DAYS = 45
APP_DAYS = 31
PAUSES = (30, 60, 120)

BEHIND = re.compile(
    r'behind|making|vlog|diar(y|ies)|practice|challenge|\bcover\b|reaction|'
    r'stage cam|self cam|live (from|clip|at|on)|recap|메이킹|비하인드', re.I)
SOON = re.compile(
    r'teaser|trailer|coming soon|highlight medley|album sampler|track ?list|'
    r'concept (film|photo|video|clip)|comeback|\bspot\b|schedul|logo motion|'
    r'pre-?save|\bD-\d+|preview|announcement|예고|티저|컴백|스포일러|予告', re.I)
RELEASE = re.compile(
    r'\bM/?V\b|music video|official (video|audio|visuali[sz]er)|lyric video|'
    r'performance video|special (film|video|clip)|뮤직비디오', re.I)


def kind_of(title):
    if BEHIND.search(title):
        return None
    return 'soon' if SOON.search(title) else 'out' if RELEASE.search(title) else None


def key(title):
    """Ten sam film bywa u zespołu i u wytwórni."""
    return re.sub(r'#\S+|[\W_]', '', title.lower())


def channel(links):
    for l in links:
        m = re.search(r'youtube\.com/channel/(UC[\w-]{22})', l['u'])
        if m:
            return m[1]


def with_channels(data, fixed):
    """Wstawia poprawione kanały na początek linków, tylko na potrzeby zbierania."""
    for a in data['artists']:
        if c := fixed.get(a['id']):
            a['links'] = [dict(t='yt', u='https://www.youtube.com/channel/' + c), *a['links']]
    return data


def named(title, roster):
    best = None
    for a in roster:
        hit = re.search(r'(^|\W)' + re.escape(a['name']) + r'($|\W)', title, re.I) \
            or len(a.get('hangul') or '') > 1 and a['hangul'] in title
        if hit and (best is None or len(a['name']) > len(best['name'])):
            best = a
    return best


def parse(xml, who, roster, now):
    """Wszystkie filmy z kanału; rodzaj None to film spoza zapowiedzi i premier."""
    ns = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015'}
    for e in ET.fromstring(xml).findall('a:entry', ns):
        vid = e.findtext('yt:videoId', '', ns)
        title = ' '.join(html.unescape(e.findtext('a:title', '', ns)).split())
        date = e.findtext('a:published', '', ns)
        if not (title and re.fullmatch(r'[\w-]{11}', vid) and date):
            continue
        if now - datetime.fromisoformat(date) > timedelta(days=DAYS):
            continue
        artist = who if roster is None else named(title, roster)
        a = artist or who
        link = e.find('a:link', ns)
        app = dict(id=vid, d=date, t=title[:200])
        if artist:
            app['a'] = artist['id']
        if roster is not None:
            app['g'] = who['id']
        if link is not None and '/shorts/' in link.get('href', ''):
            app['s'] = 1
        yield dict(id=vid, data=date[:10], kto=a['id'], nazwa=a['name'], tytul=title[:200], rodzaj=kind_of(title)), app


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; rss-reader)'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def collect(data, old, now, get=fetch, pauses=PAUSES, films=None, seen=None):
    """Zwraca (kandydaci, liczba kanałów, liczba błędów). Stare wpisy zostają.

    films (id: film) i seen (kanał: czas odpowiedzi) są uzupełniane na miejscu.
    """
    films, seen = {} if films is None else films, {} if seen is None else seen
    jobs = []
    for a in data['artists']:
        if c := channel(a['links']):
            jobs.append((c, a, None))
    for g in data['agencies']:
        if c := channel(g['links']):
            roster = [a for a in data['artists'] if any(s['a'] == g['id'] for s in a['stints'])]
            jobs.append((c, g, roster))

    def one(job):
        c, who, roster = job
        try:
            xml = get('https://www.youtube.com/feeds/videos.xml?channel_id=' + c)
            if b'<entry' not in xml:
                print('Pusty kanał, sprawdź adres:', who['name'], c)
            return list(parse(xml, who, roster, now))
        except Exception as e:
            return str(getattr(e, 'code', type(e).__name__))

    # YouTube bywa, że odmawia serwerom GitHuba. Kanały bez odpowiedzi są pytane ponownie, coraz spokojniej.
    # Najdawniej sprawdzone idą pierwsze, więc kolejne przebiegi uzupełniają braki.
    results = [''] * len(jobs)
    for n, pause in enumerate((0, *pauses)):
        left = sorted((i for i, r in enumerate(results) if isinstance(r, str)), key=lambda i: seen.get(jobs[i][0], ''))
        if not left:
            break
        time.sleep(pause)
        with concurrent.futures.ThreadPoolExecutor(max(2, 8 >> n)) as pool:
            for i, r in zip(left, pool.map(one, [jobs[i] for i in left])):
                results[i] = r
        errors = collections.Counter(r for r in results if isinstance(r, str))
        print(f'Próba {n + 1}: bez odpowiedzi {sum(errors.values())} z {len(jobs)}', dict(errors) or '')
    limit = (now - timedelta(days=DAYS)).strftime('%Y-%m-%d')
    items = [x for x in old if x['data'] >= limit]
    ids, keys = {x['id'] for x in items}, {key(x['tytul']) or x['id'] for x in items}
    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    app_limit = (now - timedelta(days=APP_DAYS)).strftime('%Y-%m-%d')
    for id in [id for id, f in films.items() if f['d'][:10] < app_limit]:
        del films[id]
    for (c, _, _), found in zip(jobs, results):
        if isinstance(found, str):
            continue
        seen[c] = stamp
        for x, film in found:
            if x['data'] >= app_limit:
                films[x['id']] = {**films.get(x['id'], {}), **film}
            if not x['rodzaj']:
                continue
            k = key(x['tytul']) or x['id']
            if x['id'] not in ids and k not in keys:
                ids.add(x['id'])
                keys.add(k)
                items.append({**x, 'znaleziono': stamp})
    items.sort(key=lambda x: (x['data'], x['id']), reverse=True)
    return items, len(jobs), sum(isinstance(r, str) for r in results)


def fresh(data, seen, now):
    """Czy ostatniej doby odpowiedziało dość kanałów, żeby telefon nie pytał sam."""
    mine = [c for a in data['artists'] + data['agencies'] if (c := channel(a['links']))]
    limit = (now - timedelta(hours=24)).strftime('%Y-%m-%dT%H:%M:%SZ')
    return sum(seen.get(c, '') >= limit for c in mine) >= .8 * len(mine)


def worlds(data):
    """Świat każdego wpisu. Artysta z choć jedną wytwórnią k-popową liczy się jako k-pop."""
    out = {g['id']: g['world'] for g in data['agencies']}
    for a in data['artists']:
        mine = {out.get(s['a']) for s in a['stints']}
        out[a['id']] = 'pop' if 'pop' in mine and 'kpop' not in mine else 'kpop'
    return out


def show(items, since, world):
    new = [x for x in items if x['znaleziono'] > since]
    print(len(new), 'nowych (id|data|artysta lub wytwórnia|rodzaj|tytuł)')
    for name in ('kpop', 'pop'):
        part = [x for x in new if world.get(x['kto'], 'kpop') == name]
        print(f'== {name}: {len(part)}')
        for x in part:
            print('|'.join((x['id'], x['data'], x['kto'], x['rodzaj'], x['tytul'][:110])))


def main():
    old = json.loads(OUT.read_text()) if OUT.exists() else []
    data = json.loads((R / 'v1/dane.json').read_text())
    if sys.argv[1:2] == ['--lista']:
        return show(old, sys.argv[2] if len(sys.argv) > 2 else '', worlds(data))
    with_channels(data, json.loads(FIXED.read_text()))
    now = datetime.now(timezone.utc)
    app = json.loads(APP.read_text()) if APP.exists() else dict(czas='', filmy=[])
    films = {f['id']: f for f in app['filmy']}
    seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
    items, total, failed = collect(data, old, now, films=films, seen=seen)
    print(f'{total} kanałów, {failed} nie odpowiedziało, {len(items)} filmów na liście')
    if failed == total:
        sys.exit('Żaden kanał nie odpowiedział, lista zostaje bez zmian.')
    OUT.parent.mkdir(exist_ok=True)
    # Jeden wpis w wierszu, żeby zmiany w historii były czytelne.
    if fresh(data, seen, now):
        app['czas'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = sorted(films.values(), key=lambda f: (f['d'], f['id']), reverse=True)
    APP.write_text(json.dumps(dict(czas=app['czas']))[:-1] + ', "filmy": [\n'
                   + ',\n'.join(json.dumps(f, ensure_ascii=False) for f in rows) + '\n]}\n')
    SEEN.write_text(json.dumps(seen, indent=0, sort_keys=True) + '\n')
    OUT.write_text('[\n' + ',\n'.join(json.dumps(x, ensure_ascii=False) for x in items) + '\n]\n')


if __name__ == '__main__':
    main()
