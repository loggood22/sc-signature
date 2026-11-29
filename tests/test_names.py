from sc_signature.names import ship


def test_ship_name_comes_from_telemetry_identifier_and_short_maker_table():
    got = ship("DRAK_Cutlass_Black_947999705296")
    assert got["manufacturer"] == "Drake"
    assert got["display"] == "Cutlass Black"
    assert got["theme"] == "drake"


def test_unknown_maker_keeps_readable_identifier_words():
    got = ship("ZZZZ_TestCourier_MkII")
    assert got["manufacturer"] is None
    assert got["display"] == "Test Courier Mk II"
