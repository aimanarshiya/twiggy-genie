from __future__ import annotations

import concurrent.futures
import json
import os
import threading
import uuid
from datetime import datetime, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.errors import ConflictError, ValidationAppError
from app.core.supabase_auth import SupabaseCustomerTokenVerifier
from app.database.base import Base
from app.models import Cart, CartItem, Dish, Order, OrderEvent, Restaurant, User
from app.schemas.auth import EvalTokenRequest
from app.schemas.order import PlaceOrderRequest
from app.services import auth_service, cart_service, order_lifecycle_service, order_service, order_tracking_service, supabase_user_service

TEST_POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not TEST_POSTGRES_URL,
    reason="Set TEST_POSTGRES_URL to an isolated PostgreSQL test database (never production Supabase).",
)


@pytest.fixture(scope="module")
def pg_session_factory():
    assert TEST_POSTGRES_URL is not None
    # Safety guard: refuse any Supabase host even if accidentally set
    lowered = TEST_POSTGRES_URL.lower()
    if "supabase.co" in lowered or "supabase.com" in lowered:
        pytest.fail("Refusing to run destructive concurrency tests against a Supabase host!")

    engine = create_engine(TEST_POSTGRES_URL, pool_size=12, max_overflow=12, pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    with factory() as s:
        s.add_all(
            [
                Restaurant(
                    id="R001",
                    name="PG Dosa Corner",
                    city="Bengaluru",
                    cuisine="South Indian",
                    description="Isolated PG fixture.",
                    lat=12.97,
                    lng=77.59,
                    rating=4.6,
                    open_hours="10:00-23:00",
                    is_open=True,
                    price_band=1,
                ),
                Restaurant(
                    id="R020",
                    name="PG Chinese Corner",
                    city="Mumbai",
                    cuisine="Chinese",
                    description="Isolated PG fixture.",
                    lat=19.07,
                    lng=72.87,
                    rating=4.2,
                    open_hours="10:00-23:00",
                    is_open=True,
                    price_band=2,
                ),
            ]
        )
        s.flush()
        s.add_all(
            [
                Dish(id="D0001", restaurant_id="R001", name="Steamed Idli", veg_type="veg", jain_friendly=True, spice_level=0, allergens=[], price=120, prep_minutes=12, rating=4.7),
                Dish(id="D0008", restaurant_id="R020", name="Hakka Noodles", veg_type="veg", jain_friendly=False, spice_level=3, allergens=["gluten", "soy"], price=250, prep_minutes=15, rating=4.2),
            ]
        )
        s.commit()

    yield factory

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _new_user(factory, prefix: str, diet: str = "veg"):
    with factory() as s:
        tok = auth_service.issue_eval_token(s, EvalTokenRequest(user_id=f"{prefix}-{uuid.uuid4()}", diet=diet))
        return auth_service.authenticate_bearer_token(s, tok.access_token)


def test_pg_concurrent_supabase_first_login_creates_one_internal_user(pg_session_factory, monkeypatch):
    subject = uuid.uuid4()
    settings = get_settings().model_copy(
        update={
            "supabase_customer_auth_enabled": True,
            "supabase_url": "https://twiggy-test.supabase.co",
        }
    )
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": "pg-concurrent-customer", "use": "sig", "alg": "ES256"})
    now = int(datetime.now(timezone.utc).timestamp())
    token = jwt.encode(
        {
            "iss": settings.supabase_auth_issuer,
            "aud": "authenticated",
            "sub": str(subject),
            "role": "authenticated",
            "is_anonymous": False,
            "iat": now,
            "nbf": now,
            "exp": now + 300,
            "email": f"{subject}@example.test",
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "pg-concurrent-customer"},
    )
    verifier = SupabaseCustomerTokenVerifier(settings)
    monkeypatch.setattr(verifier._jwks_client, "fetch_data", lambda: {"keys": [jwk]})
    identity = verifier.verify(token)
    n_threads = 8
    barrier = threading.Barrier(n_threads)

    def worker(_: int) -> str:
        barrier.wait()
        with pg_session_factory() as session:
            return supabase_user_service.resolve_supabase_user(session, identity).id

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as executor:
        internal_ids = list(executor.map(worker, range(n_threads)))

    assert len(set(internal_ids)) == 1
    assert internal_ids[0] != str(subject)
    with pg_session_factory() as session:
        matches = session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.supabase_auth_id == subject)
        )
    assert matches == 1


