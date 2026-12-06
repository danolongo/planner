import httpx
from hypothesis import given, settings
from hypothesis import strategies as st


@settings(max_examples=25, deadline=None)
@given(keys=st.lists(st.sampled_from("abcdef"), min_size=1, max_size=20))
def test_a_key_always_maps_to_its_own_order(backend, keys):
    ids = {}
    for key in keys:
        response = httpx.put(f"{backend.url}/orders/{key}", json={"item": "book"})
        assert response.is_success
        assert ids.setdefault(key, response.json()["id"]) == response.json()["id"]
    assert len(set(ids.values())) == len(ids)
