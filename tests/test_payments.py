import json
import os
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from sqlalchemy import text

from uth_core.api.v1.dependencies import active_user
from uth_core.bootstrap.app import create_app
from uth_core.integrations.payos import REDIRECT, PayOSGateway
from uth_core.modules.payments import CHECK, MAX_CHECKS, PaymentError

pytestmark = pytest.mark.asyncio
db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
PATH = "/v1/donations"
HEAD = {"Authorization": "Bearer first", "X-End-User-Id": "00123"}
URL = "https://pay.example/checkout"


class Merchant:
    gateway: PayOSGateway

    def __init__(self):
        self.calls = []
        self.status = "PENDING"
        self.wrong_amount = False
        self.invalid_signature = False
        self.timeout = False
        self.amount = 0

    def handle(self, request):
        self.calls.append(request)
        assert request.url.host == "api-merchant.payos.vn"
        assert request.headers["x-api-key"] == "test-api-key"
        assert request.headers["x-client-id"] == "test-client"
        if self.timeout:
            raise httpx.ReadTimeout("sensitive details")
        if request.method == "POST":
            body = json.loads(request.content)
            assert request.url.path == "/v2/payment-requests" and body["signature"]
            assert body["cancelUrl"] == body["returnUrl"] == REDIRECT
            self.amount = body["amount"]
            data = dict(
                orderCode=body["orderCode"],
                amount=self.amount,
                bin="123",
                accountNumber="123",
                accountName="merchant",
                description=body["description"],
                currency="VND",
                paymentLinkId="example",
                status="PENDING",
                checkoutUrl=URL,
                qrCode="example",
            )
        else:
            assert request.method == "GET"
            data = dict(
                id="example",
                orderCode=int(request.url.path.rsplit("/", 1)[1]),
                amount=self.amount + int(self.wrong_amount),
                amountPaid=self.amount if self.status == "PAID" else 0,
                amountRemaining=0,
                status=self.status,
                transactions=[],
                createdAt="2026-01-01T00:00:00Z",
            )
        signature = self.gateway.sdk.crypto.create_signature_from_object(data, "test-checksum")
        return httpx.Response(
            200,
            json=dict(
                code="00", data=data, signature="invalid" if self.invalid_signature else signature
            ),
        )


@pytest_asyncio.fixture
async def merchant():
    remote = Merchant()
    async with httpx.AsyncClient(transport=httpx.MockTransport(remote.handle)) as http:
        remote.gateway = PayOSGateway(http, "test-client", "test-api-key", "test-checksum")
        yield remote


async def test_signed_sdk_requests_and_no_create_retry(merchant):
    assert await merchant.gateway.create(123, 2000, "description", 123456789) == URL
    assert await merchant.gateway.status(123, 2000) == "PENDING"
    merchant.wrong_amount = True
    with pytest.raises(PaymentError, match="PAYOS_ORDER_MISMATCH"):
        await merchant.gateway.status(123, 2000)
    merchant.invalid_signature = True
    with pytest.raises(PaymentError, match="PAYOS_CREATE_FAILED"):
        await merchant.gateway.create(123, 2000, "description", 123456789)
    merchant.timeout = True
    with pytest.raises(PaymentError, match="PAYOS_CREATE_TIMEOUT"):
        await merchant.gateway.create(123, 2000, "description", 123456789)
    assert len(merchant.calls) == 5


async def test_disabled_and_validation(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")
    monkeypatch.setenv("CLIENT_TOKENS", '{"local":"first"}')
    monkeypatch.setenv("PAYOS_CHECKSUM_KEY", "")
    app = create_app()

    async def user_id():
        return 1

    app.dependency_overrides[active_user] = user_id
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api,
    ):
        assert (await api.post(PATH, json={"amount": 2000})).status_code == 401
        api.headers.update(HEAD)
        for value in [0, -1, 1999, "50000", True, 3000.5]:
            assert (await api.post(PATH, json=dict(amount=value))).status_code == 422
        assert (await api.post(PATH, json=dict(amount=2000, user="other"))).status_code == 422
        disabled = await api.post(PATH, json=dict(amount=2000))
        assert disabled.status_code == 503
        assert disabled.json()["code"] == "PAYOS_NOT_CONFIGURED"
        assert CHECK not in app.state.jobs.handlers


@pytest_asyncio.fixture
async def api(monkeypatch, merchant):
    client = uuid4().hex
    monkeypatch.setenv("CLIENT_TOKENS", json.dumps({client: "first"}))
    monkeypatch.setenv("ADMIN_IDS", json.dumps({client: ["00123", "admin"], "other": ["outsider"]}))
    for name in ("CLIENT_ID", "API_KEY", "CHECKSUM_KEY"):
        monkeypatch.setenv("PAYOS_" + name, "dummy")
    app = create_app()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", headers=HEAD
        ) as api,
    ):
        state = app.state
        state.payments.gateway = merchant.gateway
        try:
            yield state, api, client
        finally:
            async with state.engine.begin() as conn:
                await conn.execute(text("DELETE FROM users WHERE client_id=:c"), dict(c=client))
                await conn.execute(
                    text("DELETE FROM notification_deliveries WHERE client_id=:c"), dict(c=client)
                )


