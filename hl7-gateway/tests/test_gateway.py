from hl7gw.app import Gateway, Listener
from hl7gw.hl7 import Hl7, mllp_send
from hl7gw.store import Store

ADT = (
    "MSH|^~\\&|HCIS_EMR|CU|HCIS_RIS_LIS|CU|20261215100000||ADT^A04^ADT_A01|C1|P|2.5\r"
    "EVN|A04|20261215100000\r"
    "PID|1||P000001^^^HCIS^MR||Example^Nour||19930312|F\r"
    "PV1|1|O\r"
)
ORM = (
    "MSH|^~\\&|HCIS_EMR|CU|HCIS_RIS_LIS|CU|20261215100000||ORM^O01^ORM_O01|C2|P|2.5\r"
    "PID|1||P000001^^^HCIS^MR||Example^Nour\r"
    "ORC|NW|ORD-1^HCIS_EMR\r"
    "OBR|1|ORD-1^HCIS_EMR||36554-4^XR Knee^LN||||||||||||||ACC-1||||||RAD|||^^^^^S\r"
)


def gateway(tmp_path):
    return Gateway(Store(tmp_path / "gw.sqlite3"))


def test_adt_and_orm_are_accepted_and_stored(tmp_path):
    gw = gateway(tmp_path)
    assert Hl7(gw.handle(ADT)).get("MSA", 1) == "AA"
    assert Hl7(gw.handle(ORM)).get("MSA", 1) == "AA"
    assert gw.store.rows("patient")[0]["name"] == "Nour Example"
    order = gw.store.rows("worklist")[0]
    assert (order["placer_order"], order["accession"], order["priority"], order["status"]) == ("ORD-1", "ACC-1", "S", "Scheduled")


def test_duplicates_get_the_same_ack_and_bad_messages_are_rejected(tmp_path):
    gw = gateway(tmp_path)
    first = gw.handle(ADT)
    assert gw.handle(ADT) == first
    assert len(gw.store.rows("message")) == 1
    assert Hl7(gw.handle(ADT.replace("|2.5\r", "|2.3\r", 1).replace("|C1|", "|C9|"))).get("MSA", 1) == "AR"
    assert Hl7(gw.handle(ORM.replace("ORC|NW|ORD-1^HCIS_EMR", "ORC|NW|").replace("|C2|", "|C3|"))).get("MSA", 1) == "AE"
    assert Hl7(gw.handle("garbage")).get("MSA", 1) == "AR"


def test_mllp_round_trip(tmp_path):
    listener = Listener(gateway(tmp_path), port=0).start()
    try:
        reply = Hl7(mllp_send("127.0.0.1", listener.port, ADT))
        assert reply.type == "ACK^A04"
        assert reply.get("MSA", 2) == "C1"
    finally:
        listener.stop()
