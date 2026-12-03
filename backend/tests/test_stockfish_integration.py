"""Pluggable UCI engine integration tests (subprocess UCI stub + real Stockfish 17.1)."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import chess
import pytest

from app.engine.health import resolve_stockfish_path
from app.engine.uci_analyzer import UCIEngineAnalyzer

STOCKFISH_BIN = resolve_stockfish_path()


def _create_uci_stub_script(tmp_path: Path, log_file: Path) -> Path:
    """Create a tiny real UCI-protocol executable in Python to verify SimpleEngine plumbing."""
    script = tmp_path / "fake_uci_engine.py"
    script.write_text(
        f"""#!{sys.executable}
import sys
import chess

log_path = {str(log_file)!r}
board = chess.Board()
multipv_setting = 1

def log(line: str) -> None:
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(line + "\\n")

for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    log(line)
    if line == "uci":
        print("id name FakeUCI 1.0")
        print("id author Test")
        print("option name Threads type spin default 1 min 1 max 32")
        print("option name Hash type spin default 16 min 1 max 1024")
        print("option name MultiPV type spin default 1 min 1 max 5")
        print("uciok", flush=True)
    elif line == "isready":
        print("readyok", flush=True)
    elif line.startswith("setoption name MultiPV value "):
        multipv_setting = int(line.split()[-1])
    elif line.startswith("position "):
        tokens = line.split()
        if "startpos" in tokens:
            board = chess.Board()
            idx = tokens.index("startpos") + 1
        elif "fen" in tokens:
            fidx = tokens.index("fen") + 1
            moves_idx = tokens.index("moves") if "moves" in tokens else len(tokens)
            fen = " ".join(tokens[fidx:moves_idx])
            board = chess.Board(fen)
            idx = moves_idx
        else:
            idx = len(tokens)
        if idx < len(tokens) and tokens[idx] == "moves":
            for uci_move in tokens[idx + 1 :]:
                board.push_uci(uci_move)
    elif line.startswith("go "):
        # Emit a 10-ply PV so we can assert truncation to <= 8 plies
        legal = list(board.legal_moves)
        pvs = []
        for rank_idx, first_move in enumerate(legal[:multipv_setting], start=1):
            b = board.copy(stack=False)
            seq = [first_move.uci()]
            b.push(first_move)
            for _ in range(9):
                nxt = next(iter(b.legal_moves), None)
                if nxt is None:
                    break
                seq.append(nxt.uci())
                b.push(nxt)
            cp = 45 - (rank_idx - 1) * 20
            pvs.append((rank_idx, cp, seq))
        for rank_idx, cp, seq in pvs:
            print(
                f"info depth 12 multipv {{rank_idx}} score cp {{cp}} pv {{' '.join(seq)}}",
                flush=True,
            )
        best = legal[0].uci() if legal else "0000"
        print(f"bestmove {{best}}", flush=True)
    elif line == "quit":
        break