def test_pg_concurrent_add_to_cart_new_user_no_lost_updates(pg_session_factory):
    user = _new_user(pg_session_factory, "pg-cart-new")
    n_threads = 8
    barrier = threading.Barrier(n_threads)

    def worker(_: int):
        barrier.wait()
        with pg_session_factory() as s:
            cart_service.add_to_cart(s, user, restaurant_id="R001", dish_id="D0001", quantity=1)
            return True

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as ex:
        results = list(ex.map(worker, range(n_threads)))

    assert all(results)
    with pg_session_factory() as s:
        active_carts = s.scalar(
            select(func.count()).select_from(Cart).where(Cart.user_id == user.user_id, Cart.status == "active")
        )
        cart = cart_service.view_cart(s, user)
        assert active_carts == 1
        assert len(cart.items) == 1
        assert cart.items[0].quantity == n_threads
        assert cart.subtotal.amount_paise == n_threads * 12000
        # Version started at 1 and incremented atomically n_threads times
        assert cart.version == 1 + n_threads


def test_pg_concurrent_add_to_cart_existing_item_and_max_quantity_atomic(pg_session_factory):
    user = _new_user(pg_session_factory, "pg-cart-max")
    max_qty = get_settings().max_item_quantity  # 50
    with pg_session_factory() as s:
        cart_service.add_to_cart(s, user, restaurant_id="R001", dish_id="D0001", quantity=45)

    # 8 concurrent threads each try to add 1 -> exactly 5 succeed, 3 rejected with INVALID_QUANTITY
    n_threads = 8
    barrier = threading.Barrier(n_threads)

    def worker(_: int):
        barrier.wait()
        with pg_session_factory() as s:
            try:
                cart_service.add_to_cart(s, user, restaurant_id="R001", dish_id="D0001", quantity=1)
                return "OK"
            except ValidationAppError as exc:
                return exc.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as ex:
        outcomes = list(ex.map(worker, range(n_threads)))

    assert outcomes.count("OK") == 5
    assert outcomes.count("INVALID_QUANTITY") == 3
    with pg_session_factory() as s:
        item = s.scalar(
            select(CartItem).join(Cart, Cart.id == CartItem.cart_id).where(Cart.user_id == user.user_id)
        )
        assert item is not None and item.quantity == max_qty


def test_pg_concurrent_cancel_order_emits_exactly_one_event(pg_session_factory):
    user = _new_user(pg_session_factory, "pg-cancel")
    with pg_session_factory() as s:
        cart_service.add_to_cart(s, user, restaurant_id="R001", dish_id="D0001", quantity=2)
        preview = order_service.preview_order(s, user)
        order = order_service.place_order(
            s,
            user,
            PlaceOrderRequest(
                confirmation_id=preview.confirmation_id,
                preview_hash=preview.preview_hash,
                explicit_confirmation=True,
                idempotency_key=f"pg-cancel-{uuid.uuid4()}",
            ),
        )

    n_threads = 8
    barrier = threading.Barrier(n_threads)

    def worker(idx: int):
        barrier.wait()
        with pg_session_factory() as s:
            try:
                order_tracking_service.cancel_order(s, user, order.id, reason=f"cancel-race-{idx}")
                return "CANCELLED"
            except ConflictError as exc:
                return exc.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as ex:
        outcomes = list(ex.map(worker, range(n_threads)))

    assert outcomes.count("CANCELLED") == 1
    assert outcomes.count("ORDER_ALREADY_CANCELLED") == n_threads - 1

    with pg_session_factory() as s:
        event_count = s.scalar(
            select(func.count())
            .select_from(OrderEvent)
            .where(OrderEvent.order_id == order.id, OrderEvent.event_type == "order_cancelled")
        )
        assert event_count == 1
        db_order = s.get(Order, order.id)
        assert db_order is not None and db_order.status == "cancelled"


