import hashlib, json, pathlib, sys, tempfile, unittest
from unittest import mock
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'skrypty'))
import panel, publikuj, teksty, zbieraj

NOW = datetime(2026, 12, 28, 6, tzinfo=timezone.utc)
UC = 'https://www.youtube.com/channel/UC' + 'a' * 22


def data():
    return dict(version=202612272114, agencies=[dict(id='jyp', name='JYP', about='Agencja', links=[dict(t='yt', u=UC[:-1] + 'b')])],
                artists=[dict(id='sk', name='Stray Kids', hangul='스트레이 키즈', links=[dict(t='yt', u=UC)],
                              stints=[{'a': 'jyp', 'from': 2018, 'to': None}], achievements=['Stare'],
                              facts=[dict(text='Znany fakt', source='https://a.pl/x')], kind='zespół',
                              about='Opis', members=[
                                  dict(name='Han', left=dict(year=2020, text='Śmierć samobójcza.', source='https://a.pl/z')),
                                  dict(name='Felix', solo=dict(music=[[2024, 'Utwór', 'singiel']], screen=[]))])])


def feed(*entries):
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">' + ''.join(
        f'<entry><yt:videoId>{i}</yt:videoId><title>{t}</title><published>{d}T09:00:00+00:00</published></entry>'
        for i, t, d in entries) + '</feed>').encode()


class Collect(unittest.TestCase):
    def test_kinds_match_app(self):
        for t, k in [("IU 'Good girl recipe' MV Teaser", 'soon'), ('BTS in São Paulo 예고', 'soon'),
                     ('Stray Kids "Irreplaceable" M/V', 'out'), ('Stray Kids M/V MAKING FILM', None), ('Tour vlog', None)]:
            self.assertEqual(zbieraj.kind_of(t), k, t)

    def test_dedupe_roster_age_and_failures(self):
        artist = feed(('aaaaaaaaaaa', 'Stray Kids "A &amp; B" M/V', '2026-12-27'), ('old00000000', 'Old M/V', '2026-01-01'))
        agency = feed(('bbbbbbbbbbb', 'Stray Kids "A &amp; B" M/V', '2026-12-27'),
                      ('ccccccccccc', '스트레이 키즈 Teaser', '2026-12-26'), ('ddddddddddd', 'Nowy zespół Teaser', '2026-12-26'))
        items, total, failed = zbieraj.collect(data(), [], NOW, lambda u: agency if u.endswith('b') else artist)
        self.assertEqual((total, failed), (2, 0))
        self.assertEqual({x['id']: x['kto'] for x in items}, {'aaaaaaaaaaa': 'sk', 'ccccccccccc': 'sk', 'ddddddddddd': 'jyp'})
        again, _, failed = zbieraj.collect(data(), items, NOW, lambda u: b'<zepsute', ())
        self.assertEqual((again, failed), (items, 2))
        tries = []
        def flaky(u):
            tries.append(u)
            return artist if len(tries) > 2 else b'<zepsute'
        self.assertEqual(zbieraj.collect(data(), [], NOW, flaky, (0,))[2], 0)
        self.assertEqual(len(tries), 4)

    def test_films_for_app(self):
        artist = feed(('aaaaaaaaaaa', 'Stray Kids vlog', '2026-12-27')).replace(
            b'</published>', b'</published><link rel="alternate" href="https://www.youtube.com/shorts/aaaaaaaaaaa"/>')
        agency = feed(('aaaaaaaaaaa', 'Stray Kids vlog', '2026-12-27'), ('ddddddddddd', 'Coś innego', '2026-12-26'))
        films, seen = {'zzzzzzzzzzz': dict(id='zzzzzzzzzzz', d='2026-10-01T00:00:00+00:00', t='Stary')}, {}
        items, _, _ = zbieraj.collect(data(), [], NOW, lambda u: agency if u.endswith('b') else artist, films=films, seen=seen)
        self.assertEqual(items, [])
        self.assertEqual(films, {
            'aaaaaaaaaaa': dict(id='aaaaaaaaaaa', d='2026-12-27T09:00:00+00:00', t='Stray Kids vlog', a='sk', s=1, g='jyp'),
            'ddddddddddd': dict(id='ddddddddddd', d='2026-12-26T09:00:00+00:00', t='Coś innego', g='jyp')})
        self.assertTrue(zbieraj.fresh(data(), seen, NOW))
        # Kanały milczą: filmy zostają, ale po dobie lista nie udaje świeżej.
        later = datetime(2026, 12, 30, tzinfo=timezone.utc)
        zbieraj.collect(data(), [], later, lambda u: b'<zepsute', (), films, seen)
        self.assertEqual(len(films), 2)
        self.assertFalse(zbieraj.fresh(data(), seen, later))


    def test_fixed_channel_wins(self):
        d = zbieraj.with_channels(data(), {'sk': 'UC' + 'z' * 22})
        self.assertEqual(zbieraj.channel(d['artists'][0]['links']), 'UC' + 'z' * 22)

    def test_worlds(self):
        d = dict(agencies=[dict(id='jyp', world='kpop'), dict(id='rca', world='pop')], artists=[
            dict(id='a', stints=[dict(a='rca')]), dict(id='b', stints=[dict(a='rca'), dict(a='jyp')]), dict(id='c', stints=[dict(a='Inna')])])
        self.assertEqual(zbieraj.worlds(d), dict(jyp='kpop', rca='pop', a='pop', b='kpop', c='kpop'))


