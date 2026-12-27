# kpop-dane

Dane dla aplikacji informacyjnej o wytwórniach i artystach k-popowych i popowych.
Aplikacja pobiera je po naciśnięciu „Szukaj najnowszych informacji”.

- `v1/wersja.json`: numer danych i suma kontrolna
- `v1/dane.json`: wytwórnie, artyści, członkowie, ciekawostki
- `v1/zapowiedzi.json`: zapowiedzi dodane ręcznie

Informacje pochodzą głównie z Wikipedii (CC BY-SA 4.0), a źródła są podane przy wpisach.
Zdjęcia nie są tu przechowywane. Dane zawierają odnośniki do Wikimedia Commons z autorem i licencją.
To nieoficjalny projekt, niezwiązany z wytwórniami ani artystami.

## Nowości

- `robocze/kandydaci.json`: filmy znalezione codziennie przez `skrypty/zbieraj.py`. Materiał do przeglądu, aplikacja go nie czyta.
- `zatwierdzone.json`: wpisy zatwierdzone ręcznie. `skrypty/publikuj.py` wstawia je do folderu `v1`.
- Po podmianie `v1/dane.json` uruchom `python3 skrypty/publikuj.py`, żeby zatwierdzone wpisy nie zniknęły.
- Testy: `python3 testy/test_skrypty.py`
