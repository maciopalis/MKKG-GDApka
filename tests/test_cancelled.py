"""Odwołane wydarzenia nie trafiają do danych – także ich kopie z innych źródeł."""
from backend.models import Event
from scrapers.run_all import drop_cancelled


def ev(i, title, source="trojmiasto.pl", url=None, day="2026-12-02"):
    return Event(id=f"{source}:{i}", title=title, source=source, date_from=day, date_to=day,
                 source_url=url or f"https://example.org/{i}", fetched_at="2026-12-01T12:00:00+01:00")


def test_cancelled_title_and_copy_from_other_source_are_dropped():
    cancelled = ev(1, "Wykład odwołany", url="https://www.trojmiasto.pl/imprezy/"
                   "Kim-byl-Henryk-Tomaszewski-i-jaki-wplyw-mial-na-tworczosc-Zofii-de-Ines-imp604475.html")
    copy = ev(2, "Kim był Henryk Tomaszewski i jaki wpływ miał na twórczość Zofii de Ines", source="gdansk.pl")
    other_day = ev(3, "Kim był Henryk Tomaszewski i jaki wpływ miał na twórczość Zofii de Ines",
                   source="gdansk.pl", day="2026-12-09")
    normal = ev(4, "Jazz Jam")
    kept, removed = drop_cancelled([cancelled, copy, other_day, normal])
    assert {e.id for e in removed} == {cancelled.id, copy.id}
    assert {e.id for e in kept} == {other_day.id, normal.id}  # inny dzień = inne wydarzenie, zostaje


def test_title_variants():
    titles = ["KONCERT ODWOŁANY", "Spektakl odwołana", "Wystawa – odwołane", "Odwołano: spotkanie", "Cancelled: Jazz night"]
    kept, removed = drop_cancelled([ev(i, t) for i, t in enumerate(titles)])
    assert not kept and len(removed) == len(titles)


def test_similar_words_are_not_cancellations():
    titles = ["Odwołanie do natury – wystawa", "Odwołania i powroty", "Koncert"]
    kept, removed = drop_cancelled([ev(i, t) for i, t in enumerate(titles)])
    assert not removed and len(kept) == len(titles)


def test_description_is_not_checked():
    e = ev(1, "Pikkuli i Świąteczny Renifer")
    e.description = "W zeszłym roku spektakl został odwołany, w tym roku wracamy!"
    kept, removed = drop_cancelled([e])
    assert kept == [e] and not removed
