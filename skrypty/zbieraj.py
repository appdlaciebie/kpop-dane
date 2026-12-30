"""Zbiera nowe filmy z oficjalnych kanałów YouTube. Bez Claude i bez tokenów.

python3 skrypty/zbieraj.py            dopisuje nowości do robocze/kandydaci.json
python3 skrypty/zbieraj.py --lista 2026-12-20T00:00:00Z
                                      wypisuje w skrócie to, co doszło od tej chwili

Lista kandydatów jest tylko materiałem do przeglądu. Aplikacja jej nie czyta.
Grupowanie tytułów jest takie samo jak w aplikacji (lib/news.dart).
"""
import collections, concurrent.futures, html, json, pathlib, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

R = pathlib.Path(__file__).resolve().parent.parent
OUT = R / 'robocze/kandydaci.json'
DAYS = 45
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


def named(title, roster):
    best = None
    for a in roster:
        hit = re.search(r'(^|\W)' + re.escape(a['name']) + r'($|\W)', title, re.I) \
            or len(a.get('hangul') or '') > 1 and a['hangul'] in title
        if hit and (best is None or len(a['name']) > len(best['name'])):
            best = a
    return best


def parse(xml, who, roster, now):
    ns = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015'}
    for e in ET.fromstring(xml).findall('a:entry', ns):
        vid = e.findtext('yt:videoId', '', ns)
        title = ' '.join(html.unescape(e.findtext('a:title', '', ns)).split())
        date = e.findtext('a:published', '', ns)
        kind = kind_of(title)
        if not (kind and re.fullmatch(r'[\w-]{11}', vid) and date):
            continue
        if now - datetime.fromisoformat(date) > timedelta(days=DAYS):
            continue
        a = who if roster is None else named(title, roster) or who
        yield dict(id=vid, data=date[:10], kto=a['id'], nazwa=a['name'], tytul=title[:200], rodzaj=kind)


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; rss-reader)'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def collect(data, old, now, get=fetch, pauses=PAUSES):
    """Zwraca (kandydaci, liczba kanałów, liczba błędów). Stare wpisy zostają."""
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
            return list(parse(xml, who, roster, now))
        except Exception as e:
            return str(getattr(e, 'code', type(e).__name__))

    # YouTube bywa, że odmawia serwerom GitHuba. Kanały bez odpowiedzi są pytane ponownie, coraz spokojniej.
    results = [''] * len(jobs)
    for n, pause in enumerate((0, *pauses)):
        left = [i for i, r in enumerate(results) if isinstance(r, str)]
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
    for found in results:
        for x in found if isinstance(found, list) else []:
            k = key(x['tytul']) or x['id']
            if x['id'] not in ids and k not in keys:
                ids.add(x['id'])
                keys.add(k)
                items.append({**x, 'znaleziono': stamp})
    items.sort(key=lambda x: (x['data'], x['id']), reverse=True)
    return items, len(jobs), sum(isinstance(r, str) for r in results)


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
    items, total, failed = collect(data, old, datetime.now(timezone.utc))
    print(f'{total} kanałów, {failed} nie odpowiedziało, {len(items)} filmów na liście')
    if failed == total:
        sys.exit('Żaden kanał nie odpowiedział, lista zostaje bez zmian.')
    OUT.parent.mkdir(exist_ok=True)
    # Jeden wpis w wierszu, żeby zmiany w historii były czytelne.
    OUT.write_text('[\n' + ',\n'.join(json.dumps(x, ensure_ascii=False) for x in items) + '\n]\n')


if __name__ == '__main__':
    main()
