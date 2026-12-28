"""Configuração isolada de pesquisa. Nunca habilita execução."""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[3]
# Universo inicial de bStocks americanos. O sufixo B sozinho também ocorre em cripto.
UNIVERSE = frozenset("""
AAPLB NVDAB TSLAB AMDB METAB MSFTB PLTRB COINB GOOGLB QQQB SPYB AMZNB
INTCB MSTRB CRCLB SNDKB GMEB NFLXB IBMB ORCLB TSMB
PYPLB DELLB AMATB HOODB MRVLB ARMB AVGOB RDDTB JPMB COSTB ADBEB BRKBB
""".upper().split())


@dataclass(frozen=True)
class Credentials:
    key: str = field(repr=False)
    secret: str = field(repr=False)


def load(path=ROOT / ".env"):
    env = {**dotenv_values(path, interpolate=False), **os.environ}
    if str(env.get("EXECUTION_ENABLED", "false")).lower() != "false":
        raise ValueError("Pesquisa exige EXECUTION_ENABLED=false.")
    for prefix in ("BINANCE_", "BINANCE_LIVE_"):
        pair = [env.get(prefix + name) for name in ("API_KEY", "API_SECRET")]
        if any(pair):
            if all(re.fullmatch(r"[!-~]{16,256}", v or "") for v in pair):
                return Credentials(*pair)
            break
    raise ValueError("Par de credenciais Binance HMAC ausente ou inválido.")


def symbols(raw):
    names = [s.strip().upper() for s in raw.split(",")]
    if not all(re.fullmatch("[A-Z0-9]{2,24}", s) for s in names):
        raise ValueError("Use tickers separados por vírgula.")
    return list(dict.fromkeys(s if s.endswith("USDT") else s + "USDT" for s in names))
