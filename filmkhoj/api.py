"""The web service: search, accounts, lists, plans, playback and film administration."""
import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import plans
from .auth import check_password, hash_password, make_token, read_token
from .search import SearchEngine
from .store import Store

ROOT = Path(__file__).resolve().parents[1]
COMMONS = "https://upload.wikimedia.org/wikipedia/commons/transcoded"


class SignUp(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    password: str = Field(min_length=8, max_length=128)


class SignIn(BaseModel):
    email: str
    password: str


class Order(BaseModel):
    plan: str
    period: str = "month"


class Payment(BaseModel):
    order: str
    payment: str
    signature: str


class Film(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    year: int = Field(ge=1888, le=2100)
    genres: list[str] = Field(min_length=1, max_length=6)
    cast: list[str] = Field(default=[], max_length=20)
    plot: str = Field(min_length=20, max_length=4000)


def clip_url(file: str, height: int) -> str:
    name = file.rsplit("/", 1)[-1]
    return f"{COMMONS}/{file.rsplit('/', 1)[0]}/{quote(name)}/{quote(name)}.{height}p.vp9.webm"


def card(movie: dict) -> dict:
    return {"id": movie["id"], "title": movie["title"], "year": movie["year"], "genres": movie["genres"],
            "cast": movie["cast"][:4], "plot": movie["plot"], "playable": bool(movie.get("open"))}


def create_app(engine: SearchEngine | None = None, store: Store | None = None, secret: str | None = None, per_minute: int = 120) -> FastAPI:
    secret = secret or os.environ.get("FILMKHOJ_SECRET") or secrets.token_hex(32)
    gateway = plans.TestGateway(secret)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine or SearchEngine.from_files()
        app.state.store = store or Store(os.environ.get("FILMKHOJ_DB", "filmkhoj.db"))
        yield

    app = FastAPI(title="FilmKhoj", version="1.0", lifespan=lifespan)
    calls: dict[str, deque] = defaultdict(deque)

    @app.middleware("http")
    async def limit(request: Request, call_next):
        """A simple per-visitor limit on the API, so one client cannot hog the search model."""
        if request.url.path.startswith("/api/"):
            seen, current = calls[request.client.host if request.client else "?"], time.monotonic()
            while seen and current - seen[0] > 60:
                seen.popleft()
            if len(seen) >= per_minute:
                from fastapi.responses import JSONResponse
                return JSONResponse({"detail": "Too many requests. Try again in a minute."}, 429)
            seen.append(current)
        return await call_next(request)

    def search_engine(request: Request) -> SearchEngine:
        return request.app.state.engine

    def data(request: Request) -> Store:
        return request.app.state.store

    def viewer(authorization: str = Header(default=""), db: Store = Depends(data)) -> dict:
        claims = read_token(authorization.removeprefix("Bearer "), secret)
        user = claims and claims.get("use") == "session" and db.user(claims["uid"])
        if not user:
            raise HTTPException(401, "Sign in to do this.")
        if user["plan"] != "free" and datetime.fromisoformat(user["plan_ends"]) < datetime.now(timezone.utc):
            db.set_plan(user["id"], "free")
            user = db.user(user["id"])
        return user

    def admin(user: dict = Depends(viewer)) -> dict:
        if user["role"] != "admin":
            raise HTTPException(403, "Only an admin can change the catalogue.")
        return user

    def film_or_404(film: int, engine: SearchEngine) -> dict:
        if film not in engine.movies:
            raise HTTPException(404, "There is no film with that number.")
        return engine.movies[film]

    def me(user: dict) -> dict:
        return {k: user[k] for k in ("id", "name", "email", "role", "plan", "plan_ends")}

    # Search

    @app.get("/api/health")
    def health(engine: SearchEngine = Depends(search_engine)):
        return {"ok": True, "films": len(engine.movies)}

    @app.get("/api/suggest")
    def suggest(q: str = Query(max_length=80), engine: SearchEngine = Depends(search_engine)):
        return engine.suggest(q)

    @app.get("/api/search")
    def search(q: str = Query(min_length=1, max_length=300), limit: int = Query(20, ge=1, le=50), genre: str | None = None,
               start: int | None = None, end: int | None = None, engine: SearchEngine = Depends(search_engine)):
        began = time.perf_counter()
        hits = engine.search(q, limit, genre, start, end)
        return {"took_ms": round(1000 * (time.perf_counter() - began), 1),
                "results": [{**card(h["movie"]), "why": h["why"], "matched": h["matched"]} for h in hits]}

    @app.get("/api/films/{film}")
    def film(film: int, engine: SearchEngine = Depends(search_engine), db: Store = Depends(data)):
        m = film_or_404(film, engine)
        return {**card(m), "cast": m["cast"], "wiki": m.get("wiki"), "licence": m.get("licence"), "rating": db.rating(film),
                "similar": [card(s["movie"]) for s in engine.similar(film)]}

    # Accounts

    @app.post("/api/signup", status_code=201)
    def signup(body: SignUp, db: Store = Depends(data)):
        if db.user_by_email(body.email):
            raise HTTPException(409, "That email already has an account. Sign in instead.")
        admins = {e.strip().lower() for e in os.environ.get("FILMKHOJ_ADMINS", "").split(",") if e.strip()}
        user = db.add_user(body.name.strip(), body.email, hash_password(body.password), "admin" if body.email.lower() in admins else "viewer")
        return {"token": make_token({"uid": user["id"], "use": "session"}, secret, 60 * 24 * 7), "user": me(user)}

    @app.post("/api/signin")
    def signin(body: SignIn, db: Store = Depends(data)):
        user = db.user_by_email(body.email)
        if not user or not check_password(body.password, user["password"]):
            raise HTTPException(401, "The email or password is not right.")
        return {"token": make_token({"uid": user["id"], "use": "session"}, secret, 60 * 24 * 7), "user": me(user)}

    @app.get("/api/me")
    def profile(user: dict = Depends(viewer), db: Store = Depends(data)):
        return {**me(user), "later": db.listed(user["id"], "later"), "favourite": db.listed(user["id"], "favourite"), "history": db.listed(user["id"], "history")}

    # Lists and ratings

    @app.put("/api/lists/{kind}/{film}", status_code=204)
    def keep(kind: str, film: int, user: dict = Depends(viewer), engine: SearchEngine = Depends(search_engine), db: Store = Depends(data)):
        if kind not in ("later", "favourite"):
            raise HTTPException(404, "Lists are 'later' and 'favourite'.")
        film_or_404(film, engine)
        held = db.listed(user["id"], kind)
        room = plans.PLANS[user["plan"]].lists
        if film not in held and len(held) >= room:
            raise HTTPException(402, f"Your plan keeps up to {room} films in a list. Remove one or move up a plan.")
        db.put(user["id"], kind, film)

    @app.delete("/api/lists/{kind}/{film}", status_code=204)
    def drop(kind: str, film: int, user: dict = Depends(viewer), db: Store = Depends(data)):
        db.take(user["id"], kind, film)

    @app.put("/api/ratings/{film}/{stars}")
    def rate(film: int, stars: int, user: dict = Depends(viewer), engine: SearchEngine = Depends(search_engine), db: Store = Depends(data)):
        film_or_404(film, engine)
        if not 1 <= stars <= 5:
            raise HTTPException(422, "Give one to five stars.")
        return db.rate(user["id"], film, stars)

    # Plans (test mode)

    @app.get("/api/plans")
    def list_plans():
        return [vars(p) for p in plans.PLANS.values()]

    @app.post("/api/orders", status_code=201)
    def order(body: Order, user: dict = Depends(viewer), db: Store = Depends(data)):
        try:
            amount = plans.price(body.plan, body.period)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        number = gateway.create_order()
        db.add_order(number, user["id"], body.plan, body.period, amount)
        return {"order": number, "amount": amount, "currency": "INR", "test_mode": True}

    @app.post("/api/test-gateway/{number}")
    def pretend_checkout(number: str, user: dict = Depends(viewer), db: Store = Depends(data)):
        """Stands in for the payment company's own checkout window."""
        found = db.order(number)
        if not found or found["user"] != user["id"]:
            raise HTTPException(404, "There is no such order.")
        payment, signature = gateway.pay(number)
        return {"order": number, "payment": payment, "signature": signature}

    @app.post("/api/orders/verify")
    def verify(body: Payment, user: dict = Depends(viewer), db: Store = Depends(data)):
        found = db.order(body.order)
        if not found or found["user"] != user["id"]:
            raise HTTPException(404, "There is no such order.")
        if not gateway.verify(body.order, body.payment, body.signature):
            raise HTTPException(400, "The payment could not be confirmed, so the plan was not changed.")
        if not db.pay_order(body.order, body.payment):
            raise HTTPException(409, "This order has already been used.")
        started = datetime.now(timezone.utc)
        db.set_plan(user["id"], found["plan"], found["amount"], started.isoformat(), plans.expiry(found["period"], started).isoformat())
        return me(db.user(user["id"]))

    @app.post("/api/plan/cancel")
    def cancel(user: dict = Depends(viewer), db: Store = Depends(data)):
        if user["plan"] == "free":
            raise HTTPException(409, "You are on the Free plan already.")
        back = plans.refund(user["plan_paid"], datetime.fromisoformat(user["plan_started"]), datetime.fromisoformat(user["plan_ends"]))
        db.set_plan(user["id"], "free")
        return {"refund": back, "currency": "INR", "test_mode": True}

    # Playback

    @app.get("/api/play/{film}")
    def play(film: int, height: int | None = None, user: dict = Depends(viewer), engine: SearchEngine = Depends(search_engine), db: Store = Depends(data)):
        """A link that works for two hours, at the best quality the plan allows."""
        m = film_or_404(film, engine)
        if not m.get("open"):
            raise HTTPException(404, "Only the openly licensed films can be played here.")
        given = plans.allowed_height(user["plan"], height)
        db.put(user["id"], "history", film)
        ticket = make_token({"film": film, "h": given, "use": "play"}, secret, 120)
        return {"url": f"/watch/{ticket}", "height": given, "plan": user["plan"]}

    @app.get("/watch/{ticket}")
    def watch(ticket: str, engine: SearchEngine = Depends(search_engine)):
        claims = read_token(ticket, secret)
        if not claims or claims.get("use") != "play" or claims["film"] not in engine.movies:
            raise HTTPException(403, "This link has expired. Press play again.")
        return RedirectResponse(clip_url(engine.movies[claims["film"]]["file"], claims["h"]), 302)

    # Catalogue

    @app.post("/api/films", status_code=201)
    def add_film(body: Film, _: dict = Depends(admin), engine: SearchEngine = Depends(search_engine)):
        movie = {**body.model_dump(), "id": max(engine.movies) + 1, "plot": re.sub(r"\s+", " ", body.plot).strip()}
        engine.upsert(movie)
        return card(movie)

    @app.put("/api/films/{film}")
    def edit_film(film: int, body: Film, _: dict = Depends(admin), engine: SearchEngine = Depends(search_engine)):
        old = film_or_404(film, engine)
        engine.upsert({**old, **body.model_dump()})
        return card(engine.movies[film])

    @app.delete("/api/films/{film}", status_code=204)
    def delete_film(film: int, _: dict = Depends(admin), engine: SearchEngine = Depends(search_engine)):
        film_or_404(film, engine)
        engine.delete(film)

    if (ROOT / "web").exists():
        app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
    return app


app = create_app()
