"""Market maker: posts quotes for a round, optionally with one planted pricing defect.

Specification: ``docs/game-rules.md`` section 4 and ADR-010 / ADR-012; contract:
``tests/integration/test_game_flow.py`` (``TestMarketMaker``).

* No defect: ``mid = psi D`` exactly (``Economy.prices()``).
* Spread: ``bid = mid - spread/2``, ``ask = mid + spread/2``, exact. Module 1 uses spread 0
  (ADR-012), so ``bid = ask = mid``; the parameter is kept for the tests and later modules.
* Defect (ADR-010): exactly ONE price is shifted so that no strictly positive ``psi`` fits the
  quotes; the shifted quotes are accepted only after the exact core checks confirm a claimable
  arbitrage (``is_arbitrage_free`` is False and ``find_arbitrage`` returns a portfolio that
  ``check_claim`` accepts at the posted prices).
* Override: scripted mid prices posted verbatim (host console, W6 demo).

All randomness comes from the game's seeded ``numpy.random.Generator``; all prices are exact
``Fraction`` values. The defect search is bounded (no unbounded loops): at most
``N assets x 2 directions x LADDER_STEPS`` candidate quotes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from marketlab_core.arbitrage import check_claim, find_arbitrage, is_arbitrage_free
from marketlab_core.economy import Economy, to_fraction, to_vector

__all__ = ["LADDER_BASE", "LADDER_STEPS", "DefectError", "Quotes", "post_quotes"]

# game-rules.md 4.2: shifts of +/- 0.005 * 2^k for k = 0..8 (largest 1.28).
LADDER_BASE = Fraction(5, 1000)
LADDER_STEPS = 9

Vector = tuple[Fraction, ...]


class DefectError(ValueError):
    """No single-price shift on the ladder creates a claimable arbitrage for this economy."""


@dataclass(frozen=True)
class Quotes:
    """Posted quotes, one entry per traded asset (exact Fractions).

    Attributes:
        bid: price at which the market maker buys (players sell).
        ask: price at which the market maker sells (players buy).
        mid: ``(bid + ask) / 2``; claims are judged at these posted prices (ADR-012).
        defect_asset: index of the single shifted asset, or ``None`` (no defect, or override).
            Server-internal: never sent to players.
    """

    bid: Vector
    ask: Vector
    mid: Vector
    defect_asset: int | None


def _is_arrow_market(economy: Economy) -> bool:
    """True when the traded assets are exactly the Arrow securities (``D`` is the identity)."""
    if economy.n_assets != economy.n_states:
        return False
    return all(
        economy.D[i][j] == (1 if i == j else 0)
        for i in range(economy.n_states)
        for j in range(economy.n_assets)
    )


def _is_claimable_defect(economy: Economy, mid: Vector) -> bool:
    """Exact checks of game-rules.md 4.2 step 2: arbitrage exists and the finder's portfolio is
    accepted by the exact checker at these prices."""
    if is_arbitrage_free(economy.D, mid):
        return False
    theta = find_arbitrage(economy.D, mid)
    return theta is not None and check_claim(economy.D, mid, theta).valid


def _defect_mid(economy: Economy, rng: np.random.Generator) -> tuple[Vector, int]:
    """Mid prices with one planted defect, and the index of the shifted asset.

    RNG use is fixed: exactly two draws (asset, direction) for every defect, in every market, so
    the generator's stream does not depend on which rung succeeds.

    * Arrow securities (game-rules.md 4.2 step 5): the chosen security's price is set to exactly 0
      (raising an Arrow price never creates an arbitrage; a zero price does, book p. 83).
    * Other markets: try ``direction * LADDER_BASE * 2^k`` for ``k = 0..LADDER_STEPS-1`` on the chosen
      asset, then the opposite direction, then the other assets in cyclic order from the chosen
      one; accept the first shift keeping the price ``> 0`` that passes the exact checks.

    Raises:
        DefectError: no candidate on the ladder works (never for the W3 economy).
    """
    n = economy.n_assets
    first_asset = int(rng.integers(0, n))
    first_sign = 1 if int(rng.integers(0, 2)) == 1 else -1
    fair = economy.prices()

    if _is_arrow_market(economy):
        mid = tuple(Fraction(0) if j == first_asset else fair[j] for j in range(n))
        if not _is_claimable_defect(
            economy, mid
        ):  # unreachable: a free Arrow security is an arbitrage
            raise DefectError("a zero Arrow price did not produce a verified arbitrage")
        return mid, first_asset

    for offset in range(n):
        asset = (first_asset + offset) % n
        for sign in (first_sign, -first_sign):
            for k in range(LADDER_STEPS):
                price = fair[asset] + sign * LADDER_BASE * 2**k
                if price <= 0:
                    break  # larger steps in this direction only go further below zero
                mid = tuple(price if j == asset else fair[j] for j in range(n))
                if _is_claimable_defect(economy, mid):
                    return mid, asset
    raise DefectError(
        f"no single-price shift of up to {LADDER_BASE * 2 ** (LADDER_STEPS - 1)} creates a "
        "claimable arbitrage for this economy"
    )


def post_quotes(
    economy: Economy,
    rng: np.random.Generator,
    spread: object = 0,
    defect: bool = False,
    override: Sequence[object] | None = None,
) -> Quotes:
    """Post one round's quotes.

    Args:
        economy: the round's economy (its traded assets and ``psi``).
        rng: the game's seeded generator; consumed only when ``defect`` is True (two draws).
        spread: ``ask - bid`` for every asset, ``>= 0``, exact (Module 1 uses 0, ADR-012).
        defect: plant exactly one pricing defect (game-rules.md 4.2).
        override: scripted mid prices, one per asset, posted verbatim (``defect_asset`` is None).

    Returns:
        :class:`Quotes` with ``bid = mid - spread/2`` and ``ask = mid + spread/2``.

    Raises:
        TypeError: ``economy`` is not an Economy or ``rng`` is not a numpy Generator.
        ValueError: negative spread, override of the wrong length or with bad numbers, or both
            ``defect`` and ``override`` requested.
        DefectError: no defect could be planted (see :func:`_defect_mid`).
    """
    if not isinstance(economy, Economy):
        raise TypeError("economy must be a marketlab_core.economy.Economy")
    if not isinstance(rng, np.random.Generator):
        raise TypeError("rng must be the game's numpy.random.Generator")
    width = to_fraction(spread)
    if width < 0:
        raise ValueError(f"spread must be non-negative, got {width}")
    if defect and override is not None:
        raise ValueError("choose either a planted defect or scripted override quotes, not both")

    defect_asset: int | None = None
    if override is not None:
        mid = to_vector(override)
        if len(mid) != economy.n_assets:
            raise ValueError(
                f"override has {len(mid)} prices but there are {economy.n_assets} assets"
            )
    elif defect:
        mid, defect_asset = _defect_mid(economy, rng)
    else:
        mid = economy.prices()

    half = width / 2
    return Quotes(
        bid=tuple(m - half for m in mid),
        ask=tuple(m + half for m in mid),
        mid=tuple(mid),
        defect_asset=defect_asset,
    )
