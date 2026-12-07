# app/api/movies.py
from typing import List, Optional
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db, release_connection
from app.core import http
from app.core.cache import cache
from app.core.clock import cinema_today
from app.core.config import settings
from app.core.auth import get_current_user_email
from app.services.movie_service import MovieService
from app.models.movie import MovieStatus
from app.schemas.catalog import (
    MovieListResponse, MovieDetailResponse, ShowtimeResponse, TheaterResponse,
    HomeResponse, RatingResponse, SeatMapResponse,
)

router = APIRouter(prefix="/api/v1/movies", tags=["Movies"])


@router.get("", response_model=List[MovieListResponse])
def get_movies(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=50),
    status: Optional[str] = Query(default=None),
    is_presale: Optional[bool] = Query(default=None),
    theater: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    if status is None:
        movies = MovieService.get_movies(
            db, skip=skip, limit=limit, theater_name=theater,
            is_presale=is_presale, available_only=True,
        )
    else:
        try:
            movie_status = MovieStatus(status)
        except ValueError:
            raise HTTPException(400, "Estado inválido")
        movies = MovieService.get_movies(
            db, skip=skip, limit=limit, status=movie_status,
            is_presale=is_presale, theater_name=theater, available_only=True,
        )
    return [MovieListResponse.from_orm(m) for m in movies]


