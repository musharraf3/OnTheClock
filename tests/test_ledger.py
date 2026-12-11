from ontheclock.ledger import Ledger


def test_send_once_deduplicates(tmp_path):
    led = Ledger(tmp_path / "l.db")
    assert led.send_once("r1:assigned", "r1", "assigned", {}) is True
    assert led.send_once("r1:assigned", "r1", "assigned", {}) is False
    t = led.totals()
    assert t["notifications"] == 1 and t["duplicate_notifications"] == 1


def test_send_always_counts_every_attempt(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.send_always("r1:assigned", "r1", "assigned", {})
    led.send_always("r1:assigned", "r1", "assigned", {})
    assert led.totals()["duplicate_notifications"] == 1


def test_calls_cache_and_lost_calls(tmp_path):
    led = Ledger(tmp_path / "l.db")
    a = led.start_call("r1:draft", "r1", 0.01)
    led.start_call("r1:draft", "r1", 0.01)  # never finished: lost mid-flight
    led.finish_call(a)
    led.store("r1:draft", {"x": 1})
    led.store("r1:draft", {"x": 2})  # first answer wins
    assert led.cached("r1:draft") == {"x": 1}
    t = led.totals()
    assert t["drafting_calls"] == 2
    assert t["extra_calls"] == 1
    assert t["calls_lost_mid_flight"] == 1
    assert t["spend_usd"] == 0.02


def test_ledger_survives_reopen(tmp_path):
    Ledger(tmp_path / "l.db").store("k", {"v": 1})
    assert Ledger(tmp_path / "l.db").cached("k") == {"v": 1}