def test_pg_concurrent_lifecycle_transition_emits_exactly_one_event(pg_session_factory):
    user = _new_user(pg_session_factory, "pg-lifecycle")
    with pg_session_factory() as s:
        cart_service.add_to_cart(s, user, restaurant_id="R001", dish_id="D0001", quantity=1)
        preview = order_service.preview_order(s, user)
        order = order_service.place_order(
            s,
            user,
            PlaceOrderRequest(
                confirmation_id=preview.confirmation_id,
                preview_hash=preview.preview_hash,
                explicit_confirmation=True,
                idempotency_key=f"pg-lifecycle-{uuid.uuid4()}",
            ),
        )

    workers = 8
    barrier = threading.Barrier(workers)

    def worker(_: int):
        barrier.wait()
        with pg_session_factory() as s:
            try:
                order_lifecycle_service.transition_order_status(
                    s,
                    order_id=order.id,
                    expected_status="placed",
                    target_status="accepted",
                    source="staging_simulator",
                )
                return "OK"
            except ConflictError as exc:
                return exc.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(worker, range(workers)))
    assert results.count("OK") == 1
    assert results.count("ORDER_STATUS_CONFLICT") == workers - 1
    with pg_session_factory() as s:
        saved = s.get(Order, order.id)
        assert saved is not None and saved.status == "accepted"
        event_count = s.scalar(
            select(func.count()).select_from(OrderEvent).where(
                OrderEvent.order_id == order.id, OrderEvent.event_type == "order_accepted"
            )
        )
        assert event_count == 1


def test_pg_concurrent_place_order_same_and_different_keys(pg_session_factory):
    # Same idempotency key -> exactly 1 order, all threads return same ID
    u1 = _new_user(pg_session_factory, "pg-place-same")
    with pg_session_factory() as s:
        cart_service.add_to_cart(s, u1, restaurant_id="R001", dish_id="D0001", quantity=2)
        p1 = order_service.preview_order(s, u1)

    n_threads = 6
    b1 = threading.Barrier(n_threads)
    idem_key = f"pg-same-{uuid.uuid4()}"

    def place_same(_: int):
        b1.wait()
        with pg_session_factory() as s:
            return order_service.place_order(
                s,
                u1,
                PlaceOrderRequest(
                    confirmation_id=p1.confirmation_id,
                    preview_hash=p1.preview_hash,
                    explicit_confirmation=True,
                    idempotency_key=idem_key,
                ),
            ).id

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as ex:
        ids = list(ex.map(place_same, range(n_threads)))
    assert len(set(ids)) == 1

    # Different idempotency keys, same confirmation -> exactly 1 succeeds
    u2 = _new_user(pg_session_factory, "pg-place-diff")
    with pg_session_factory() as s:
        cart_service.add_to_cart(s, u2, restaurant_id="R001", dish_id="D0001", quantity=2)
        p2 = order_service.preview_order(s, u2)

    b2 = threading.Barrier(n_threads)

    def place_diff(idx: int):
        b2.wait()
        with pg_session_factory() as s:
            try:
                order_service.place_order(
                    s,
                    u2,
                    PlaceOrderRequest(
                        confirmation_id=p2.confirmation_id,
                        preview_hash=p2.preview_hash,
                        explicit_confirmation=True,
                        idempotency_key=f"pg-diff-{idx}-{uuid.uuid4()}",
                    ),
                )
                return "PLACED"
            except ConflictError as exc:
                return exc.code

    with concurrent.futures.ThreadPoolExecutor(max_workers=n_threads) as ex:
        outcomes = list(ex.map(place_diff, range(n_threads)))
    assert outcomes.count("PLACED") == 1
    with pg_session_factory() as s:
        cnt = s.scalar(select(func.count()).select_from(Order).where(Order.user_id == u2.user_id))
        assert cnt == 1
