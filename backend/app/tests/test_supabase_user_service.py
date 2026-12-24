from __future__ import annotations

import json
import re
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError
from app.core.supabase_auth import SupabaseCustomerIdentity, SupabaseCustomerTokenVerifier
from app.database.base import Base
from app.models.cart import Cart
from app.models.order import Order
from app.models.user import User
from app.services.supabase_user_service import (
    _constraint_name,
    _is_email_conflict,
    _is_supabase_identity_conflict,
    resolve_supabase_user,
)

_TEST_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
_TEST_JWK = json.loads(ECAlgorithm.to_jwk(_TEST_PRIVATE_KEY.public_key()))
_TEST_JWK.update({"kid": "mapping-test-key", "use": "sig", "alg": "ES256"})


def _signed_identity(
    *,
    subject: UUID | None = None,
    email: str | None = "customer@example.test",
) -> tuple[str, SupabaseCustomerIdentity, Settings, SupabaseCustomerTokenVerifier]:
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="integration-test-secret-key-at-least-32-bytes",
        supabase_customer_auth_enabled=True,
        supabase_url="https://twiggy-test.supabase.co",
    )
    verifier = SupabaseCustomerTokenVerifier(settings)
    verifier._jwks_client.fetch_data = lambda: {"keys": [_TEST_JWK]}
    now = int(datetime.now(timezone.utc).timestamp())
    claims = {
        "iss": settings.supabase_auth_issuer,
        "aud": "authenticated",
        "sub": str(subject or uuid4()),
        "role": "authenticated",
        "is_anonymous": False,
        "iat": now,
        "nbf": now,
        "exp": now + 300,
    }
    if email is not None:
        claims["email"] = email
    token = jwt.encode(
        claims,
        _TEST_PRIVATE_KEY,
        algorithm="ES256",
        headers={"kid": "mapping-test-key"},
    )
    return token, verifier.verify(token), settings, verifier


def _identity(*, subject: UUID | None = None, email: str | None = "customer@example.test") -> SupabaseCustomerIdentity:
    return _signed_identity(subject=subject, email=email)[1]


def test_new_supabase_identity_creates_internal_user(db_session):
    identity = _identity(email=" Customer@Example.Test ")

    user = resolve_supabase_user(db_session, identity)

    assert user.id != str(identity.subject)
    assert UUID(user.id)
    assert user.supabase_auth_id == identity.subject
    assert user.email == "customer@example.test"
    assert user.profile_json == {
        "diet": None,
        "allergens": [],
        "city": None,
        "budget_inr": None,
    }
    assert user.is_active is True
    assert db_session.scalar(select(func.count()).select_from(User)) == 1


def test_repeated_login_returns_same_internal_user_without_overwriting_email(db_session):
    identity = _identity(email="first@example.test")
    original = resolve_supabase_user(db_session, identity)
    second_login = resolve_supabase_user(
        db_session,
        _identity(subject=identity.subject, email="updated@example.test"),
    )

    assert second_login.id == original.id
    assert second_login.email == "first@example.test"


def test_identity_without_email_creates_user_safely(db_session):
    user = resolve_supabase_user(db_session, _identity(email=None))

    assert user.email is None
    assert user.supabase_auth_id is not None
    assert user.is_active is True


def test_existing_user_rows_default_to_active(db_session):
    user = User(id=str(uuid4()), external_id="legacy-active-user")
    db_session.add(user)
    db_session.commit()

    assert user.is_active is True


def test_email_collision_requires_account_link_without_disclosing_account(db_session):
    existing = User(email="Customer@Example.Test ", external_id="legacy-customer")
    db_session.add(existing)
    db_session.commit()

    with pytest.raises(ConflictError) as error:
        resolve_supabase_user(db_session, _identity())

    assert error.value.code == "SUPABASE_ACCOUNT_LINK_REQUIRED"
    assert "customer@example.test" not in error.value.message
    assert db_session.scalar(select(func.count()).select_from(User)) == 1
    assert db_session.get(User, existing.id).supabase_auth_id is None


