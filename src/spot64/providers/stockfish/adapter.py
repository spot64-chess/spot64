"""Per-call UCI engine adapter. Stockfish is the default engine, not a requirement.

``StockfishConfig``/``StockfishAdapter`` are kept as the historical names of
``EngineConfig``/``UciEngineAdapter``; see ``spot64.providers.engine``.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any, Protocol, runtime_checkable

import chess
import chess.engine

from spot64.chess.analysis.models import EngineAnalysis
from spot64.providers.engine.config import EngineConfig, scaled_nodes
from spot64.providers.engine.uci import (
    AnalysisLineLimitError,
    Engine,
    EngineCapabilityError,
    SingleLineEngineError,
    declares,
    is_xboard,
    lines_from_result,
    open_engine,
    require_variant,
    startup_options,
)
from spot64.providers.stockfish.identity import (
    ExecutableSignature,
    analysis_identity,
    engine_identity,
    executable_signature,
)


@runtime_checkable
class EngineAdapter(Protocol):
    """Duck-typed engine-analysis interface shared by the per-call
    ``StockfishAdapter`` and the pool-backed adapter used when the batch pool is enabled.
    ``FastPassOrchestrator``/``FocusedPassOrchestrator``
    depend on this, not on a concrete adapter class."""

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis: ...


@runtime_checkable
class IdentifiedEngineAdapter(EngineAdapter, Protocol):
    async def analysis_identity(self) -> dict[str, Any]: ...


StockfishConfig = EngineConfig


def search_limit(
    nodes: int | None, depth: int | None, time_ms: int | None, *, node_scale: float
) -> chess.engine.Limit:
    """``nodes`` is a Spot64 budget; the engine receives it times ``node_scale``."""
    return chess.engine.Limit(
        nodes=scaled_nodes(nodes, node_scale),
        depth=depth,
        time=time_ms / 1000.0 if time_ms else None,
    )


async def search(
    engine: Engine,
    board: chess.Board,
    limit: chess.engine.Limit,
    multipv: int,
    game: object | None = None,
    *,
    deadline_s: float,
    score_scale: float,
) -> list[dict[str, Any]]:
    """Run one search and return every MultiPV line in stored form.

    python-chess raises ``EngineError`` for ``multipv > 1`` on a UCI engine that
    does not declare ``MultiPV``, and for any ``multipv`` argument over XBoard.
    An XBoard engine therefore gets a single-line search with no ``multipv``
    argument. A request for more lines than either engine can give is a
    capability error; no single-line substitute is ever returned for a
    multi-line request.

    A search without a time limit must finish within ``deadline_s`` seconds;
    otherwise it is stopped and the engine is reported as not honouring its
    node or depth limit.

    A multi-line search keeps lines from one point in the search; see
    ``consistent_lines``.
    """
    require_variant(engine, board)
    if is_xboard(engine):
        if multipv > 1:
            raise SingleLineEngineError(
                f"{multipv} analysis lines need MultiPV, which "
                f"{engine.id.get('name', 'the configured engine')} cannot provide over XBoard"
            )
        single = await bounded(engine, engine.analyse(board, limit, game=game), limit, deadline_s)
        return lines_from_result(single, board.turn, score_scale=score_scale)
    if multipv > 1:
        name = engine.id.get("name", "the configured engine")
        if not declares(engine, "MultiPV"):
            raise SingleLineEngineError(
                f"{multipv} analysis lines need the UCI option MultiPV, "
                f"which {name} does not declare"
            )
        option = engine.options["MultiPV"]
        if option is not None and option.max is not None and multipv > option.max:
            raise AnalysisLineLimitError(name, multipv, option.max)
    if multipv == 1:
        result = await bounded(
            engine, engine.analyse(board, limit, multipv=multipv, game=game), limit, deadline_s
        )
        return lines_from_result(result, board.turn, score_scale=score_scale)
    infos = await bounded(
        engine, consistent_lines(engine, board, limit, multipv, game), limit, deadline_s
    )
    return lines_from_result(infos, board.turn, score_scale=score_scale)


def _first_move_repeats(lines: list[chess.engine.InfoDict]) -> bool:
    firsts = [line["pv"][0] for line in lines if line.get("pv")]
    return len(firsts) != len(set(firsts))


async def consistent_lines(
    engine: Engine,
    board: chess.Board,
    limit: chess.engine.Limit,
    multipv: int,
    game: object | None,
) -> list[chess.engine.InfoDict]:
    """MultiPV lines from one point in the search, with no first move repeated.

    python-chess keeps the latest ``info`` for each line. An engine that reports
    each line as it finishes (Caissa does) can be stopped part-way through an
    iteration, leaving lines from two depths that may start with the same move
    (#420). The lines are merged here exactly as python-chess merges them, and
    a copy is kept whenever no two lines start with the same move. The final
    lines are returned unchanged when they repeat no first move, which is always
    so for an engine that reports every line together, such as Stockfish.
    Otherwise the latest copy with as many lines is returned; failing that, the
    final lines without the ones that repeat an earlier line's first move, ranked
    again.
    """
    # As AnalysisResult: one empty line until the engine reports.
    lines: list[chess.engine.InfoDict] = [{}]
    kept: dict[int, list[chess.engine.InfoDict]] = {}
    with await engine.analysis(board, limit, multipv=multipv, game=game) as analysis:
        async for info in analysis:
            # As AnalysisResult.post: an info without ``multipv`` belongs to line 1.
            index = info.get("multipv", 1)
            while len(lines) < index:
                lines.append({})
            lines[index - 1].update(info)
            if "pv" in info and not _first_move_repeats(lines):
                kept[len(lines)] = [line.copy() for line in lines]
    if not _first_move_repeats(lines):
        return lines
    if len(lines) in kept:
        return kept[len(lines)]
    distinct: list[chess.engine.InfoDict] = []
    seen: set[chess.Move] = set()
    for line in lines:
        if line.get("pv"):
            if line["pv"][0] in seen:
                continue
            seen.add(line["pv"][0])
        if "multipv" in line:
            line = line.copy()
            line["multipv"] = len(distinct) + 1
        distinct.append(line)
    return distinct


async def bounded[T](
    engine: Engine, search: Coroutine[Any, Any, T], limit: chess.engine.Limit, deadline_s: float
) -> T:
    """``search`` under ``deadline_s`` when ``limit`` sets no time of its own."""
    if limit.time is not None:
        return await search
    try:
        return await asyncio.wait_for(search, deadline_s)
    except TimeoutError as error:
        bound = f"{limit.nodes} nodes" if limit.nodes is not None else f"depth {limit.depth}"
        raise EngineCapabilityError(
            f"{engine.id.get('name', 'the configured engine')} did not finish a search limited "
            f"to {bound} within {deadline_s:g} s; Spot64 sizes its searches by node budget, "
            "so the engine must honour go nodes"
        ) from error


class StockfishAdapter:
    def __init__(self, config: EngineConfig):
        self.config = config
        self._identity: dict[str, Any] | None = None
        self._identity_signature: ExecutableSignature | None = None

    async def _start(self) -> Engine:
        engine = await open_engine(self.config)
        try:
            await engine.configure(startup_options(engine, self.config))
        except BaseException:
            await engine.quit()
            raise
        return engine

    def _identify(self, engine: Engine) -> dict[str, Any]:
        return engine_identity(engine, self.config.binary_path)

    def _effective_identity(self) -> dict[str, Any]:
        assert self._identity is not None
        identity = dict(self._identity)
        resources = {"Threads": self.config.threads, "Hash": self.config.hash_size}
        identity["options"] = dict(
            identity["options"],
            **{name: value for name, value in resources.items() if name in identity["options"]},
        )
        return identity

    async def analysis_identity(self) -> dict[str, Any]:
        # Unlike a live pooled process, a per-call adapter has no loaded build
        # between calls. A replaced executable must invalidate its probe.
        signature = executable_signature(self.config.binary_path)
        if self._identity is None or self._identity_signature != signature:
            engine = await self._start()
            try:
                self._identity = analysis_identity(
                    engine,
                    self._identify(engine),
                    self.config.threads,
                    self.config.node_scale,
                    self.config.score_scale,
                )
                self._identity_signature = signature
            finally:
                await engine.quit()
        return self._effective_identity()

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        signature = executable_signature(self.config.binary_path)
        engine = await self._start()
        try:
            self._identity = analysis_identity(
                engine,
                self._identify(engine),
                self.config.threads,
                self.config.node_scale,
                self.config.score_scale,
            )
            self._identity_signature = signature
            limit = search_limit(nodes, depth, time_ms, node_scale=self.config.node_scale)
            board = chess.Board(fen)
            raw_result = await search(
                engine,
                board,
                limit,
                multipv,
                deadline_s=self.config.search_deadline_s,
                score_scale=self.config.score_scale,
            )
            config_dict = dict(
                self._identity, nodes=nodes, depth=depth, time_ms=time_ms, multipv=multipv
            )
            return EngineAnalysis.from_search(
                board,
                config=config_dict,
                raw_result=raw_result,
            )
        finally:
            await engine.quit()


UciEngineAdapter = StockfishAdapter

__all__ = [
    "EngineAdapter",
    "IdentifiedEngineAdapter",
    "StockfishAdapter",
    "StockfishConfig",
    "UciEngineAdapter",
    "search",
    "search_limit",
]
