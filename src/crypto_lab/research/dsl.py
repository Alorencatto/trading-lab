"""DSL declarativa e segura para especificar estratégias.

Uma estratégia é um `StrategySpec` serializável em JSON. Não há `exec()`
nem avaliação de código: o spec só escolhe entre famílias de sinal, filtros e
regras de dimensionamento pré-implementadas, com parâmetros dentro de limites.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

SIGNAL_TYPES = (
    "donchian", "ema_cross", "rsi_reversion", "dual_momentum", "risk_adj_momentum",
    "keltner_breakout", "supertrend", "vol_compression_breakout",
)
REGIME_FILTERS = ("none", "asset_sma", "btc_sma")
RS_FILTERS = ("none", "beat_btc", "fallback_btc")
SIZING_MODES = ("equal", "inv_vol")

# Limites aceitos por família de sinal: (mínimo, máximo, tipo)
PARAM_BOUNDS: dict[str, dict[str, tuple[float, float, type]]] = {
    "donchian": {
        "entry_window": (10, 120, int),
        "exit_window": (5, 80, int),
    },
    "ema_cross": {
        "fast": (3, 60, int),
        "slow": (10, 250, int),
    },
    "rsi_reversion": {
        "rsi_period": (2, 30, int),
        "entry_rsi": (5, 45, float),
        "exit_rsi": (45, 90, float),
    },
    "dual_momentum": {
        "lookback": (10, 180, int),
        "top_k": (1, 4, int),
    },
    "risk_adj_momentum": {
        "lookback": (10, 180, int),
        "vol_lookback": (10, 120, int),
        "top_k": (1, 4, int),
    },
    "keltner_breakout": {
        "ema_window": (10, 100, int),
        "atr_window": (7, 40, int),
        "band_mult": (1.0, 4.0, float),
        "exit_mult": (0.0, 4.0, float),
    },
    "supertrend": {
        "atr_window": (5, 40, int),
        "multiplier": (1.5, 6.0, float),
    },
    "vol_compression_breakout": {
        "bb_window": (10, 60, int),
        "bb_mult": (1.5, 3.0, float),
        "squeeze_pct": (5, 50, float),
        "squeeze_lookback": (50, 250, int),
        "squeeze_recent": (1, 20, int),
    },
}

REGIME_WINDOW_BOUNDS = (50, 300)
REGIME_BUFFER_BOUNDS = (0.0, 0.10)
RS_WINDOW_BOUNDS = (10, 180)
ATR_MULT_BOUNDS = (1.0, 6.0)
ATR_WINDOW_BOUNDS = (5, 50)
TARGET_VOL_BOUNDS = (0.10, 2.00)
VOL_WINDOW_BOUNDS = (10, 60)

TOP_LEVEL_KEYS = {
    "name", "hypothesis", "signal_type", "params", "regime_filter", "regime_window", "regime_buffer",
    "rs_filter", "rs_window", "atr_stop_mult", "atr_window", "sizing_mode", "target_vol", "vol_window",
}


class SpecValidationError(ValueError):
    """Spec inválido ou fora dos limites."""


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _check_number(name: str, value, lo: float, hi: float, typ: type):
    if not _is_number(value):
        raise SpecValidationError(f"{name} deve ser numérico, recebido {value!r}")
    if typ is int and float(value) != int(value):
        raise SpecValidationError(f"{name} deve ser inteiro, recebido {value!r}")
    if not lo <= value <= hi:
        raise SpecValidationError(f"{name}={value} fora dos limites [{lo}, {hi}]")
    return int(value) if typ is int else float(value)


@dataclass
class StrategySpec:
    name: str
    hypothesis: str
    signal_type: str
    params: dict = field(default_factory=dict)
    regime_filter: str = "none"
    regime_window: int = 200
    regime_buffer: float = 0.0
    rs_filter: str = "none"
    rs_window: int = 30
    atr_stop_mult: float | None = None
    atr_window: int = 14
    sizing_mode: str = "equal"
    target_vol: float | None = None
    vol_window: int = 20

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @property
    def slug(self) -> str:
        s = re.sub(r"[^a-zA-Z0-9_-]+", "_", self.name.strip()).strip("_").lower()
        return s or "spec"


def validate_spec(data: dict | StrategySpec) -> StrategySpec:
    """Valida e normaliza um spec. Levanta SpecValidationError se inválido."""
    if isinstance(data, StrategySpec):
        data = data.to_dict()
    if not isinstance(data, dict):
        raise SpecValidationError("spec deve ser um objeto JSON")
    unknown = set(data) - TOP_LEVEL_KEYS
    if unknown:
        raise SpecValidationError(f"campos desconhecidos: {sorted(unknown)}")

    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        raise SpecValidationError("name deve ser texto não vazio (até 80 caracteres)")
    hypothesis = data.get("hypothesis", "")
    if not isinstance(hypothesis, str) or len(hypothesis) > 600:
        raise SpecValidationError("hypothesis deve ser texto (até 600 caracteres)")

    signal_type = data.get("signal_type")
    if signal_type not in SIGNAL_TYPES:
        raise SpecValidationError(f"signal_type inválido: {signal_type!r}. Opções: {SIGNAL_TYPES}")

    params = data.get("params", {})
    if not isinstance(params, dict):
        raise SpecValidationError("params deve ser um objeto")
    bounds = PARAM_BOUNDS[signal_type]
    unknown_p = set(params) - set(bounds)
    if unknown_p:
        raise SpecValidationError(f"parâmetros desconhecidos para {signal_type}: {sorted(unknown_p)}")
    missing = set(bounds) - set(params)
    if missing:
        raise SpecValidationError(f"parâmetros obrigatórios ausentes para {signal_type}: {sorted(missing)}")
    norm_params = {k: _check_number(f"params.{k}", params[k], *bounds[k]) for k in bounds}

    if signal_type == "donchian" and norm_params["exit_window"] > norm_params["entry_window"]:
        raise SpecValidationError("donchian: exit_window não pode ser maior que entry_window")
    if signal_type == "ema_cross" and norm_params["fast"] >= norm_params["slow"]:
        raise SpecValidationError("ema_cross: fast deve ser menor que slow")
    if signal_type == "rsi_reversion" and norm_params["entry_rsi"] >= norm_params["exit_rsi"]:
        raise SpecValidationError("rsi_reversion: entry_rsi deve ser menor que exit_rsi")

    regime_filter = data.get("regime_filter", "none")
    if regime_filter not in REGIME_FILTERS:
        raise SpecValidationError(f"regime_filter inválido: {regime_filter!r}. Opções: {REGIME_FILTERS}")
    regime_window = _check_number("regime_window", data.get("regime_window", 200), *REGIME_WINDOW_BOUNDS, int)
    regime_buffer = _check_number("regime_buffer", data.get("regime_buffer", 0.0), *REGIME_BUFFER_BOUNDS, float)

    rs_filter = data.get("rs_filter", "none")
    if rs_filter not in RS_FILTERS:
        raise SpecValidationError(f"rs_filter inválido: {rs_filter!r}. Opções: {RS_FILTERS}")
    rs_window = _check_number("rs_window", data.get("rs_window", 30), *RS_WINDOW_BOUNDS, int)

    atr_stop_mult = data.get("atr_stop_mult")
    if atr_stop_mult is not None:
        atr_stop_mult = _check_number("atr_stop_mult", atr_stop_mult, *ATR_MULT_BOUNDS, float)
    atr_window = _check_number("atr_window", data.get("atr_window", 14), *ATR_WINDOW_BOUNDS, int)

    sizing_mode = data.get("sizing_mode", "equal")
    if sizing_mode not in SIZING_MODES:
        raise SpecValidationError(f"sizing_mode inválido: {sizing_mode!r}. Opções: {SIZING_MODES}")
    target_vol = data.get("target_vol")
    if target_vol is not None:
        target_vol = _check_number("target_vol", target_vol, *TARGET_VOL_BOUNDS, float)
    vol_window = _check_number("vol_window", data.get("vol_window", 20), *VOL_WINDOW_BOUNDS, int)

    return StrategySpec(
        name=name.strip(),
        hypothesis=hypothesis.strip(),
        signal_type=signal_type,
        params=norm_params,
        regime_filter=regime_filter,
        regime_window=regime_window,
        regime_buffer=regime_buffer,
        rs_filter=rs_filter,
        rs_window=rs_window,
        atr_stop_mult=atr_stop_mult,
        atr_window=atr_window,
        sizing_mode=sizing_mode,
        target_vol=target_vol,
        vol_window=vol_window,
    )


def load_spec(path: str | Path) -> StrategySpec:
    return validate_spec(json.loads(Path(path).read_text()))


def save_spec(spec: StrategySpec, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(spec.to_json() + "\n")
    return path