def test_disabled_mapped_user_is_rejected(db_session):
    identity = _identity()
    mapped_user = resolve_supabase_user(db_session, identity)
    mapped_user.is_active = False
    db_session.commit()

    with pytest.raises(ForbiddenError) as error:
        resolve_supabase_user(db_session, identity)

    assert error.value.code == "ACCOUNT_UNAVAILABLE"


def test_mapping_preserves_internal_foreign_key_identity(db_session):
    identity = _identity()
    user = resolve_supabase_user(db_session, identity)
    cart = Cart(user_id=user.id)
    db_session.add(cart)
    db_session.commit()

    stored_cart = db_session.get(Cart, cart.id)
    assert stored_cart is not None
    assert stored_cart.user_id == user.id
    assert stored_cart.user_id != str(identity.subject)
    assert next(iter(Cart.__table__.c.user_id.foreign_keys)).target_fullname == "users.id"
    assert next(iter(Order.__table__.c.user_id.foreign_keys)).target_fullname == "users.id"


def test_identity_migration_is_additive_and_preserves_existing_identity_references():
    migration_path = (
        Path(__file__).resolve().parents[3]
        / "supabase"
        / "migrations"
        / "20261224205200_add_supabase_identity_to_users.sql"
    )
    migration = re.sub(r"\s+", " ", migration_path.read_text(encoding="utf-8")).lower()

    assert "alter table public.users add column supabase_auth_id uuid" in migration
    assert "add column is_active boolean not null default true" in migration
    assert "add constraint uq_users_supabase_auth_id unique (supabase_auth_id)" in migration
    assert "create index ix_users_supabase_auth_id" in migration
    assert not re.search(r"\b(drop|truncate|delete|update)\b", migration)
    assert "alter table public.carts" not in migration
    assert "alter table public.orders" not in migration
    assert "users.id" not in migration


def test_user_constraints_enforce_unique_supabase_id_and_email(db_session):
    identity = _identity()
    user = resolve_supabase_user(db_session, identity)

    db_session.add(User(email="another@example.test", supabase_auth_id=identity.subject))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    db_session.add(User(email=user.email))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_concurrent_first_login_returns_winning_mapping(db_session):
    identity = _identity()
    winner = User(
        id="b6ac38b6-c043-4321-ae5d-fd99eb573a12",
        supabase_auth_id=identity.subject,
        email=identity.email,
        is_active=True,
    )

    class SimulatedConcurrentSession:
        def __init__(self):
            self.scalar_calls = 0
            self.added_user: User | None = None

        def scalar(self, _statement):
            self.scalar_calls += 1
            return winner if self.scalar_calls == 3 else None

        def begin_nested(self):
            return nullcontext()

        def add(self, user):
            self.added_user = user

        def flush(self):
            raise IntegrityError(
                "INSERT INTO users",
                {},
                sqlite3.IntegrityError("UNIQUE constraint failed: users.supabase_auth_id"),
            )

    session = SimulatedConcurrentSession()
    assert resolve_supabase_user(session, identity) is winner
    assert session.added_user is not None
    assert session.added_user.id != winner.id


def test_simultaneous_first_login_creates_only_one_user(tmp_path):
    database_path = tmp_path / "supabase_identity_race.sqlite"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    identity = _identity(email=None)
    initial_lookup_barrier = threading.Barrier(2)
    synchronized_connections: set[int] = set()
    synchronization_lock = threading.Lock()

    @event.listens_for(engine, "after_cursor_execute")
    def synchronize_initial_identity_lookups(
        connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ):
        if "FROM users" not in statement or "users.supabase_auth_id =" not in statement:
            return
        connection_id = id(connection.connection.driver_connection)
        with synchronization_lock:
            if connection_id in synchronized_connections:
                return
            synchronized_connections.add(connection_id)
        initial_lookup_barrier.wait(timeout=10)

    def login() -> str:
        with session_factory() as session:
            return resolve_supabase_user(session, identity).id

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            internal_ids = list(executor.map(lambda _index: login(), range(2)))
        with session_factory() as session:
            count = session.scalar(
                select(func.count()).select_from(User).where(User.supabase_auth_id == identity.subject)
            )
        assert internal_ids[0] == internal_ids[1]
        assert count == 1
    finally:
        event.remove(engine, "after_cursor_execute", synchronize_initial_identity_lookups)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_unrelated_integrity_errors_are_not_swallowed(db_session):
    db_session.execute(
        text(
            "CREATE TRIGGER reject_test_user BEFORE INSERT ON users "
            "WHEN NEW.external_id = 'triggered-integrity-error' "
            "BEGIN SELECT RAISE(ABORT, 'unrelated integrity failure'); END"
        )
    )
    identity = _identity(email=None)
    original_add = db_session.add

    def add_with_trigger_user(user):
        user.external_id = "triggered-integrity-error"
        original_add(user)

    db_session.add = add_with_trigger_user

    with pytest.raises(IntegrityError, match="unrelated integrity failure"):
        resolve_supabase_user(db_session, identity)

    assert db_session.scalar(select(User).where(User.supabase_auth_id == identity.subject)) is None