@router.get("/search", response_model=List[MovieListResponse])
def search_movies(
    q: Optional[str] = Query(None),
    genre: Optional[str] = Query(None),
    director: Optional[str] = Query(None),
    country: Optional[str] = Query(None),
    min_price: Optional[float] = Query(None, ge=0),
    max_price: Optional[float] = Query(None, ge=0),
    rating: Optional[str] = Query(None, pattern="^(G|PG|PG-13|R|NC-17)$"),
    status: Optional[str] = Query(None),
    theater: Optional[str] = Query(None),
    available_only: bool = Query(True),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    movie_status = None
    if status:
        try:
            movie_status = MovieStatus(status)
        except ValueError:
            pass
    movies = MovieService.get_movies(
        db, skip=skip, limit=limit, search=q, genre=genre, director=director,
        country=country, min_price=min_price, max_price=max_price, rating=rating,
        status=movie_status, theater_name=theater, available_only=available_only,
    )
    return [MovieListResponse.from_orm(m) for m in movies]


@router.get("/coming-soon", response_model=List[MovieListResponse])
def get_coming_soon(
    limit: int = Query(default=10, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return [MovieListResponse.from_orm(m) for m in MovieService.get_movies_coming_soon(db, limit)]


@router.get("/presales", response_model=List[MovieListResponse])
def get_presales(
    limit: int = Query(default=10, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return [MovieListResponse.from_orm(m) for m in MovieService.get_movies_in_presale(db, limit)]


@router.get("/home", response_model=HomeResponse)
def get_home_data(
    cartelera_limit: int = Query(default=8, ge=1, le=20),
    coming_soon_limit: int = Query(default=4, ge=1, le=10),
    presales_limit: int = Query(default=4, ge=1, le=10),
    db: Session = Depends(get_db),
):
    cache_key = f"home:{cartelera_limit}:{coming_soon_limit}:{presales_limit}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    data = MovieService.get_home_data(db, cartelera_limit, coming_soon_limit, presales_limit)
    result = {
        "cartelera": [MovieListResponse.from_orm(m).model_dump(mode="json") for m in data["cartelera"]],
        "coming_soon": [MovieListResponse.from_orm(m).model_dump(mode="json") for m in data["coming_soon"]],
        "presales": [MovieListResponse.from_orm(m).model_dump(mode="json") for m in data["presales"]],
    }
    cache.set(cache_key, result, ttl=settings.CACHE_HOME_TTL)
    return result


@router.get("/{movie_id}", response_model=MovieDetailResponse)
def get_movie(movie_id: int, db: Session = Depends(get_db)):
    from sqlalchemy import func as sa_func
    from app.models.rating import MovieRating

    movie = MovieService.get_movie_with_showtimes(db, movie_id)
    if not movie:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Película no encontrada")

    rating_agg = db.query(
        sa_func.avg(MovieRating.score).label("avg"),
        sa_func.count(MovieRating.id).label("cnt"),
    ).filter(MovieRating.movie_id == movie_id, MovieRating.is_active == True).one()

    avg_rating = round(float(rating_agg.avg), 1) if rating_agg.avg else None
    return MovieDetailResponse.from_orm(movie, average_rating=avg_rating, rating_count=rating_agg.cnt or 0)


@router.get("/{movie_id}/showtimes", response_model=List[ShowtimeResponse])
def get_movie_showtimes(
    movie_id: int,
    theater_id: Optional[int] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    if not MovieService.get_movie_by_id(db, movie_id):
        raise HTTPException(404, "Película no encontrada")
    showtimes = MovieService.get_movie_showtimes(db, movie_id, theater_id, start_date, end_date)
    return [ShowtimeResponse.from_orm(st) for st in showtimes]


@router.get("/{movie_id}/showtimes/{showtime_id}", response_model=ShowtimeResponse)
def get_showtime_by_id(
    movie_id: int,
    showtime_id: int,
    db: Session = Depends(get_db),
):
    """Retorna una función específica. Usado por booking-service para validar disponibilidad."""
    showtime = MovieService.get_showtime_by_id(db, movie_id, showtime_id)
    if not showtime:
        raise HTTPException(404, "Función no encontrada")
    return ShowtimeResponse.from_orm(showtime)


@router.get("/{movie_id}/showtimes/{showtime_id}/seats", response_model=SeatMapResponse)
def get_seat_map(
    movie_id: int,
    showtime_id: int,
    db: Session = Depends(get_db),
):
    """
    Mapa en tiempo real de asientos para una función.
    Combina layout (cache 1h) + ocupados de booking-service (cache 30s) + holds Redis (en vivo).
    Retorna 404 si la función no existe o no tiene sala asignada.
    """
    result = MovieService.get_seat_map(db, movie_id, showtime_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Función no encontrada")
    if result.get("no_template"):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Esta función no tiene una sala asignada. Asigna un hall_template_id para usar el mapa de asientos.",
        )
    return result


@router.get("/{movie_id}/theaters", response_model=List[TheaterResponse])
def get_movie_theaters(movie_id: int, db: Session = Depends(get_db)):
    theaters = MovieService.get_theaters_for_movie(db, movie_id)
    if theaters is None:
        raise HTTPException(404, "Película no encontrada")
    return [TheaterResponse.from_orm(t) for t in theaters]


@router.get("/{movie_id}/availability")
def get_movie_availability(movie_id: int, db: Session = Depends(get_db)):
    movie = MovieService.get_movie_with_showtimes(db, movie_id)
    if not movie:
        raise HTTPException(404, "Película no encontrada")

    today = cinema_today()
    cutoff = today + timedelta(days=3)
    upcoming = [
        st for st in movie.showtimes
        if st.is_active and today <= st.show_date <= cutoff
    ]
    by_date = {}
    for st in upcoming:
        key = st.show_date.isoformat()
        by_date.setdefault(key, []).append({
            "theater": st.theater.name, "time": st.show_time,
            "format": st.format.value, "available_tickets": st.available_tickets,
            "capacity": st.capacity,
        })

    return {
        "movie_id": movie.id,
        "title": movie.title,
        "status": movie.status.value,
        "is_presale": movie.is_presale,
        "price": movie.price,
        "theaters": movie.theaters,
        "total_available": movie.available_tickets,
        "is_available": movie.is_available,
        "occupancy_rate": movie.occupancy_rate,
        "upcoming_showtimes": by_date,
        "purchase_availability": movie.get_purchase_availability_info(),
    }


@router.get("/{movie_id}/ratings", response_model=List[RatingResponse])
def get_movie_ratings(
    movie_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Lista de calificaciones y reseñas de una película, ordenadas por fecha descendente."""
    from app.models.rating import MovieRating

    if not MovieService.get_movie_by_id(db, movie_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Película no encontrada")

    ratings = (
        db.query(MovieRating)
        .filter(MovieRating.movie_id == movie_id, MovieRating.is_active == True)
        .order_by(MovieRating.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [RatingResponse.from_orm(r) for r in ratings]


@router.get("/{movie_id}/my-rating", response_model=Optional[RatingResponse])
def get_my_rating(
    movie_id: int,
    db: Session = Depends(get_db),
    user_email: str = Depends(get_current_user_email),
):
    """Retorna la calificación del usuario autenticado para esta película, o null si no ha calificado."""
    from app.models.rating import MovieRating

    existing = (
        db.query(MovieRating)
        .filter(MovieRating.movie_id == movie_id, MovieRating.user_email == user_email)
        .first()
    )
    return RatingResponse.from_orm(existing) if existing else None


class RateMovieRequest(BaseModel):
    score: int = Field(..., ge=1, le=5, description="Calificación de 1 a 5 estrellas")
    review: Optional[str] = Field(None, max_length=500)


@router.post("/{movie_id}/rate", response_model=RatingResponse, status_code=status.HTTP_201_CREATED)
def rate_movie(
    movie_id: int,
    body: RateMovieRequest,
    db: Session = Depends(get_db),
    user_email: str = Depends(get_current_user_email),
):
    """
    Califica una película (1-5 estrellas). Requiere autenticación.
    El usuario debe haber asistido a la película (QR utilizado en taquilla).
    Un usuario solo puede tener una calificación por película; re-enviar actualiza la existente.
    """
    import httpx
    from app.models.rating import MovieRating

    movie = MovieService.get_movie_by_id(db, movie_id)
    if not movie:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Película no encontrada")
    release_connection(db)  # sin conexión tomada mientras se espera a booking

    # Verificar que el usuario haya asistido a la película (al menos un QR escaneado)
    # El endpoint interno también devuelve el primer nombre para persistirlo en la reseña
    check_url = (
        f"{settings.BOOKING_SERVICE_URL}/api/v1/purchases/internal/movies/{movie_id}/used-ticket"
    )
    # Si booking no contesta, se dice eso: no que la persona no fue a la película.
    unavailable = HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No pudimos comprobar tu asistencia. Intenta de nuevo.")
    try:
        resp = http.request(
            "GET",
            check_url,
            timeout=5.0,
            params={"user_email": user_email},
            headers={"X-Internal-Token": settings.INTERNAL_SERVICE_TOKEN},
        )
    except httpx.TransportError:
        raise unavailable
    if resp.status_code != status.HTTP_200_OK:
        raise unavailable
    booking_data = resp.json()
    has_used_ticket = booking_data.get("has_used_ticket", False)
    user_first_name = booking_data.get("first_name")

    if not has_used_ticket:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Solo puedes calificar películas a las que hayas asistido. "
            "Debes haber validado al menos un QR de esta película en taquilla.",
        )

    existing = (
        db.query(MovieRating)
        .filter(MovieRating.movie_id == movie_id, MovieRating.user_email == user_email)
        .first()
    )

    if existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ya calificaste esta película. Solo se permite una calificación por usuario.",
        )

    rating = MovieRating(
        movie_id=movie_id,
        user_email=user_email,
        user_first_name=user_first_name,
        score=body.score,
        review=body.review,
    )
    db.add(rating)
    try:
        db.commit()
    except IntegrityError:
        # Dos envíos a la vez: el segundo choca con uq_rating_movie_user.
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya calificaste esta película.")
    db.refresh(rating)
    return RatingResponse.from_orm(rating)
