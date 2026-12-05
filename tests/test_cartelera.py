"""La cartelera es la copia de lectura de lo que publica admin-service."""
from tests.conftest import evento, funcion, pelicula, teatro


def test_pelicula_con_teatro_y_funcion_llega_completa(client):
    teatro()
    pelicula()
    funcion()
    [m] = client.get("/api/v1/movies").json()
    assert m["title"] == "Dune" and m["theaters"] == ["Unicentro"]
    detalle = client.get("/api/v1/movies/1").json()
    assert [(s["show_time"], s["theater_name"]) for s in detalle["showtimes"]] == [("18:10", "Unicentro")]
    assert client.get("/api/v1/movies/1/theaters").json()[0]["name"] == "Unicentro"


def test_eventos_repetidos_no_fallan_ni_duplican(client):
    for _ in range(2):
        teatro()
        pelicula()
        funcion()
    assert len(client.get("/api/v1/movies").json()) == 1
    assert len(client.get("/api/v1/movies/1/showtimes").json()) == 1


def test_pelicula_que_llega_antes_que_su_teatro_igual_se_guarda(client):
    # Los eventos de teatro y película van por particiones distintas: el orden no está garantizado.
    pelicula()
    assert client.get("/api/v1/movies/1").status_code == 200
    assert client.get("/api/v1/movies/1/theaters").json() == []


def test_movie_updated_cambia_solo_columnas_conocidas(client):
    pelicula(theater_ids=())
    evento("movie.updated", movie_id=1, price=25000, status="COMING_SOON", is_presale=True, campo_raro="x")
    m = client.get("/api/v1/movies/1").json()
    assert m["price"] == 25000 and m["status"] == "coming_soon" and m["is_presale"] is True


def test_desactivar_y_reactivar(client):
    pelicula(theater_ids=())
    evento("movie.deactivated", movie_id=1)
    assert client.get("/api/v1/movies/1").status_code == 404
    assert client.get("/api/v1/movies").json() == []
    evento("movie.updated", movie_id=1, is_active=True)
    assert client.get("/api/v1/movies/1").status_code == 200


def test_la_portada_se_guarda_en_cache_y_se_invalida_con_cada_cambio(client):
    pelicula(theater_ids=())
    assert [m["price"] for m in client.get("/api/v1/movies/home").json()["cartelera"]] == [20000]
    evento("movie.updated", movie_id=1, price=30000)
    assert [m["price"] for m in client.get("/api/v1/movies/home").json()["cartelera"]] == [30000]


def test_cartelera_preventa_y_proximamente(client):
    pelicula(1, "Dune")
    pelicula(2, "Avatar 4", status="COMING_SOON", is_presale=True, release_date="2027-01-10")
    pelicula(3, "Shrek 5", status="COMING_SOON", release_date="2027-03-01")
    pelicula(4, "Agotada", available_tickets=0)
    # Se puede comprar: en cartelera con cupo, o próximamente en preventa.
    assert sorted(m["title"] for m in client.get("/api/v1/movies").json()) == ["Avatar 4", "Dune"]
    assert [m["title"] for m in client.get("/api/v1/movies/coming-soon").json()] == ["Avatar 4", "Shrek 5"]
    assert [m["title"] for m in client.get("/api/v1/movies/presales").json()] == ["Avatar 4"]
    assert client.get("/api/v1/movies?status=otro").status_code == 400


def test_buscar(client):
    teatro()
    pelicula(1, "Dune")
    pelicula(2, "Coco", genre="Animación", director="Lee Unkrich", price=15000, rating="PG", theater_ids=())
    buscar = lambda q: sorted(m["title"] for m in client.get(f"/api/v1/movies/search?{q}").json())  # noqa: E731
    assert buscar("q=villeneuve") == ["Dune"]
    assert buscar("genre=anima") == ["Coco"]
    assert buscar("max_price=16000") == ["Coco"]
    assert buscar("rating=PG") == ["Coco"]
    assert buscar("theater=unicen") == ["Dune"]


def test_teatros_inactivos_no_se_muestran(client):
    teatro()
    teatro(2, "Chipichape")
    evento("theater.toggled", theater_id=2, is_active=False)
    assert [t["name"] for t in client.get("/api/v1/theaters").json()] == ["Unicentro"]
    assert client.get("/api/v1/theaters/2").status_code == 404


def test_cors_no_entrega_credenciales_a_cualquier_sitio(client):
    r = client.get("/health", headers={"Origin": "https://sitio-ajeno.example"})
    assert r.headers.get("access-control-allow-origin") == "*"
    assert "access-control-allow-credentials" not in r.headers
