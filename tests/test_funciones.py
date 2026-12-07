"""Funciones, mapa de asientos y cupos que descuentan las ventas."""
import httpx

from app.core.cache import cache
from tests.conftest import FUTURO, evento, funcion, pelicula, teatro


def preparar():
    teatro()
    pelicula()


def test_funciones_futuras_y_el_historial(client):
    preparar()
    funcion(1)
    funcion(2, show_date="2020-01-01")
    assert [s["id"] for s in client.get("/api/v1/movies/1/showtimes").json()] == [1]
    historial = client.get("/api/v1/movies/1/showtimes?start_date=2019-12-01").json()
    assert sorted(s["id"] for s in historial) == [1, 2]


def test_booking_valida_la_funcion_de_esa_pelicula(client):
    preparar()
    pelicula(2, "Coco")
    funcion(1)
    assert client.get("/api/v1/movies/1/showtimes/1").json()["available_tickets"] == 100
    assert client.get("/api/v1/movies/2/showtimes/1").status_code == 404


def test_funcion_borrada(client):
    preparar()
    funcion(1)
    evento("showtime.deleted", showtime_id=1, movie_id=1)
    assert client.get("/api/v1/movies/1/showtimes/1").status_code == 404


def test_mapa_de_asientos_junta_vendidos_y_retenidos(client, booking):
    preparar()
    funcion(1)
    booking.handler = lambda req: httpx.Response(200, json={"seats": ["A1", "A2"]})
    cache._get_client().set("seat:hold:1:B5", "user-7")
    mapa = client.get("/api/v1/movies/1/showtimes/1/seats").json()
    assert (mapa["total_seats"], mapa["occupied"], mapa["held"], mapa["available"]) == (100, 2, 1, 97)
    fila_b = next(r for r in mapa["rows"] if r["row"] == "B")
    assert next(s for s in fila_b["seats"] if s["code"] == "B5")["status"] == "held"
    assert booking.peticiones[-1].url.path == "/api/v1/purchases/showtimes/1/occupied-seats"


def test_mapa_con_booking_caido_sigue_mostrandose(client, booking):
    preparar()
    funcion(1)

    def caido(req):
        raise httpx.ConnectError("sin red", request=req)
    booking.handler = caido
    assert client.get("/api/v1/movies/1/showtimes/1/seats").json()["available"] == 100


def test_funcion_sin_sala_no_tiene_mapa(client):
    preparar()
    funcion(1, hall_template_id=None)
    r = client.get("/api/v1/movies/1/showtimes/1/seats")
    assert r.status_code == 404 and "sala" in r.json()["detail"]


def test_venta_descuenta_una_vez_y_el_reembolso_devuelve(client):
    preparar()
    funcion(1)
    venta = {"order_id": 9, "movie_id": 1, "quantity": 3, "showtime_id": 1}
    evento("payment.success", **venta)
    evento("payment.success", **venta)  # Kafka entrega al menos una vez
    assert client.get("/api/v1/movies/1/showtimes/1").json()["available_tickets"] == 97
    assert client.get("/api/v1/movies/1/availability").json()["total_available"] == 97
    evento("order.refunded", **venta)
    evento("order.refunded", **venta)
    assert client.get("/api/v1/movies/1/showtimes/1").json()["available_tickets"] == 100


def test_venta_con_datos_incompletos_no_cambia_nada(client):
    preparar()
    evento("payment.success", order_id=9, movie_id=1, quantity=0)
    assert client.get("/api/v1/movies/1/availability").json()["total_available"] == 100


def test_programacion_del_teatro_y_calendario(client):
    preparar()
    funcion(1, show_time="12:30")
    funcion(2, show_time="21:00", format="TWO_D_SUBTITLED")
    dia = client.get(f"/api/v1/theaters/1/schedule?date={FUTURO}").json()
    assert dia["total_showtimes"] == 2
    assert [s["time"] for s in dia["movies"][0]["showtimes"]] == ["12:30", "21:00"]
    assert client.get("/api/v1/theaters/1/schedule?date=mañana").status_code == 400
    semana = client.get(f"/api/v1/calendar/calendar/week?start_date={FUTURO}").json()
    agenda = semana["theaters"][0]["movies"][0]["schedule"][FUTURO]
    assert [s["format"] for s in agenda] == ["2d_dubbed", "2d_subtitled"]


def test_mapa_no_tiene_una_conexion_tomada_mientras_espera_a_booking(client, booking):
    from app.core.database import engine
    preparar()
    funcion(1)
    tomadas = []

    def lento(req):
        tomadas.append(engine.pool.checkedout())
        return httpx.Response(200, json={"seats": ["A1"]})
    booking.handler = lento

    mapa = client.get("/api/v1/movies/1/showtimes/1/seats").json()

    assert tomadas == [0]
    assert (mapa["movie_title"], mapa["theater"], mapa["occupied"]) == ("Dune", "Unicentro", 1)
