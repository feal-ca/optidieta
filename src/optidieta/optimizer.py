"""Dieta óptima (coste, peso o número de alimentos) por programación lineal o entera con scipy/HiGHS.

Sin dependencias de interfaz.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from optidieta.nutrients import NUTRIENTS, col, known_col
from optidieta.targets import COSTE, PESO, Constraint, Diet

MIN_GRAMS = 1.0
PENALTY = 1e3
MIP_GAP = 0.01  # el entero se da por bueno a un 1 % del óptimo: exacto tarda varias veces más
MIP_TIME_S = 20.0

Objective = Literal["precio", "peso", "alimentos"]
OBJECTIVES: tuple[Objective, ...] = ("precio", "peso", "alimentos")
N_FOODS = "n_alimentos"  # clave de bloqueo cuando lo que impide la dieta es el máximo de alimentos


@dataclass
class Portion:
    id: str
    nombre: str
    grams: float
    cost: float


@dataclass
class NutrientTotal:
    value: float
    known_fraction: float


@dataclass
class Solution:
    feasible: bool
    cost_day: float
    portions: list[Portion] = field(default_factory=list)
    totals: dict[str, NutrientTotal] = field(default_factory=dict)
    blocking: list[str] = field(default_factory=list)
    unverified_max: list[str] = field(default_factory=list)
    grams_day: float = 0.0


@dataclass
class SolutionDiff:
    cost_delta: float
    added: list[str]
    removed: list[str]
    grams_delta: float = 0.0


def _filter(foods: pd.DataFrame, excluded, diet: str) -> pd.DataFrame:
    df = foods[~foods["id"].astype(str).isin(set(excluded))]
    if diet == "vegana":
        df = df[df["vegano"].astype(bool)]
    elif diet == "vegetariana":
        df = df[df["vegetariano"].astype(bool)]
    return df.reset_index(drop=True)


def _cheapest_format(df: pd.DataFrame, price: np.ndarray) -> tuple[pd.DataFrame, np.ndarray]:
    """Productos que son el mismo alimento (mismo alimento BEDCA o, sin él, mismo nombre) cuentan como uno solo:
    se queda el más barato. Si no, el LP reparte gramos entre formatos para saltarse el máximo por alimento.
    """
    if df.empty or "nombre" not in df:
        return df, price
    name = df["nombre"].astype(str).str.lower().str.split().str.join(" ")
    if "bedca_nombre" in df:
        b = df["bedca_nombre"]
        name = ("b:" + b.astype(str)).where(b.notna() & (b.astype(str).str.strip() != ""), "n:" + name)
    keep = pd.Series(price, index=df.index).groupby(name).idxmin().sort_values().to_numpy()
    return df.loc[keep].reset_index(drop=True), price[keep]


def _rows(df: pd.DataFrame, constraints: list[Constraint], extra: Mapping[str, np.ndarray] = {}):
    """Filas A_ub·x ≤ b_ub (x en gramos), con la clave y el límite de cada una. `extra` añade cantidades por gramo
    que no son nutrientes (coste, peso)."""
    per_g = {n.key: df[col(n.key)].fillna(0).to_numpy(float) / 100 for n in NUTRIENTS if col(n.key) in df}
    per_g.update(extra)
    A: list[np.ndarray] = []
    b: list[float] = []
    keys: list[str] = []
    lims: list[float] = []

    def add(row: np.ndarray, bound: float, key: str, lim: float) -> None:
        A.append(row)
        b.append(bound)
        keys.append(key)
        lims.append(max(lim, 1.0))

    e_target = next((c.min or c.max for c in constraints if c.key == "energia_kcal" and c.active
                     and (c.min or c.max)), None) or 2000.0
    for c in constraints:
        if not c.active or c.key not in per_g:
            continue
        a = per_g[c.key]
        if c.kind == "pct_energia":
            if "energia_kcal" not in per_g:
                continue
            fac, e = (c.kcal_por_g or 0), per_g["energia_kcal"]
            if c.min is not None:  # fac·n ≥ min·E  →  min·E − fac·n ≤ 0
                add(c.min * e - fac * a, 0.0, c.key, c.min * e_target)
            if c.max is not None:
                add(fac * a - c.max * e, 0.0, c.key, c.max * e_target)
        else:
            if c.min is not None:
                add(-a, -c.min, c.key, abs(c.min))
            if c.max is not None:
                add(a, c.max, c.key, abs(c.max))
    return A, b, keys, lims


def _blocking(cost, A, b, keys, lims, max_g, n) -> list[str]:
    """LP elástico: cada restricción puede violarse pagando una penalización; devuelve las que se violan.

    Si la dieta sería posible sin los topes de coste y peso, solo se dejan violar los topes: son lo que el usuario
    acaba de mover y lo que tiene sentido señalar.
    """
    m = len(A)
    if m == 0:
        return []
    caps = [k in (COSTE, PESO) for k in keys]
    soft = [True] * m
    if any(caps) and n:
        rest = [i for i in range(m) if not caps[i]]
        r0 = linprog(cost, A_ub=np.array([A[i] for i in rest]) if rest else None,
                     b_ub=np.array([b[i] for i in rest]) if rest else None, bounds=[(0, max_g)] * n, method="highs")
        if r0.status == 0:
            soft = caps
    A_el = np.hstack([np.array(A) if n else np.zeros((m, 0)), -np.diag(lims)])
    c_el = np.concatenate([cost, np.full(m, PENALTY)])
    bounds = [(0, max_g)] * n + [(0, None if s else 0) for s in soft]
    r = linprog(c_el, A_ub=A_el, b_ub=np.array(b), bounds=bounds, method="highs")
    if r.status != 0:
        return sorted(set(keys))
    slack = r.x[n:]
    worst: dict[str, float] = {}
    for k, s in zip(keys, slack, strict=True):
        if s > 1e-6:
            worst[k] = max(worst.get(k, 0.0), s)
    return sorted(worst, key=lambda k: -worst[k])


def _mip(obj: np.ndarray, count_w: float, A, b, max_g: float, k_max: int | None) -> np.ndarray | None:
    """Entero mixto: x en gramos y un binario por alimento (x_i ≤ max_g·y_i). Minimiza obj·x + count_w·Σy con
    Σy ≤ k_max. Devuelve x, o None si no hay solución."""
    n = len(obj)
    cons = [LinearConstraint(sparse.hstack([sparse.eye(n), -max_g * sparse.eye(n)]), -np.inf, 0)]
    if A:
        cons.append(LinearConstraint(np.hstack([np.array(A), np.zeros((len(A), n))]), -np.inf, np.array(b)))
    if k_max is not None:
        cons.append(LinearConstraint(np.r_[np.zeros(n), np.ones(n)][None, :], -np.inf, k_max))
    r = milp(np.r_[obj, np.full(n, count_w)], constraints=cons, integrality=np.r_[np.zeros(n), np.ones(n)],
             bounds=Bounds(0, np.r_[np.full(n, max_g), np.ones(n)]),
             options={"mip_rel_gap": MIP_GAP, "time_limit": MIP_TIME_S})
    return None if r.x is None else r.x[:n]


def solve(foods: pd.DataFrame, constraints: list[Constraint], *, excluded: frozenset[str] = frozenset(),
          price_overrides: Mapping[str, float] = {}, max_g: float = 500.0,
          diet: Diet = "omnivora", objective: Objective = "precio", max_foods: int | None = None) -> Solution:
    """Dieta que cumple `constraints` minimizando el coste, el peso de compra o el número de alimentos.

    `max_foods` limita cuántos alimentos distintos entran. El número de alimentos (objetivo o tope) se resuelve
    como problema entero; entre las dietas con el mínimo de alimentos se elige la más barata.
    """
    df = _filter(foods, excluded, diet)
    price = df["precio_100g"].to_numpy(float).copy()
    for i, fid in enumerate(df["id"].astype(str)):
        if fid in price_overrides:
            price[i] = price_overrides[fid]
    df, price = _cheapest_format(df, price)
    n = len(df)
    cost = price / 100
    A, b, keys, lims = _rows(df, constraints, {COSTE: cost, PESO: np.ones(n)})

    if n == 0:
        if not A or all(bi >= 0 for bi in b):
            return Solution(True, 0.0, totals={nu.key: NutrientTotal(0.0, 1.0) for nu in NUTRIENTS})
        return Solution(False, 0.0, blocking=_blocking(cost, A, b, keys, lims, max_g, 0))

    lp_obj = np.ones(n) if objective == "peso" else cost
    r = linprog(lp_obj, A_ub=np.array(A) if A else None, b_ub=np.array(b) if b else None,
                bounds=[(0, max_g)] * n, method="highs")
    if r.status != 0:
        return Solution(False, 0.0, blocking=_blocking(cost, A, b, keys, lims, max_g, n))
    x_opt: np.ndarray | None = r.x
    if objective == "alimentos":
        y = _mip(np.zeros(n), 1.0, A, b, max_g, max_foods)
        k = None if y is None else int((y > 1e-6).sum())
        x_opt = None if k is None else _mip(cost, 0.0, A, b, max_g, k)
    elif max_foods is not None:
        x_opt = _mip(lp_obj, 0.0, A, b, max_g, max_foods)
    if x_opt is None:
        return Solution(False, 0.0, blocking=[N_FOODS])

    x = np.where(x_opt < MIN_GRAMS, 0.0, x_opt)
    portions = [Portion(str(df.id[i]), str(df.nombre[i]), float(x[i]), float(x[i] * cost[i]))
                for i in np.argsort(-x) if x[i] > 0]
    totals = {}
    chosen = x > 0
    gsum = float(x.sum())
    for nu in NUTRIENTS:
        if col(nu.key) not in df:
            continue
        vals = df[col(nu.key)].fillna(0).to_numpy(float) / 100
        known = df[known_col(nu.key)].to_numpy(bool)
        frac = float(x[known].sum() / gsum) if gsum > 0 else 1.0
        totals[nu.key] = NutrientTotal(float(vals @ x), frac)
    totals[COSTE] = NutrientTotal(float(cost @ x), 1.0)
    totals[PESO] = NutrientTotal(gsum, 1.0)
    unverified = [c.key for c in constraints
                  if c.active and c.max is not None and c.key in totals and col(c.key) in df
                  and (~df[known_col(c.key)].to_numpy(bool) & chosen).any()]
    return Solution(True, float(cost @ x), portions, totals, [], list(dict.fromkeys(unverified)), gsum)


def compare(prev: Solution, new: Solution) -> SolutionDiff:
    a = {p.id for p in prev.portions}
    b = {p.id for p in new.portions}
    order_new = [p.id for p in new.portions]
    order_prev = [p.id for p in prev.portions]
    return SolutionDiff(new.cost_day - prev.cost_day,
                        [i for i in order_new if i not in a], [i for i in order_prev if i not in b],
                        new.grams_day - prev.grams_day)
