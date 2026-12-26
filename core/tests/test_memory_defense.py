"""No write reaches a bank before Memory Defense is set on it, whoever does the writing."""

from yeti.memory import DEFENSE, HindsightBackend


class Client:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        async def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return call


async def test_a_retain_sets_the_banks_defense_first():
    backend = HindsightBackend.__new__(HindsightBackend)  # no real client
    client = Client()
    backend._client, backend._ready = client, set()
    await backend.retain("person-x", "doc", "a fact", "private")  # as `memory_sync` calls it
    await backend.retain("person-x", "doc", "a fact", "private")
    names = [c[0] for c in client.calls]
    # set again each time: the database can be recreated under a running core
    assert names == ["acreate_bank", "aupdate_bank_config", "aretain"] * 2
    assert client.calls[1][2] == {"memory_defense": DEFENSE}
    assert DEFENSE["enabled"] and DEFENSE["rules"] == [{"on": "sensitive_data", "action": "block"}]