def test_commit_failure_rolls_back_and_leaves_session_usable(db_session):
    identity = _identity(email=None)
    original_commit = db_session.commit
    engine = db_session.get_bind()

    def begin_sqlite_transaction(connection):
        connection.exec_driver_sql("BEGIN")

    event.listen(engine, "begin", begin_sqlite_transaction)

    def fail_commit():
        raise IntegrityError(
            "COMMIT",
            {},
            sqlite3.IntegrityError("deferred unrelated constraint failure"),
        )

    db_session.commit = fail_commit
    try:
        with pytest.raises(IntegrityError, match="deferred unrelated constraint failure"):
            resolve_supabase_user(db_session, identity)
    finally:
        db_session.commit = original_commit
        event.remove(engine, "begin", begin_sqlite_transaction)

    assert db_session.scalar(select(User).where(User.supabase_auth_id == identity.subject)) is None
    db_session.execute(text("SELECT 1"))


def _configure_rest_customer_auth(monkeypatch, verifier: SupabaseCustomerTokenVerifier) -> None:
    monkeypatch.setenv("SUPABASE_CUSTOMER_AUTH_ENABLED", "true")
    monkeypatch.setenv("SUPABASE_URL", "https://twiggy-test.supabase.co")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )


@pytest.mark.parametrize("failure", ["malformed", "expired", "invalid_signature"])
def test_rest_customer_auth_rejects_invalid_bearer_tokens(
    client,
    db_session,
    monkeypatch,
    failure: str,
):
    token, _, _, verifier = _signed_identity()
    _configure_rest_customer_auth(monkeypatch, verifier)

    if failure == "malformed":
        token = "not.a.valid.jwt"
    else:
        claims = jwt.decode(token, options={"verify_signature": False})
        signing_key = _TEST_PRIVATE_KEY
        if failure == "expired":
            claims["exp"] = int(datetime.now(timezone.utc).timestamp()) - 60
        else:
            signing_key = ec.generate_private_key(ec.SECP256R1())
        token = jwt.encode(
            claims,
            signing_key,
            algorithm="ES256",
            headers={"kid": "mapping-test-key"},
        )

    try:
        response = client.get("/api/cart", headers={"Authorization": f"Bearer {token}"})

        assert response.status_code == 401
        assert db_session.scalar(select(func.count()).select_from(User)) == 0
    finally:
        get_settings.cache_clear()


def test_rest_customer_auth_fails_closed_when_jwks_is_unavailable(
    client,
    db_session,
    monkeypatch,
):
    token, _, settings, _ = _signed_identity()
    verifier = SupabaseCustomerTokenVerifier(settings)

    def fail_jwks_request():
        raise jwt.PyJWKClientConnectionError("mocked JWKS outage")

    verifier._jwks_client.fetch_data = fail_jwks_request
    _configure_rest_customer_auth(monkeypatch, verifier)

    try:
        response = client.get("/api/cart", headers={"Authorization": f"Bearer {token}"})

        assert response.status_code == 401
        assert db_session.scalar(select(func.count()).select_from(User)) == 0
    finally:
        get_settings.cache_clear()


