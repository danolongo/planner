import httpx
from hypothesis import given, settings
from hypothesis import strategies as st


@settings(max_examples=25, deadline=None)
@given(stock=st.integers(0, 20), quantities=st.lists(st.integers(1, 8), max_size=20))
def test_a_reservation_is_granted_exactly_when_the_stock_covers_it(
        backend, database, stock, quantities):
    item = f"{backend.url}/items/book"
    assert httpx.put(item, json={"stock": stock}).is_success
    for quantity in quantities:
        response = httpx.post(f"{item}/reserve", json={"quantity": quantity})
        if quantity <= stock:
            stock -= quantity
            assert response.status_code == 200
            assert response.json()["remaining"] == stock
        else:
            assert response.status_code == 409
        assert database.execute("SELECT stock FROM items WHERE sku = 'book'").fetchone() == (stock,)
