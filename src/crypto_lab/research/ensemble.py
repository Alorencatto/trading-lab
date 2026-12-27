"""Portfólio combinado (ensemble) de estratégias do Research Loop.

O peso-alvo combinado de cada ativo na vela t é a média ponderada dos
pesos-alvo dos componentes, todos calculados no fechamento de t. O motor
executa na abertura de t+1 e cobra taxas + slippage apenas sobre o
rebalanceamento líquido do portfólio combinado (posições opostas dos
componentes se compensam antes de gerar ordens).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from crypto_lab.research.dsl import StrategySpec, validate_spec
from crypto_lab.research.signals import generate_targets

ROOT = Path(__file__).resolve().parents[3]
RESEARCH_DIR = ROOT / "research"


class EnsembleValidationError(ValueError):
    """Ensemble inválido."""


def resolve_component(ref) -> StrategySpec:
    if isinstance(ref, StrategySpec):
        return ref
    if isinstance(ref, dict):
        return validate_spec(ref)
    if isinstance(ref, str):
        p = Path(ref)
        if p.suffix == ".json" and p.exists():
            return validate_spec(json.loads(p.read_text()))
        cand = RESEARCH_DIR / "specs" / f"{ref}.json"
        if cand.exists():
            return validate_spec(json.loads(cand.read_text()))
        raise EnsembleValidationError(f"componente não encontrado: {ref}")
    raise EnsembleValidationError(f"componente inválido: {ref!r}")


@dataclass
class EnsembleSpec:
    name: str
    components: list[tuple[StrategySpec, float]] = field(default_factory=list)
    description: str = ""

    @property
    def slug(self) -> str:
        s = re.sub(r"[^a-zA-Z0-9_-]+", "_", self.name.strip()).strip("_").lower()
        return s or "ensemble"

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "components": [{"spec": s.to_dict(), "weight": w} for s, w in self.components],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)


def validate_ensemble(data: dict | EnsembleSpec) -> EnsembleSpec:
    if isinstance(data, EnsembleSpec):
        data = data.to_dict()
    if not isinstance(data, dict):
        raise EnsembleValidationError("ensemble deve ser um objeto JSON")
    unknown = set(data) - {"name", "description", "components"}
    if unknown:
        raise EnsembleValidationError(f"campos desconhecidos: {sorted(unknown)}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise EnsembleValidationError("name deve ser texto não vazio")
    comps = data.get("components")
    if not isinstance(comps, list) or len(comps) < 2:
        raise EnsembleValidationError("components deve ter pelo menos 2 estratégias")
    out = []
    for c in comps:
        if not isinstance(c, dict) or "spec" not in c or "weight" not in c:
            raise EnsembleValidationError("cada componente precisa de 'spec' e 'weight'")
        w = c["weight"]
        if isinstance(w, bool) or not isinstance(w, (int, float)):
            raise EnsembleValidationError(f"peso inválido: {w!r}")
        if w < 0:
            raise EnsembleValidationError(f"peso negativo não permitido: {w}")
        out.append((resolve_component(c["spec"]), float(w)))
    total = sum(w for _, w in out)
    if abs(total - 1.0) > 1e-6:
        raise EnsembleValidationError(f"a soma dos pesos deve ser 1.0, obtido {total:.6f}")
    desc = data.get("description", "")
    if not isinstance(desc, str):
        raise EnsembleValidationError("description deve ser texto")
    return EnsembleSpec(name=name.strip(), components=out, description=desc)


def load_ensemble(path: str | Path) -> EnsembleSpec:
    return validate_ensemble(json.loads(Path(path).read_text()))


def save_ensemble(ens: EnsembleSpec, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ens.to_json() + "\n")
    return path


def generate_ensemble_targets(ens: EnsembleSpec, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    combined = None
    for spec, w in ens.components:
        t = generate_targets(spec, data) * w
        combined = t if combined is None else combined.add(t, fill_value=0.0)
    combined = combined.reindex(columns=list(data.keys())).fillna(0.0).clip(lower=0.0)
    total = combined.sum(axis=1)
    over = total > 1.0
    if over.any():
        combined.loc[over] = combined.loc[over].div(total[over], axis=0)
    return combined
