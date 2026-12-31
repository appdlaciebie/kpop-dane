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

- `v1/nowosci.json`: wszystkie filmy z oficjalnych kanałów z 31 dni, zbierane kilka razy dziennie przez `skrypty/zbieraj.py`. Aplikacja od 0.7.2 czyta je w „Co nowego”.
- `robocze/kandydaci.json`: filmy znalezione codziennie przez `skrypty/zbieraj.py`. Materiał do przeglądu, aplikacja go nie czyta.
- `skrypty/kanaly.json`: właściwe kanały artystów, u których w danych aplikacji kanału brakuje albo jest pomylony.
- `zatwierdzone.json`: wpisy zatwierdzone ręcznie.
- `poprawki.json`: teksty poprawione ręcznie, klucz i nowa treść. Listę kluczy daje `skrypty/teksty.py`.
- `napisy.json`: napisy z kodu aplikacji, które można podmienić (pole `napisy` w `v1/dane.json`).
- `baza/`: ostatnia paczka danych bez zatwierdzonych wpisów i poprawek. Nie zmieniaj ręcznie.
- `skrypty/publikuj.py` składa `v1` z bazy, zatwierdzonych wpisów i poprawek.
- Po podmianie `v1/dane.json` uruchom `python3 skrypty/publikuj.py`, żeby zatwierdzone wpisy i poprawki nie zniknęły.
- Testy: `python3 testy/test_skrypty.py`

## Panel online

Panel na hostingu wymienia się danymi przez folder `panel/`:

- `wyslij.json`: zmiany zatwierdzone w panelu. Zapisuje go panel, a `skrypty/panel.py` wstawia je do `v1` w GitHub Actions.
- `wynik.json`: potwierdzenie dla panelu, razem z wpisami, które nie weszły.
- `propozycje.json`: propozycje nowości do przejrzenia. Aplikacja ich nie czyta.
- `teksty.json`: lista wszystkich tekstów do edycji w panelu.