class Publish(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.r = pathlib.Path(self.t.name)
        (self.r / 'v1').mkdir()
        self.reset()
        (self.r / 'v1/zapowiedzi.json').write_text('[]')

    def tearDown(self):
        self.t.cleanup()

    def reset(self):
        raw = json.dumps(data(), ensure_ascii=False, indent=1)
        (self.r / 'v1/dane.json').write_text(raw)
        (self.r / 'v1/wersja.json').write_text(json.dumps(dict(format=1, version=202612272114, sha256='x', changes=['a'])))

    def load(self, n):
        return json.loads((self.r / 'v1' / n).read_text())

    def go(self, **docs):
        return publikuj.publish(self.r, docs, NOW)

    fact = dict(typ='ciekawostka', kto='sk', tytul='Nowy fakt', url='https://b.pl/y', status='tak')
    news = dict(typ='wiadomosc', kto='sk', tytul='Nowa płyta w styczniu', url='https://www.youtube.com/watch?v=1',
                zrodlo='YouTube', data='2026-12-27', rodzaj='soon', status='tak')

    def test_only_approved_goes_out(self):
        out = self.go(a=self.fact, b=self.news, c={**self.fact, 'tytul': 'Czeka', 'status': 'czeka'},
                      d={**self.fact, 'tytul': 'Odrzucone', 'status': 'nie'})
        self.assertEqual(out['ids'], ['a', 'b'])
        self.assertEqual([f['text'] for f in self.load('dane.json')['artists'][0]['facts']], ['Znany fakt', 'Nowy fakt'])
        self.assertEqual([n['title'] for n in self.load('zapowiedzi.json')], ['Nowa płyta w styczniu'])
        w = self.load('wersja.json')
        self.assertEqual(w['version'], self.load('dane.json')['version'])
        self.assertEqual(w['sha256'], hashlib.sha256((self.r / 'v1/dane.json').read_bytes()).hexdigest())

    def test_news_alone_keeps_data_version(self):
        self.go(b=self.news)
        self.assertEqual(self.load('wersja.json')['version'], 202612272114)

    def test_repeat_edit_withdraw(self):
        self.go(a=self.fact, b=self.news)
        before = (self.r / 'v1/dane.json').read_text()
        self.go(a=self.fact, b=self.news)
        self.assertEqual((self.r / 'v1/dane.json').read_text(), before)
        self.go(a={**self.fact, 'tytul': 'Poprawiony'})
        self.assertEqual([f['text'] for f in self.load('dane.json')['artists'][0]['facts']], ['Znany fakt', 'Poprawiony'])
        self.go(a={**self.fact, 'status': 'cofnij'}, b={**self.news, 'status': 'cofnij'})
        self.assertEqual(len(self.load('dane.json')['artists'][0]['facts']), 1)
        self.assertEqual(self.load('zapowiedzi.json'), [])

    def test_survives_new_pack(self):
        self.go(a=self.fact)
        self.reset()
        self.go()
        self.assertEqual(len(self.load('dane.json')['artists'][0]['facts']), 2)

    def fix(self, key, new, status='tak'):
        return dict(klucz=key, nowe=new, status=status)

    def key(self, label, who=''):
        return next(s.key for s in teksty.slots(data())[1][3] if (s.label, s.who) == (label, who))

    def test_text_fixes(self):
        old = self.load('dane.json')
        fact = self.key('Ciekawostka')
        docs = dict(a=self.fix('artists/sk/about', 'Lepszy opis'), b=self.fix('artists/sk/members/Felix/name', 'Lee Felix'),
                    c=self.fix('artists/sk/members/Felix/profile/path', 'Droga'), d=self.fix(fact, ''),
                    e=self.fix(self.key('Muzyka solo 2024', 'Felix'), 'Nowy tytuł'), f=self.fix(self.key('Osiągnięcie'), 'Lepsze'))
        self.assertEqual(self.go(**docs)['bledy'], {})
        a = self.load('dane.json')['artists'][0]
        self.assertEqual((a['about'], a['facts'], a['achievements']), ('Lepszy opis', [], ['Lepsze']))
        self.assertEqual(a['members'][1], dict(name='Lee Felix', profile=dict(path='Droga'),
                                               solo=dict(music=[[2024, 'Nowy tytuł', 'singiel']], screen=[])))
        self.assertIn('Stray Kids', self.load('wersja.json')['changes'][0])
        # Powtórka niczego nie zmienia, nowa paczka zachowuje poprawki, cofnięcie wraca do oryginału.
        raw = (self.r / 'v1/dane.json').read_text()
        self.go(**docs)
        self.assertEqual((self.r / 'v1/dane.json').read_text(), raw)
        self.reset()
        self.go()
        self.assertEqual(self.load('dane.json')['artists'][0], a)
        self.go(**{i: {**d, 'status': 'cofnij'} for i, d in docs.items()})
        self.assertEqual(self.load('dane.json')['artists'], old['artists'])

    def test_text_fix_errors(self):
        (self.r / 'napisy.json').write_text(json.dumps([dict(k='{n} dni temu', gdzie='x'), dict(k='Wróć', gdzie='x')]))
        out = self.go(a=self.fix('artists/sk/name', ' '), b=self.fix('artists/sk/members/Han/left/text', 'Odszedł.'),
                      c=self.fix('artists/brak/about', 'X'), d=self.fix('napisy/{n} dni temu', 'dawno'),
                      e=self.fix('napisy/Wróć', 'Cofnij'))
        self.assertEqual((out['ids'], set(out['bledy'])), (['e'], set('abcd')))
        self.assertEqual(self.load('dane.json')['napisy'], {'Wróć': 'Cofnij'})
        self.assertEqual(json.loads((self.r / 'poprawki.json').read_text()), {'napisy/Wróć': 'Cofnij'})

    def test_export_shows_current_text_under_stable_key(self):
        self.go(a=self.fact, b=self.fix(self.key('Ciekawostka'), 'Po zmianie'))
        rows = teksty.export(publikuj.approved_data(self.r), publikuj.load(self.r / 'poprawki.json', {}), [])
        facts = [(t[0] == self.key('Ciekawostka'), t[3]) for t in rows[1]['t'] if t[2] == 'Ciekawostka']
        self.assertEqual(facts, [(True, 'Po zmianie'), (False, 'Nowy fakt')])

    def test_panel_sends_each_order_once(self):
        box = self.r / 'panel'
        box.mkdir()
        order = dict(at='2026-12-28T06:00:00.000Z', zmiany=[dict(id='a', data=self.fact), dict(id='zly', data={**self.fact, 'kto': 'nikt'})])
        (box / 'wyslij.json').write_text(json.dumps(order))
        self.assertEqual(panel.send(self.r, NOW)['ids'], ['a'])
        done = json.loads((box / 'wynik.json').read_text())
        self.assertEqual((done['at'], list(done['bledy'])), (order['at'], ['zly']))
        self.assertIn('Nowy fakt', (box / 'teksty.json').read_text())
        with mock.patch.object(publikuj, 'publish', wraps=publikuj.publish) as again:
            panel.send(self.r, NOW)
        self.assertEqual(again.call_args[0][1], {})
        self.assertIn('Nowy fakt', [f['text'] for f in self.load('dane.json')['artists'][0]['facts']])

    def test_panel_proposals(self):
        new = dict(at='2026-12-28T06:00:00Z', propozycje=[dict(id='film1', data=self.news), dict(id='zly id', data=self.news),
                                                          dict(id='film2', data={**self.news, 'kto': 'sk', 'rodzaj': 'x'})])
        self.assertEqual(set(panel.propose(self.r, new, NOW)), {'zly id', 'film2'})
        self.assertEqual(panel.propose(self.r, dict(at='2026-12-29T06:00:00Z', propozycje=[dict(id='film1', data=self.fact)]), NOW),
                         {'film1': 'jest już w panelu'})
        saved = json.loads((self.r / 'panel/propozycje.json').read_text())
        self.assertEqual((saved['at'], len(saved['propozycje']), saved['propozycje'][0]['data']['status']), ('2026-12-29T06:00:00Z', 1, 'czeka'))

    def test_bad_items_are_reported(self):
        out = self.go(a={**self.fact, 'url': 'javascript:alert(1)'}, b={**self.fact, 'kto': 'nikt'}, c={**self.news, 'data': 'jutro'})
        self.assertEqual((out['ids'], set(out['bledy'])), ([], {'a', 'b', 'c'}))

    def test_export_lines(self):
        t = '<untrusted-1>\n{"id":"a","data":{"typ":"x"},"version":1}\n</untrusted-1>'
        self.assertEqual(publikuj.read_export(t), {'a': {'typ': 'x'}})


if __name__ == '__main__':
    unittest.main()