def test_rest_customer_token_resolves_to_internal_user(client, db_session, monkeypatch):
    token, identity, _, verifier = _signed_identity()
    _configure_rest_customer_auth(monkeypatch, verifier)

    try:
        response = client.get("/api/cart", headers={"Authorization": f"Bearer {token}"})

        assert response.status_code == 200
        assert response.json()["status"] == "empty"
        user = db_session.scalar(select(User).where(User.supabase_auth_id == identity.subject))
        assert user is not None
        assert user.id != str(identity.subject)
        user.is_active = False
        db_session.commit()

        disabled_response = client.get("/api/cart", headers={"Authorization": f"Bearer {token}"})
        assert disabled_response.status_code == 403
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize(
    "constraint_name,expected_classifier",
    [
        ("uq_users_supabase_auth_id", "supabase"),
        ("uq_users_email", "email"),
    ],
)
def test_postgres_unique_constraint_names_are_classified(constraint_name, expected_classifier):
    class OriginalError:
        diag = type("Diagnostic", (), {"constraint_name": constraint_name})()

    error = IntegrityError("INSERT INTO users", {}, OriginalError())
    name = _constraint_name(error)

    if expected_classifier == "supabase":
        assert _is_supabase_identity_conflict(error, name)
        assert not _is_email_conflict(error, name)
    else:
        assert _is_email_conflict(error, name)
        assert not _is_supabase_identity_conflict(error, name)


@pytest.mark.parametrize("unverified", ["user-id", {"sub": str(uuid4())}, object()])
def test_arbitrary_or_unverified_objects_cannot_create_mapping(db_session, unverified):
    with pytest.raises(TypeError, match="verified Supabase customer identity"):
        resolve_supabase_user(db_session, unverified)

    assert db_session.scalar(select(func.count()).select_from(User)) == 0


def test_identity_with_invalid_claim_shape_cannot_create_mapping(db_session):
    identity = _identity()
    invalid_identity = object.__new__(SupabaseCustomerIdentity)
    object.__setattr__(invalid_identity, "subject", identity.subject)
    object.__setattr__(invalid_identity, "email", identity.email)
    object.__setattr__(invalid_identity, "issuer", identity.issuer)
    object.__setattr__(invalid_identity, "audience", "authenticated")
    object.__setattr__(invalid_identity, "role", "authenticated")
    object.__setattr__(invalid_identity, "expires_at", identity.expires_at)

    with pytest.raises(TypeError, match="verified Supabase customer identity"):
        resolve_supabase_user(db_session, invalid_identity)

    assert db_session.scalar(select(func.count()).select_from(User)) == 0


def test_public_identity_constructor_cannot_create_verified_mapping(db_session):
    assert not hasattr(SupabaseCustomerIdentity, "_from_verified_claims")
    identity = SupabaseCustomerIdentity()

    with pytest.raises(TypeError, match="verified Supabase customer identity"):
        resolve_supabase_user(db_session, identity)

    assert db_session.scalar(select(func.count()).select_from(User)) == 0


def test_customer_bearer_authenticates_rest_route(client, db_session, monkeypatch):
    token, identity, settings, verifier = _signed_identity()
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    internal_id = response.json()["user_id"]
    assert internal_id != str(identity.subject)
    mapped = db_session.scalar(select(User).where(User.supabase_auth_id == identity.subject))
    assert mapped is not None
    assert mapped.id == internal_id


def test_inactive_customer_is_rejected_on_each_rest_request(client, db_session, monkeypatch):
    token, identity, settings, verifier = _signed_identity()
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.auth_service.get_supabase_customer_token_verifier",
        lambda _settings: verifier,
    )

    first = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert first.status_code == 200
    mapped = db_session.scalar(select(User).where(User.supabase_auth_id == identity.subject))
    assert mapped is not None
    mapped.is_active = False
    db_session.commit()

    disabled = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "ACCOUNT_UNAVAILABLE"


def test_eval_jwt_remains_valid_when_customer_auth_is_enabled(client, db_session, monkeypatch):
    _, _, settings, _ = _signed_identity()
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    user = User(external_id="eval-auth-compat")
    db_session.add(user)
    db_session.commit()
    from app.core.security import create_access_token

    token, _ = create_access_token(user.id, settings=settings)
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["user_id"] == user.id
