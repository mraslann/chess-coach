"""Integration tests for Chess.com sync orchestration (T021, SC-002, SC-003, SC-004, SC-007)."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api import ensure_default_local_user
from app.config import Settings
from app.ingestion.chesscom import (
    ChessComAdapter,
    UpstreamServiceError,
    UserAgentNotConfiguredError,
)
from app.ingestion.sync_service import SyncManager, reconcile_stale_sync_runs
from app.models import ArchiveSyncState, Game, GamePly, LinkedAccount, SyncRun
from tests.fixtures.chesscom_payloads import (
    TEST_DISPLAY_USERNAME,
    TEST_USERNAME,
    make_blitz_increment_loss,
    make_custom_initial_fen_game,
    make_daily_game_with_multiday_clocks,
    make_malformed_pgn_game,
    make_rapid_win_with_clocks,
    make_unmatched_username_game,
    make_variant_game,
)


def _create_linked_account(db: Session) -> LinkedAccount:
    user = ensure_default_local_user(db)
    account = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username=TEST_USERNAME,
        display_username=TEST_DISPLAY_USERNAME,
        platform_profile_url=f"https://www.chess.com/member/{TEST_DISPLAY_USERNAME}",
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


async def _noop_sleep(_seconds: float) -> None:
    return None


@pytest.mark.asyncio
async def test_initial_sync_newest_to_oldest_dedup_variants_and_isolation(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)

    requested_urls: list[str] = []
    seen_user_agents: list[str] = []

    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_oct = f"{base}/2025/10"
    archive_nov = f"{base}/2025/11"
    archive_dec = f"{base}/2025/12"

    dup_game = make_rapid_win_with_clocks(uuid="uuid-dup-in-batch")

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        seen_user_agents.append(request.headers.get("User-Agent", ""))
        url = str(request.url)
        if url.endswith("/games/archives"):
            # Intentionally returned oldest-to-newest by Chess.com API
            return httpx.Response(200, json={"archives": [archive_oct, archive_nov, archive_dec]})
        if url == archive_dec:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-dec-1"', "Last-Modified": "Mon, 01 Dec 2025 15:00:00 GMT"},
                json={
                    "games": [
                        dup_game,
                        dup_game,  # in-batch duplicate!
                        make_variant_game(rules="chess960", uuid="uuid-var-1"),
                        make_malformed_pgn_game(uuid="uuid-bad-1"),
                        make_unmatched_username_game(),
                    ]
                },
            )
        if url == archive_nov:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-nov-1"'},
                json={"games": [make_blitz_increment_loss(), make_custom_initial_fen_game()]},
            )
        if url == archive_oct:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-oct-1"'},
                json={"games": [make_daily_game_with_multiday_clocks()]},
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    fixed_now = datetime(2025, 12, 2, 12, 0, 0, tzinfo=UTC)

    sync_manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings, transport=transport, sleep_fn=_noop_sleep
        ),
        now_fn=lambda: fixed_now,
    )

    with session_factory() as db:
        run, already_running = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="incremental"
        )
        assert already_running is False
    await sync_manager.wait_for_account(account.id)

    # Verify strict newest-to-oldest order after archive index
    assert requested_urls == [
        f"{base}/archives",
        archive_dec,
        archive_nov,
        archive_oct,
    ]
    assert all(ua == valid_settings.chesscom_user_agent for ua in seen_user_agents)

    with session_factory() as db:
        final_run = db.get(SyncRun, run.id)
        assert final_run is not None
        assert final_run.status == "completed"
        assert final_run.archives_total == 3
        assert final_run.archives_processed == 3
        assert final_run.archives_unchanged == 0
        assert final_run.games_imported == 4
        assert final_run.games_skipped_duplicate == 1
        assert final_run.games_skipped_variant == 1
        assert final_run.games_failed == 2
        assert final_run.error_message is None

        stored_games = db.scalar(select(func.count(Game.id)))
        stored_plies = db.scalar(select(func.count(GamePly.id)))
        assert stored_games == 4
        assert stored_plies is not None and stored_plies > 0

        # In-batch duplicate in archive_dec must not inflate ArchiveSyncState.games_count
        dec_state = db.scalar(
            select(ArchiveSyncState).where(ArchiveSyncState.archive_url == archive_dec)
        )
        assert dec_state is not None
        assert dec_state.games_count == 1

        refreshed_acc = db.get(LinkedAccount, account.id)
        assert refreshed_acc is not None
        assert refreshed_acc.last_synced_at == fixed_now


@pytest.mark.asyncio
async def test_incremental_skips_closed_months_and_uses_conditional_304_and_full_refresh(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)

    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_aug = f"{base}/2025/08"  # closed
    archive_sep = f"{base}/2025/09"  # closed
    archive_oct = f"{base}/2025/10"  # closed (prev month is Nov when now=Dec 2025)
    archive_nov = f"{base}/2025/11"  # rollover window (prev UTC month)
    archive_dec = f"{base}/2025/12"  # rollover window (current UTC month)
    all_archives = [archive_aug, archive_sep, archive_oct, archive_nov, archive_dec]

    requests_log: list[tuple[str, str | None]] = []
    new_game_added = False

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if_none_match = request.headers.get("If-None-Match")
        requests_log.append((url, if_none_match))

        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": all_archives})

        if url == archive_dec:
            etag = '"etag-dec-v2"' if new_game_added else '"etag-dec-v1"'
            if if_none_match == etag:
                return httpx.Response(304, headers={"ETag": etag})
            games = [make_rapid_win_with_clocks(uuid="dec-g1")]
            if new_game_added:
                games.append(make_rapid_win_with_clocks(uuid="dec-g2", end_time=1764699999))
            return httpx.Response(200, headers={"ETag": etag}, json={"games": games})

        etag_map = {
            archive_nov: '"etag-nov-v1"',
            archive_oct: '"etag-oct-v1"',
            archive_sep: '"etag-sep-v1"',
            archive_aug: '"etag-aug-v1"',
        }
        expected_etag = etag_map[url]
        if if_none_match == expected_etag:
            return httpx.Response(304, headers={"ETag": expected_etag})

        return httpx.Response(
            200,
            headers={"ETag": expected_etag},
            json={"games": [make_rapid_win_with_clocks(uuid=f"uuid-{url[-7:]}")]},
        )

    fixed_now = datetime(2025, 12, 5, 10, 0, 0, tzinfo=UTC)
    transport = httpx.MockTransport(handler)
    sync_manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings, transport=transport, sleep_fn=_noop_sleep
        ),
        now_fn=lambda: fixed_now,
    )

    # 1) Initial sync fetches all 5 archives
    with session_factory() as db:
        run1, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="incremental"
        )
    await sync_manager.wait_for_account(account.id)
    assert len(requests_log) == 6  # index + 5 archives

    # 2) Routine incremental re-sync with no new games:
    # MUST skip Aug/Sep/Oct with ZERO HTTP calls, and validate Nov/Dec via If-None-Match -> 304!
    requests_log.clear()
    with session_factory() as db:
        run2, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="incremental"
        )
    await sync_manager.wait_for_account(account.id)

    assert requests_log == [
        (f"{base}/archives", None),
        (archive_dec, '"etag-dec-v1"'),
        (archive_nov, '"etag-nov-v1"'),
    ]
    with session_factory() as db:
        r2 = db.get(SyncRun, run2.id)
        assert r2 is not None
        assert r2.status == "completed"
        assert r2.archives_total == 5
        assert r2.archives_processed == 0
        assert r2.archives_unchanged == 5
        assert r2.games_imported == 0
        assert db.scalar(select(func.count(Game.id))) == 5

    # 3) New game arrives in Dec -> only Dec returns 200, dec-g1 deduplicated, dec-g2 imported
    requests_log.clear()
    new_game_added = True
    with session_factory() as db:
        run3, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="incremental"
        )
    await sync_manager.wait_for_account(account.id)

    assert [u for u, _ in requests_log] == [f"{base}/archives", archive_dec, archive_nov]
    with session_factory() as db:
        r3 = db.get(SyncRun, run3.id)
        assert r3 is not None
        assert r3.status == "completed"
        assert r3.archives_processed == 1
        assert r3.archives_unchanged == 4
        assert r3.games_imported == 1
        assert r3.games_skipped_duplicate == 1
        assert db.scalar(select(func.count(Game.id))) == 6

    # 4) Explicit Full Refresh checks ALL 5 archives with stored conditional ETags -> all 304
    requests_log.clear()
    with session_factory() as db:
        run4, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="full"
        )
    await sync_manager.wait_for_account(account.id)

    assert requests_log == [
        (f"{base}/archives", None),
        (archive_dec, '"etag-dec-v2"'),
        (archive_nov, '"etag-nov-v1"'),
        (archive_oct, '"etag-oct-v1"'),
        (archive_sep, '"etag-sep-v1"'),
        (archive_aug, '"etag-aug-v1"'),
    ]
    with session_factory() as db:
        r4 = db.get(SyncRun, run4.id)
        assert r4 is not None
        assert r4.status == "completed"
        assert r4.archives_processed == 0
        assert r4.archives_unchanged == 5
        assert db.scalar(select(func.count(Game.id))) == 6


@pytest.mark.asyncio
async def test_429_backoff_partial_preservation_and_clean_resume(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)

    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_oct = f"{base}/2025/10"
    archive_dec = f"{base}/2025/12"

    sleep_calls: list[float] = []
    fail_oct_with_429 = True

    async def record_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": [archive_oct, archive_dec]})
        if url == archive_dec:
            if request.headers.get("If-None-Match") == '"etag-dec"':
                return httpx.Response(304, headers={"ETag": '"etag-dec"'})
            return httpx.Response(
                200,
                headers={"ETag": '"etag-dec"'},
                json={"games": [make_rapid_win_with_clocks(uuid="dec-saved")]},
            )
        if url == archive_oct:
            if fail_oct_with_429:
                return httpx.Response(429, headers={"Retry-After": "3"})
            return httpx.Response(
                200,
                headers={"ETag": '"etag-oct"'},
                json={"games": [make_blitz_increment_loss(uuid="oct-resumed")]},
            )
        return httpx.Response(404)

    fixed_now = datetime(2025, 12, 5, 10, 0, 0, tzinfo=UTC)
    transport = httpx.MockTransport(handler)
    sync_manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings, transport=transport, sleep_fn=record_sleep
        ),
        now_fn=lambda: fixed_now,
    )

    # First run: Dec succeeds and commits, Oct exhausts 429 retries -> status == "partial"
    with session_factory() as db:
        run1, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="incremental"
        )
    await sync_manager.wait_for_account(account.id)

    assert sleep_calls == [3.0, 3.0]  # max_retries=2 in valid_settings, honoring Retry-After=3
    with session_factory() as db:
        r1 = db.get(SyncRun, run1.id)
        assert r1 is not None
        assert r1.status == "partial"
        assert r1.archives_processed == 1
        assert r1.games_imported == 1
        assert r1.error_message is not None and "429" in r1.error_message
        assert db.scalar(select(func.count(Game.id))) == 1
        assert db.scalar(select(func.count(ArchiveSyncState.id))) == 1

    # Resume after rate limit clears: Dec returns 304, Oct imports cleanly, zero duplicates
    fail_oct_with_429 = False
    with session_factory() as db:
        run2, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id, mode="incremental"
        )
    await sync_manager.wait_for_account(account.id)

    with session_factory() as db:
        r2 = db.get(SyncRun, run2.id)
        assert r2 is not None
        assert r2.status == "completed"
        assert r2.archives_unchanged == 1
        assert r2.archives_processed == 1
        assert r2.games_imported == 1
        assert r2.games_skipped_duplicate == 0
        assert db.scalar(select(func.count(Game.id))) == 2


@pytest.mark.asyncio
async def test_single_flight_and_stale_run_recovery(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)
        # Seed a stale running SyncRun with 2 processed archives and a stale queued run with 0
        stale_partial = SyncRun(
            user_id=account.user_id,
            linked_account_id=account.id,
            mode="incremental",
            status="running",
            archives_total=5,
            archives_processed=2,
        )
        db.add(stale_partial)
        db.commit()
        db.refresh(stale_partial)

        # While active in DB, start_sync MUST return existing run with already_running=True
        sync_manager = SyncManager(
            session_factory=session_factory,
            adapter_factory=lambda: ChessComAdapter(valid_settings),
        )
        returned_run, already_running = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id
        )
        assert already_running is True
        assert returned_run.id == stale_partial.id

        # Startup reconciliation recovers stale run to 'partial' (archives_processed > 0)
        reconciled = reconcile_stale_sync_runs(db)
        assert reconciled == 1
        db.refresh(stale_partial)
        assert stale_partial.status == "partial"
        assert stale_partial.finished_at is not None
        assert stale_partial.error_message is not None

        # A stale queued run with 0 archives_processed transitions to 'failed'
        stale_failed = SyncRun(
            user_id=account.user_id,
            linked_account_id=account.id,
            mode="incremental",
            status="queued",
            archives_processed=0,
        )
        db.add(stale_failed)
        db.commit()
        assert reconcile_stale_sync_runs(db) == 1
        db.refresh(stale_failed)
        assert stale_failed.status == "failed"


@pytest.mark.asyncio
async def test_adapter_enforces_user_agent_and_serial_pacing(
    placeholder_settings: Settings,
    valid_settings: Settings,
) -> None:
    network_called = False

    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        nonlocal network_called
        network_called = True
        return httpx.Response(200, json={})

    blocked_adapter = ChessComAdapter(
        placeholder_settings,
        transport=httpx.MockTransport(fail_if_called),
    )
    with pytest.raises(UserAgentNotConfiguredError):
        await blocked_adapter.validate_player("aliceplayer")
    assert network_called is False

    # Verify serial pacing invokes sleep_fn when elapsed < min_request_interval_sec
    paced_settings = valid_settings.model_copy(update={"chesscom_min_request_interval_sec": 1.05})
    slept: list[float] = []
    clock = [10.0]

    async def fake_sleep(delay: float) -> None:
        slept.append(round(delay, 3))
        clock[0] += delay

    def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"archives": []})

    paced_adapter = ChessComAdapter(
        paced_settings,
        transport=httpx.MockTransport(ok_handler),
        sleep_fn=fake_sleep,
        monotonic_fn=lambda: clock[0],
    )
    await paced_adapter.list_archives("aliceplayer")
    clock[0] += 0.25  # only 0.25s elapsed
    await paced_adapter.list_archives("aliceplayer")
    assert slept == [0.8]


@pytest.mark.asyncio
async def test_utc_year_boundary_rollover_checks_december_and_skips_november(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)

    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_nov = f"{base}/2025/11"  # closed when now is 2026-01-02
    archive_dec = f"{base}/2025/12"  # previous UTC month -> MUST be checked
    archive_jan = f"{base}/2026/01"  # current UTC month -> MUST be checked
    all_archives = [archive_nov, archive_dec, archive_jan]

    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": all_archives})
        etag = f'"etag-{url[-7:]}"'
        if request.headers.get("If-None-Match") == etag:
            return httpx.Response(304, headers={"ETag": etag})
        return httpx.Response(
            200,
            headers={"ETag": etag},
            json={"games": [make_rapid_win_with_clocks(uuid=f"yr-{url[-7:]}")]},
        )

    jan_2_2026 = datetime(2026, 1, 2, 0, 5, 0, tzinfo=UTC)
    transport = httpx.MockTransport(handler)
    sync_manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings, transport=transport, sleep_fn=_noop_sleep
        ),
        now_fn=lambda: jan_2_2026,
    )

    # Initial sync imports all 3 archives
    with session_factory() as db:
        sync_manager.start_sync(db, user_id=account.user_id, linked_account_id=account.id)
    await sync_manager.wait_for_account(account.id)

    # Incremental sync on 2026-01-02 checks 2026/01 and 2025/12, skips 2025/11
    requested.clear()
    with session_factory() as db:
        run2, _ = sync_manager.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id
        )
    await sync_manager.wait_for_account(account.id)

    assert requested == [f"{base}/archives", archive_jan, archive_dec]
    with session_factory() as db:
        r2 = db.get(SyncRun, run2.id)
        assert r2 is not None
        assert r2.status == "completed"
        assert r2.archives_unchanged == 3
        assert r2.archives_processed == 0


@pytest.mark.asyncio
async def test_429_without_retry_after_5xx_and_network_error_partial_preservation(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)

    base = "https://api.chess.com/pub/player/aliceplayer/games"
    archive_oct = f"{base}/2025/10"
    archive_dec = f"{base}/2025/12"
    fixed_now = datetime(2025, 12, 5, 10, 0, 0, tzinfo=UTC)

    # 1) 429 WITHOUT Retry-After -> exponential backoff [1.0, 2.0] and partial preservation
    sleep_calls: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    def handler_429(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": [archive_oct, archive_dec]})
        if url == archive_dec:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-dec"'},
                json={"games": [make_rapid_win_with_clocks(uuid="partial-dec-1")]},
            )
        return httpx.Response(429)  # No Retry-After header

    manager_429 = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings,
            transport=httpx.MockTransport(handler_429),
            sleep_fn=record_sleep,
            base_backoff_sec=1.0,
        ),
        now_fn=lambda: fixed_now,
    )
    with session_factory() as db:
        run_429, _ = manager_429.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id
        )
    await manager_429.wait_for_account(account.id)
    assert sleep_calls == [1.0, 2.0]
    with session_factory() as db:
        r_429 = db.get(SyncRun, run_429.id)
        assert r_429 is not None
        assert r_429.status == "partial"
        assert r_429.archives_processed == 1
        assert r_429.games_imported == 1

    # 2) Persistent 503 on second archive -> partial preservation
    archive_nov = f"{base}/2025/11"

    def handler_5xx(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": [archive_oct, archive_nov]})
        if url == archive_nov:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-nov"'},
                json={"games": [make_blitz_increment_loss(uuid="partial-nov-1")]},
            )
        return httpx.Response(503)

    manager_5xx = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings,
            transport=httpx.MockTransport(handler_5xx),
            sleep_fn=_noop_sleep,
        ),
        now_fn=lambda: fixed_now,
    )
    with session_factory() as db:
        run_5xx, _ = manager_5xx.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id
        )
    await manager_5xx.wait_for_account(account.id)
    with session_factory() as db:
        r_5xx = db.get(SyncRun, run_5xx.id)
        assert r_5xx is not None
        assert r_5xx.status == "partial"
        assert r_5xx.archives_processed == 1
        assert r_5xx.error_message is not None and "503" in r_5xx.error_message

    # 3) Network httpx.RequestError on second archive -> partial preservation
    archive_sep = f"{base}/2025/09"

    def handler_net_err(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": [archive_sep, archive_oct]})
        if url == archive_oct:
            return httpx.Response(
                200,
                headers={"ETag": '"etag-oct"'},
                json={"games": [make_daily_game_with_multiday_clocks()]},
            )
        raise httpx.ConnectError("Connection reset by peer", request=request)

    manager_net = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings,
            transport=httpx.MockTransport(handler_net_err),
            sleep_fn=_noop_sleep,
        ),
        now_fn=lambda: fixed_now,
    )
    with session_factory() as db:
        run_net, _ = manager_net.start_sync(
            db, user_id=account.user_id, linked_account_id=account.id
        )
    await manager_net.wait_for_account(account.id)
    with session_factory() as db:
        r_net = db.get(SyncRun, run_net.id)
        assert r_net is not None
        assert r_net.status == "partial"
        assert r_net.archives_processed == 1
        assert r_net.error_message is not None and "Network error" in r_net.error_message
        assert db.scalar(select(func.count(Game.id))) == 3


@pytest.mark.asyncio
async def test_zero_game_account_completes_cleanly(
    session_factory: sessionmaker[Session],
    valid_settings: Settings,
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"archives": []})

    fixed_now = datetime(2025, 12, 5, 10, 0, 0, tzinfo=UTC)
    sync_manager = SyncManager(
        session_factory=session_factory,
        adapter_factory=lambda: ChessComAdapter(
            valid_settings,
            transport=httpx.MockTransport(handler),
            sleep_fn=_noop_sleep,
        ),
        now_fn=lambda: fixed_now,
    )
    with session_factory() as db:
        run, _ = sync_manager.start_sync(db, user_id=account.user_id, linked_account_id=account.id)
    await sync_manager.wait_for_account(account.id)

    with session_factory() as db:
        final_run = db.get(SyncRun, run.id)
        assert final_run is not None
        assert final_run.status == "completed"
        assert final_run.archives_total == 0
        assert final_run.archives_processed == 0
        assert final_run.games_imported == 0
        assert final_run.error_message is None
        assert db.scalar(select(func.count(Game.id))) == 0


@pytest.mark.asyncio
async def test_adapter_non_json_upstream_raises_upstream_service_error_and_reuses_client(
    valid_settings: Settings,
) -> None:
    def html_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>Bad Gateway</body></html>")

    adapter = ChessComAdapter(
        valid_settings,
        transport=httpx.MockTransport(html_handler),
        sleep_fn=_noop_sleep,
    )
    async with adapter:
        first_client = adapter._client
        assert first_client is not None
        with pytest.raises(UpstreamServiceError, match="Invalid JSON"):
            await adapter.validate_player("aliceplayer")
        with pytest.raises(UpstreamServiceError, match="Invalid JSON"):
            await adapter.list_archives("aliceplayer")
        with pytest.raises(UpstreamServiceError, match="Invalid JSON"):
            await adapter.fetch_archive("https://api.chess.com/pub/player/aliceplayer/games/2025/12")
        assert adapter._client is first_client
    assert adapter._client is None


def test_db_partial_unique_index_enforces_single_active_sync_run(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        account = _create_linked_account(db)
        run1 = SyncRun(
            user_id=account.user_id,
            linked_account_id=account.id,
            mode="incremental",
            status="queued",
        )
        db.add(run1)
        db.commit()

        run2 = SyncRun(
            user_id=account.user_id,
            linked_account_id=account.id,
            mode="incremental",
            status="running",
        )
        db.add(run2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Once the first run finishes, a new active run is allowed
        run1_loaded = db.get(SyncRun, run1.id)
        assert run1_loaded is not None
        run1_loaded.status = "completed"
        db.commit()

        run3 = SyncRun(
            user_id=account.user_id,
            linked_account_id=account.id,
            mode="incremental",
            status="queued",
        )
        db.add(run3)
        db.commit()
        assert run3.id is not None