""",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_uci_analyzer_sends_cumulative_move_history_config_and_truncates_pv(
    tmp_path: Path,
) -> None:
    log_file = tmp_path / "uci.log"
    stub = _create_uci_stub_script(tmp_path, log_file)

    analyzer = UCIEngineAnalyzer(
        binary_path=str(stub),
        threads=2,
        hash_mb=64,
        max_pv_plies=8,
    )
    try:
        board = chess.Board()
        board.push_uci("e2e4")
        board.push_uci("e7e5")
        board.push_uci("g1f3")

        ev = analyzer.evaluate_position(board, depth=12, multipv=3, timeout_sec=5.0)
        assert analyzer.engine_name == "FakeUCI 1.0"
        assert ev.is_terminal is False
        assert len(ev.top_pvs) == 3
        # Each PV SAN line MUST be capped to <= 8 plies even though engine returned 10
        assert all(1 <= len(pv.san_line) <= 8 for pv in ev.top_pvs)
        assert ev.top_pvs[0].rank == 1
        # Black to move: engine's +45 cp (side-to-move) -> White-perspective -45 cp!
        assert ev.eval_cp == -45
        assert ev.eval_mate is None
        assert ev.top_pvs[0].eval_cp == -45
    finally:
        analyzer.close()

    logged = log_file.read_text(encoding="utf-8")
    assert "setoption name Threads value 2" in logged
    assert "setoption name Hash value 64" in logged
    assert "position startpos moves e2e4 e7e5 g1f3" in logged


def test_uci_analyzer_custom_initial_fen_black_to_move(tmp_path: Path) -> None:
    log_file = tmp_path / "uci_fen.log"
    stub = _create_uci_stub_script(tmp_path, log_file)

    custom_fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    board = chess.Board(custom_fen)

    analyzer = UCIEngineAnalyzer(binary_path=str(stub), threads=1, hash_mb=32)
    try:
        ev = analyzer.evaluate_position(board, depth=10, multipv=2, timeout_sec=5.0)
        assert len(ev.top_pvs) == 2
        assert ev.eval_cp == -45
    finally:
        analyzer.close()

    logged = log_file.read_text(encoding="utf-8")
    assert f"position fen {custom_fen}" in logged


@pytest.mark.skipif(
    STOCKFISH_BIN is None or not os.access(STOCKFISH_BIN, os.X_OK),
    reason="Native Stockfish binary not installed on host (runs inside Docker backend image).",
)
def test_real_stockfish_repetition_custom_fen_multipv_and_reproducibility() -> None:
    assert STOCKFISH_BIN is not None
    analyzer = UCIEngineAnalyzer(binary_path=STOCKFISH_BIN, threads=1, hash_mb=64)
    try:
        # 1. Cumulative move history threefold-repetition recognition:
        # White is down a full Queen, but playing g1f3 immediately creates a 3-fold repetition draw!
        root_fen = "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNB1KB1R b KQkq - 0 1"
        rep_board = chess.Board(root_fen)
        for uci in ["g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1", "f6g8"]:
            rep_board.push_uci(uci)
        ev_with_history = analyzer.evaluate_position(
            rep_board, depth=10, multipv=3, timeout_sec=8.0
        )
        assert len(ev_with_history.top_pvs) == 3
        assert all(1 <= len(pv.san_line) <= 8 for pv in ev_with_history.top_pvs)
        # Stockfish recognizes g1f3 forces immediate 3-fold draw (0 cp) instead of losing (-800 cp)
        assert ev_with_history.eval_cp is not None
        assert abs(ev_with_history.eval_cp) <= 20

        # Compare against isolated FEN (without move history) -> White is losing badly
        isolated_board = chess.Board(rep_board.fen())
        ev_isolated = analyzer.evaluate_position(
            isolated_board, depth=10, multipv=1, timeout_sec=8.0
        )
        assert ev_isolated.eval_cp is not None
        assert ev_isolated.eval_cp < -500

        # 2. Custom initial_fen with Black to move
        custom_fen = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"
        custom_board = chess.Board(custom_fen)
        ev_custom = analyzer.evaluate_position(custom_board, depth=10, multipv=3, timeout_sec=8.0)
        assert len(ev_custom.top_pvs) == 3
        assert all(1 <= len(pv.san_line) <= 8 for pv in ev_custom.top_pvs)

        # 3. Bit-for-bit fixed-depth reproducibility at Threads=1 (fresh game token -> ucinewgame)
        repro_board = chess.Board()
        repro_board.push_uci("e2e4")
        repro_board.push_uci("c7c5")
        ev1 = analyzer.evaluate_position(
            repro_board, depth=10, multipv=3, timeout_sec=8.0, game=object()
        )
    finally:
        analyzer.close()

    analyzer2 = UCIEngineAnalyzer(binary_path=STOCKFISH_BIN, threads=1, hash_mb=64)
    try:
        ev2 = analyzer2.evaluate_position(
            repro_board, depth=10, multipv=3, timeout_sec=8.0, game=object()
        )
    finally:
        analyzer2.close()

    assert ev1 == ev2


def test_uci_analyzer_reaps_subprocess_if_configure_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """B3: Ensure SimpleEngine subprocess is cleanly quit/closed when configure() raises."""
    import chess.engine

    from app.engine.uci_analyzer import EngineAnalysisError

    closed = {"quit": 0, "close": 0}

    class BrokenConfigureEngine:
        options = {"Threads": object(), "Hash": object()}
        id = {"name": "BrokenEngine"}

        def configure(self, _options: dict[str, object]) -> None:
            raise chess.engine.EngineError("Unsupported option value")

        def quit(self) -> None:
            closed["quit"] += 1

        def close(self) -> None:
            closed["close"] += 1

    monkeypatch.setattr(
        "app.engine.uci_analyzer.resolve_stockfish_path", lambda _p: "/fake/uci-engine"
    )
    monkeypatch.setattr(
        "app.engine.uci_analyzer.chess.engine.SimpleEngine.popen_uci",
        lambda _path, timeout=10.0: BrokenConfigureEngine(),
    )

    analyzer = UCIEngineAnalyzer(binary_path="/fake/uci-engine", threads=2, hash_mb=128)
    with pytest.raises(EngineAnalysisError, match="Failed to launch UCI engine"):
        analyzer.evaluate_position(chess.Board(), depth=6, multipv=1, timeout_sec=5.0)

    assert closed["quit"] == 1
    assert analyzer._engine is None