async def notices(state, client):
    async with state.engine.connect() as conn:
        return (
            await conn.execute(
                text(
                    "SELECT * FROM notification_deliveries WHERE client_id=:c ORDER BY recipient_id"
                ),
                dict(c=client),
            )
        ).all()


@db
async def test_paid_recovery_and_idempotence(api, merchant):
    state, http, client = api
    result = await http.post(
        PATH, json=dict(amount=50000), headers={"X-End-User-Username": "@alice"}
    )
    assert result.status_code == 200, result.text
    sent = json.loads(merchant.calls[0].content)
    assert sent["description"] == "alice donate to UTH_calendar"[:25]
    assert sent["orderCode"] == (sent["expiredAt"] - 900) % 100_000_000
    assert result.json()["data"] == dict(
        order_code=str(sent["orderCode"]), amount=50000, payment_url=URL
    )
    assert result.headers["cache-control"] == "no-store"
    (first,) = await state.jobs.store.claim([CHECK], 1, 60)
    merchant.timeout = True
    await state.jobs._execute(first)
    assert not await notices(state, client)
    async with state.engine.begin() as conn:
        pending = (
            await conn.execute(
                text("SELECT *,run_at-now() AS delay FROM background_jobs WHERE id=:id"),
                dict(id=first.id),
            )
        ).one()
        assert pending.status == "PENDING" and 8 < pending.delay.total_seconds() <= 10
        assert pending.max_attempts == 91 and pending.attempts == 1
        await conn.execute(
            text("UPDATE background_jobs SET run_at=now() WHERE id=:id"), dict(id=first.id)
        )
    merchant.timeout = False
    merchant.status = "PAID"
    (second,) = await state.jobs.store.claim([CHECK], 1, 60)
    await state.jobs._execute(first)
    assert not await notices(state, client)
    await state.jobs._execute(second)
    await state.jobs._execute(second)
    delivered = await notices(state, client)
    assert [r.recipient_id for r in delivered] == ["00123", "admin"]
    assert all(
        r.event_type == "payment.confirmed" and r.trace_id == result.json()["meta"]["trace_id"]
        for r in delivered
    )
    assert all(
        r.payload == dict(order_code=str(sent["orderCode"]), amount=50000) for r in delivered
    )
    assert sum(r.method == "POST" for r in merchant.calls) == 1
    assert not await state.jobs.store.claim([CHECK], 1, 60)


@db
@pytest.mark.parametrize("status", ["CANCELLED", "EXPIRED", "PENDING"])
async def test_terminal_without_payment(api, merchant, status):
    state, http, client = api
    assert (await http.post(PATH, json={"amount": 25001})).status_code == 200
    assert (
        json.loads(merchant.calls[0].content)["description"]
        == "User0012 donate to UTH_calendar"[:25]
    )
    merchant.status = status
    if status == "PENDING":
        async with state.engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE background_jobs SET attempts=:n WHERE type=:kind AND payload->>'client'=:c"
                ),
                dict(n=MAX_CHECKS - 1, kind=CHECK, c=client),
            )
    (claim,) = await state.jobs.store.claim([CHECK], 1, 60)
    await state.jobs._execute(claim)
    (closed,) = await notices(state, client)
    assert closed.event_type == "payment.closed" and closed.recipient_id == "00123"
    assert closed.payload["status"] == ("TIMED_OUT" if status == "PENDING" else status)
    assert not await state.jobs.store.claim([CHECK], 1, 60)


@db
async def test_timeout_does_not_recreate(api, merchant, capsys):
    state, http, client = api
    merchant.timeout = True
    response = await http.post(PATH, json=dict(amount=20000))
    assert response.status_code == 504 and response.json()["retryable"] is False
    assert len(merchant.calls) == 1 and not await state.jobs.store.claim([CHECK], 1, 60)
    logs = capsys.readouterr().out + response.text
    assert all(
        secret not in logs for secret in ("test-api-key", "test-checksum", "sensitive details")
    )


@db
async def test_deleted_user_drops_inflight_payment(api, merchant):
    state, http, client = api
    assert (await http.post(PATH, json={"amount": 20000})).status_code == 200
    (job,) = await state.jobs.store.claim([CHECK], 1, 60)
    async with state.engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE id=:uid"), dict(uid=job.user_id))
        await conn.execute(
            text("INSERT INTO users(client_id,external_id) VALUES (:client,'00123')"),
            dict(client=client),
        )
    merchant.status = "PAID"
    await state.jobs._execute(job)
    assert not await notices(state, client)
