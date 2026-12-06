import httpx
from hypothesis import given, settings
from hypothesis import strategies as st


@settings(max_examples=25, deadline=None)
@given(updates=st.lists(st.tuples(st.sampled_from("abcdef"), st.integers(0, 10**9)),
                        min_size=1, max_size=20))
def test_a_read_returns_the_last_price_set(backend, database, updates):
    for key, price in updates:
        url = f"{backend.url}/products/{key}"
        assert httpx.put(url, json={"price": price}).is_success
        for _ in range(2):  # once after the update, once more for a cached answer
            assert httpx.get(url).json() == {"price": price}
    stored = dict(database.execute(
        "SELECT id, price FROM products WHERE id = ANY(%s)", [[key for key, _ in updates]]))
    assert stored == dict(updates)
