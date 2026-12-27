"""Cliente e bot interativo do Telegram para alertas e monitoramento do paper trading.

Segurança:
- O token do bot é sempre mascarado (`<REDACTED>`) em logs e mensagens de erro.
- O bot interativo é 100% somente-leitura (nunca envia ordens nem altera bancos)
  e só responde ao `TELEGRAM_CHAT_ID` autorizado.
"""
from __future__ import annotations

import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import requests

from crypto_lab.data import DATA_DIR, EXTENDED_SYMBOLS, load_ohlcv
from crypto_lab.paper.broker import fetch_live_prices

if TYPE_CHECKING:
    from crypto_lab.paper.audit import StrategyAuditReport
    from crypto_lab.paper.runner import CycleReport

log = logging.getLogger("telegram")

TELEGRAM_API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LEN = 4000
STATUS_EMOJI = {"OK": "OK", "WARN": "AVISO", "FAIL": "FALHA"}


def _fmt(x: float | None, nd: int = 2, signed: bool = False) -> str:
    if x is None:
        return "—"
    spec = f"{'+' if signed else ''},.{nd}f"
    return format(x, spec).replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_pct(x: float | None, nd: int = 2, signed: bool = True) -> str:
    return "—" if x is None else f"{_fmt(x, nd, signed=signed)}%"


def split_message(text: str, max_len: int = MAX_MESSAGE_LEN) -> list[str]:
    """Divide mensagens longas em blocos de até `max_len` caracteres respeitando quebras de linha."""
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_len:
        cut = remaining.rfind("\n", 0, max_len)
        if cut <= 0:
            cut = max_len
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        chunks.append(remaining)
    return chunks


def redact_token(text: str, token: str | None) -> str:
    if not token:
        return text
    return text.replace(token, "<REDACTED>")


class TelegramError(RuntimeError):
    """Erro na API do Telegram (com token mascarado)."""


class TelegramClient:
    """Cliente HTTP mínimo para a Bot API do Telegram."""

    def __init__(
        self,
        token: str,
        chat_id: str | None = None,
        base_url: str = TELEGRAM_API_BASE,
        timeout: int = 15,
    ):
        token = (token or "").strip()
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN não definido.")
        self.token = token
        self.chat_id = str(chat_id).strip() if chat_id is not None and str(chat_id).strip() else None
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @classmethod
    def from_env(cls, require_chat_id: bool = True) -> TelegramClient | None:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if not token:
            return None
        if require_chat_id and not chat_id:
            return None
        return cls(token=token, chat_id=chat_id or None)

    def _url(self, method: str) -> str:
        return f"{self.base_url}/bot{self.token}/{method}"

    def _call(
        self,
        http_method: str,
        api_method: str,
        params: dict | None = None,
        json_body: dict | None = None,
        files: dict | None = None,
        data: dict | None = None,
        timeout: int | None = None,
        retries: int = 2,
    ) -> dict:
        eff_timeout = timeout if timeout is not None else self.timeout
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                resp = requests.request(
                    http_method,
                    self._url(api_method),
                    params=params,
                    json=json_body,
                    data=data,
                    files=files,
                    timeout=eff_timeout,
                )
                payload = resp.json() if resp.content else {}
                if resp.status_code == 200 and payload.get("ok"):
                    return payload
                desc = redact_token(str(payload.get("description") or resp.text[:200]), self.token)
                last_err = TelegramError(f"Telegram {api_method} -> HTTP {resp.status_code}: {desc}")
                # Erros 4xx (exceto 429) não devem ser repetidos
                if 400 <= resp.status_code < 500 and resp.status_code != 429:
                    raise last_err
            except TelegramError:
                raise
            except Exception as exc:
                safe_msg = redact_token(str(exc), self.token)
                last_err = TelegramError(f"Falha de rede no Telegram ({api_method}): {safe_msg}")
            if attempt + 1 < retries:
                time.sleep(1 + attempt)
        assert last_err is not None
        raise last_err

    def get_me(self) -> dict:
        return self._call("GET", "getMe", retries=2)["result"]

    def get_updates(self, offset: int | None = None, poll_timeout: int = 25) -> list[dict]:
        params: dict[str, int] = {"timeout": max(int(poll_timeout), 0)}
        if offset is not None:
            params["offset"] = int(offset)
        http_timeout = max(int(poll_timeout) + 10, self.timeout)
        res = self._call("GET", "getUpdates", params=params, timeout=http_timeout, retries=1)
        return list(res.get("result", []))

    def discover_chats(self) -> list[dict]:
        """Inspeciona `getUpdates` sem avançar offset para descobrir o `TELEGRAM_CHAT_ID`."""
        updates = self.get_updates(offset=None, poll_timeout=0)
        seen: dict[str, dict] = {}
        for upd in updates:
            msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post") or {}
            chat = msg.get("chat") or {}
            cid = chat.get("id")
            if cid is None:
                continue
            key = str(cid)
            seen[key] = {
                "chat_id": key,
                "type": chat.get("type", ""),
                "username": chat.get("username") or "",
                "name": " ".join(filter(None, [chat.get("title"), chat.get("first_name"), chat.get("last_name")])),
                "last_text": (msg.get("text") or "")[:80],
            }
        return list(seen.values())

    def send_message(self, text: str, chat_id: str | None = None) -> list[dict]:
        target = str(chat_id or self.chat_id or "").strip()
        if not target:
            raise ValueError("TELEGRAM_CHAT_ID não definido.")
        results: list[dict] = []
        for chunk in split_message(text):
            res = self._call("POST", "sendMessage", json_body={"chat_id": target, "text": chunk})
            results.append(res["result"])
        return results

    def send_photo(self, photo_path: Path, caption: str = "", chat_id: str | None = None) -> dict:
        target = str(chat_id or self.chat_id or "").strip()
        if not target:
            raise ValueError("TELEGRAM_CHAT_ID não definido.")
        data = {"chat_id": target}
        if caption:
            data["caption"] = caption[:1000]
        with Path(photo_path).open("rb") as fh:
            res = self._call("POST", "sendPhoto", data=data, files={"photo": fh})
        return res["result"]

    def send_document(self, doc_path: Path, caption: str = "", chat_id: str | None = None) -> dict:
        target = str(chat_id or self.chat_id or "").strip()
        if not target:
            raise ValueError("TELEGRAM_CHAT_ID não definido.")
        data = {"chat_id": target}
        if caption:
            data["caption"] = caption[:1000]
        with Path(doc_path).open("rb") as fh:
            res = self._call("POST", "sendDocument", data=data, files={"document": fh})
        return res["result"]


# ------------------------------------------------------------------ formatação de alertas
def env_notify_hold() -> bool:
    return os.environ.get("TELEGRAM_NOTIFY_HOLD", "").strip().lower() in ("1", "true", "yes", "on")


def format_cycle_notification(rep: CycleReport, notify_hold: bool | None = None) -> str | None:
    """Formata o resumo de um ciclo recém-processado. Retorna `None` quando não há o que notificar."""
    if rep.already_processed:
        return None
    if notify_hold is None:
        notify_hold = env_notify_hold()

    has_event = bool(rep.orders or rep.skipped or rep.kill_triggered_now)
    if not has_event and not notify_hold:
        return None

    pnl_pct = ((rep.equity / rep.initial_capital - 1.0) * 100.0) if rep.initial_capital else 0.0
    candle_day = rep.candle_open_utc[:10]
    header = f"[crypto-trading-lab] {rep.strategy} ({rep.mode}) | vela {candle_day}"
    lines = [header]

    if rep.kill_triggered_now:
        lines.append(f"*** KILL SWITCH ACIONADO *** (DD {_fmt(rep.drawdown * 100)}%) — novas compras bloqueadas.")

    if rep.orders:
        lines.append("Ordens executadas:")
        for o in rep.orders:
            lado = "COMPRA" if o["side"] == "BUY" else "VENDA"
            lines.append(
                f"  • {lado} {o['qty']:.6f} {o['symbol']} @ {_fmt(o['fill_price'], 4)} "
                f"(taxa {_fmt(o['fee'], 4)} USDT)"
            )
    elif notify_hold:
        active = [s.split("/")[0] for s, w in rep.targets.items() if w > 1e-9]
        aloc = ", ".join(active) if active else "100% CAIXA"
        lines.append(f"Sem ordens (hold) | Alocação: {aloc}")

    for sk in rep.skipped:
        lines.append(f"Aviso: {sk}")

    lines.append(
        f"Patrimônio: {_fmt(rep.equity)} USDT ({_fmt_pct(pnl_pct)}) | "
        f"Caixa: {_fmt(rep.cash)} | DD: {_fmt(rep.drawdown * 100)}%"
    )
    return "\n".join(lines)


def format_error_notification(context: str, error: BaseException | str) -> str:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    safe_err = redact_token(str(error), token)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"[crypto-trading-lab] ERRO em {context} ({ts}):\n{safe_err[:800]}"


def format_audit_digest(
    reports: list[StrategyAuditReport],
    price_source: str,
    only_issues: bool = False,
) -> str | None:
    """Formata o resumo consolidado da auditoria para envio no Telegram."""
    if not reports:
        return None if only_issues else "[crypto-trading-lab] Nenhum banco de paper trading encontrado."

    with_issues = [r for r in reports if r.audit_status != "OK"]
    if only_issues and not with_issues:
        return None

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"[crypto-trading-lab] Relatório Paper Trading ({ts})",
        f"Preços: {price_source} | Estratégias: {len(reports)}",
        "",
    ]
    for r in reports:
        st = STATUS_EMOJI.get(r.audit_status, r.audit_status)
        short = r.strategy.replace("research:", "")
        bt_str = _fmt_pct(r.shadow_return_pct)
        btc_str = _fmt_pct(r.btc_return_pct)
        lines.append(
            f"[{st}] {short} ({r.mode})\n"
            f"  Patrimônio: {_fmt(r.equity)} USDT ({_fmt_pct(r.return_pct)}) | "
            f"BT: {bt_str} | BTC: {btc_str} | DD: {_fmt_pct(r.max_drawdown_pct, signed=False)} | "
            f"Ordens: {r.orders_count}"
        )
        for iss in r.issues:
            isev = STATUS_EMOJI.get(iss.severity, iss.severity)
            lines.append(f"  - [{isev}] {iss.message}")
    return "\n".join(lines)


# ------------------------------------------------------------------ bot interativo
def _load_market_context(data_dir: Path, offline: bool = False) -> tuple[dict[str, dict[str, pd.DataFrame]], dict[str, float] | None, str]:
    symbols = [s for s in EXTENDED_SYMBOLS if (data_dir / f"{s.replace('/', '')}_1d.csv").exists()]
    if not symbols:
        symbols = ["BTC/USDT"]
    d1 = {s: load_ohlcv(s, "1d", data_dir) for s in symbols if (data_dir / f"{s.replace('/', '')}_1d.csv").exists()}
    data_by_tf: dict[str, dict[str, pd.DataFrame]] = {"1d": d1}
    d4 = {s: load_ohlcv(s, "4h", data_dir) for s in symbols if (data_dir / f"{s.replace('/', '')}_4h.csv").exists()}
    if d4:
        data_by_tf["4h"] = d4
    if offline or not d1:
        return data_by_tf, None, "cache local (--offline)"
    try:
        live = fetch_live_prices(list(d1.keys()))
        return data_by_tf, live, "preço spot ao vivo (Binance)"
    except Exception as exc:
        return data_by_tf, None, f"cache local (fallback: {exc})"


class TelegramBotServer:
    """Bot interativo somente-leitura com whitelist estrita em `TELEGRAM_CHAT_ID`."""

    def __init__(
        self,
        client: TelegramClient,
        state_dir: Path,
        data_dir: Path = DATA_DIR,
        offline: bool = False,
    ):
        if not client.chat_id:
            raise ValueError("Defina TELEGRAM_CHAT_ID para rodar o bot interativo com segurança.")
        self.client = client
        self.state_dir = Path(state_dir)
        self.data_dir = Path(data_dir)
        self.offline = offline
        self.offset_path = self.state_dir / "telegram_offset.txt"

    def _read_offset(self) -> int | None:
        if not self.offset_path.exists():
            return None
        raw = self.offset_path.read_text().strip()
        return int(raw) if raw.isdigit() else None

    def _write_offset(self, next_offset: int) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.offset_path.write_text(str(int(next_offset)) + "\n")

    def poll_once(self, poll_timeout: int = 0) -> int:
        """Processa os updates pendentes uma vez e retorna quantas mensagens autorizadas respondeu."""
        offset = self._read_offset()
        updates = self.client.get_updates(offset=offset, poll_timeout=poll_timeout)
        handled = 0
        max_update_id: int | None = None
        for upd in updates:
            uid = int(upd["update_id"])
            max_update_id = uid if max_update_id is None else max(max_update_id, uid)
            msg = upd.get("message") or {}
            chat = msg.get("chat") or {}
            cid = str(chat.get("id", ""))
            text = (msg.get("text") or "").strip()
            if not text:
                continue
            if cid != str(self.client.chat_id):
                log.warning("Mensagem ignorada de chat_id não autorizado: %s", cid)
                continue
            self._dispatch_command(text)
            handled += 1
        if max_update_id is not None:
            self._write_offset(max_update_id + 1)
        return handled

    def serve_forever(self, poll_timeout: int = 25, retry_sleep: float = 5.0) -> None:
        log.info("Bot Telegram iniciado (chat autorizado=%s, state_dir=%s)", self.client.chat_id, self.state_dir)
        while True:
            try:
                self.poll_once(poll_timeout=poll_timeout)
            except KeyboardInterrupt:
                raise
            except Exception as exc:
                log.error("Erro no loop do bot Telegram: %s", redact_token(str(exc), self.client.token))
                time.sleep(retry_sleep)

    def _dispatch_command(self, raw_text: str) -> None:
        parts = raw_text.strip().split(maxsplit=1)
        cmd_token = parts[0].lower()
        if "@" in cmd_token:
            cmd_token = cmd_token.split("@", 1)[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        try:
            if cmd_token in ("/start", "/help", "/ajuda"):
                self.client.send_message(self.handle_help())
            elif cmd_token == "/ping":
                self.client.send_message(self.handle_ping())
            elif cmd_token == "/status":
                self.client.send_message(self.handle_status(arg))
            elif cmd_token in ("/audit", "/report", "/auditoria"):
                self.client.send_message(self.handle_audit(arg))
            elif cmd_token in ("/orders", "/ordens"):
                self.client.send_message(self.handle_orders(arg))
            elif cmd_token in ("/chart", "/grafico"):
                self._send_chart(arg)
            elif cmd_token in ("/briefing", "/dossie"):
                self._send_briefing(arg)
            elif cmd_token in ("/ai", "/orientar"):
                self._send_ai_advice(arg)
            else:
                self.client.send_message(
                    f"Comando desconhecido: {cmd_token}\nEnvie /help para ver os comandos disponíveis."
                )
        except Exception as exc:
            safe = redact_token(str(exc), self.client.token)
            log.exception("Falha ao responder comando %s: %s", cmd_token, safe)
            self.client.send_message(f"Erro ao processar {cmd_token}: {safe[:500]}")

    def _load_reports(self, filter_arg: str = "") -> tuple[list[StrategyAuditReport], str]:
        from crypto_lab.paper.audit import audit_all

        mode = filter_arg.lower() if filter_arg.lower() in ("local", "testnet", "live", "live_dryrun") else "all"
        data_by_tf, live_prices, price_source = _load_market_context(self.data_dir, offline=self.offline)
        reports = audit_all(
            state_dir=self.state_dir,
            mode=mode,
            data_by_tf=data_by_tf,
            live_prices=live_prices,
            data_dir=self.data_dir,
        )
        if filter_arg and mode == "all":
            needle = filter_arg.lower()
            reports = [
                r for r in reports
                if needle in r.strategy.lower() or needle in r.db_name.lower() or needle in r.mode.lower()
            ]
        return reports, price_source

    def handle_help(self) -> str:
        from crypto_lab.paper.audit import discover_paper_dbs

        dbs = discover_paper_dbs(self.state_dir)
        return (
            "[crypto-trading-lab] Bot de Monitoramento (somente leitura)\n"
            f"Bancos ativos em paper_state/: {len(dbs)}\n\n"
            "Comandos:\n"
            "• /status [filtro] — carteiras, posições, PnL e drawdown (ex.: /status local ou /status keltner)\n"
            "• /audit [filtro] — auditoria completa vs. backtest sombra e Buy & Hold BTC\n"
            "• /chart [local|testnet] — envia o gráfico PNG comparativo das estratégias\n"
            "• /briefing — gera e envia o arquivo .md completo para você jogar na sua IA\n"
            "• /ai [pergunta] — consulta a IA configurada no .env sobre o dossiê atual\n"
            "• /orders [N] — últimas ordens executadas em todos os bancos (padrão 10)\n"
            "• /ping — healthcheck rápido e última vela processada\n"
            "• /help — esta mensagem"
        )

    def handle_ping(self) -> str:
        from crypto_lab.paper.audit import _read_raw_db, discover_paper_dbs

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        dbs = discover_paper_dbs(self.state_dir)
        halt_file = self.state_dir / "LIVE_HALT"
        halt_line = f"\n*** LIVE_HALT ATIVO: {halt_file.read_text().strip()} ***" if halt_file.exists() else ""
        if not dbs:
            return f"pong | {now_str} | 0 bancos em {self.state_dir.name}/{halt_line}"
        lines = [f"pong | {now_str} | {len(dbs)} banco(s) ativo(s):{halt_line}"]
        for p in dbs:
            raw = _read_raw_db(p)
            if not raw:
                continue
            strat = raw["meta"].get("strategy", "?").replace("research:", "")
            mode = raw["meta"].get("mode", "local")
            last_c = raw["processed"][-1]["candle_open_utc"][:10] if raw["processed"] else "nenhuma"
            kill = "KILL ATIVO" if raw["meta"].get("kill_switch") == "1" else "ok"
            lines.append(f"• {strat} ({mode}): última vela {last_c} [{kill}]")
        return "\n".join(lines)

    def handle_status(self, filter_arg: str = "") -> str:
        reports, price_source = self._load_reports(filter_arg)
        if not reports:
            return "Nenhuma estratégia encontrada para o filtro informado."
        lines = [f"[crypto-trading-lab] Status ({price_source})", ""]
        for r in reports:
            short = r.strategy.replace("research:", "")
            kill_tag = " | *** KILL SWITCH ATIVO ***" if r.kill_switch else ""
            last_c = r.last_candle_utc[:10] if r.last_candle_utc else "—"
            lines.append(
                f"▪ {short} ({r.mode} · {r.universe_label}){kill_tag}\n"
                f"  Patrimônio: {_fmt(r.equity)} USDT ({_fmt_pct(r.return_pct)}) | "
                f"Caixa: {_fmt(r.cash)} | Exp: {_fmt(r.exposure_pct, 1)}%\n"
                f"  DD atual: {_fmt_pct(r.current_drawdown_pct, signed=False)} (máx {_fmt_pct(r.max_drawdown_pct, signed=False)}) | "
                f"Última vela: {last_c}"
            )
            open_pos = [p for p in r.positions_detail if p["qty"] > 1e-9]
            if open_pos:
                for p in open_pos:
                    lines.append(
                        f"    - {p['symbol']}: {p['qty']:.6f} ({_fmt(p['value_usdt'])} USDT · {_fmt(p['effective_weight_pct'], 1)}%)"
                    )
            else:
                lines.append("    - Posições: 100% em CAIXA")
        return "\n".join(lines)

    def handle_audit(self, filter_arg: str = "") -> str:
        reports, price_source = self._load_reports(filter_arg)
        digest = format_audit_digest(reports, price_source, only_issues=False)
        return digest or "Nenhum banco encontrado."

    def handle_orders(self, arg: str = "") -> str:
        from crypto_lab.paper.audit import _read_raw_db, discover_paper_dbs

        limit = 10
        if arg.isdigit():
            limit = min(max(int(arg), 1), 30)
        all_orders: list[tuple[str, str, dict]] = []
        for p in discover_paper_dbs(self.state_dir):
            raw = _read_raw_db(p)
            if not raw:
                continue
            strat = raw["meta"].get("strategy", p.stem).replace("research:", "")
            mode = raw["meta"].get("mode", "local")
            for o in raw["orders"]:
                all_orders.append((strat, mode, o))
        all_orders.sort(key=lambda item: item[2].get("ts_utc", ""), reverse=True)
        if not all_orders:
            return "[crypto-trading-lab] Nenhuma ordem executada até o momento em paper_state/."
        lines = [f"[crypto-trading-lab] Últimas {min(limit, len(all_orders))} ordens (de {len(all_orders)}):", ""]
        for strat, mode, o in all_orders[:limit]:
            lado = "COMPRA" if o["side"] == "BUY" else "VENDA"
            lines.append(
                f"• {o['ts_utc'][:16]} | {strat} ({mode})\n"
                f"  {lado} {float(o['qty']):.6f} {o['symbol']} @ {_fmt(float(o['fill_price']), 4)} "
                f"(taxa {_fmt(float(o['fee']), 4)} USDT)"
            )
        return "\n".join(lines)

    def _send_chart(self, filter_arg: str = "") -> None:
        from crypto_lab.paper.audit import plot_comparison_chart

        reports, price_source = self._load_reports(filter_arg)
        if not reports:
            self.client.send_message("Nenhum banco encontrado para gerar gráfico.")
            return
        with tempfile.TemporaryDirectory() as tmp:
            png_path = Path(tmp) / "paper_comparison.png"
            plot_comparison_chart(reports, png_path)
            caption = f"Paper Trading vs. Backtest Sombra e B&H BTC ({price_source})"
            self.client.send_photo(png_path, caption=caption)

    def _send_briefing(self, question: str = "") -> None:
        from crypto_lab.paper.advisory import generate_advisory_briefing

        with tempfile.TemporaryDirectory() as tmp:
            res = generate_advisory_briefing(
                state_dir=self.state_dir,
                data_dir=self.data_dir,
                out_dir=Path(tmp),
                mode_filter="all",
                user_question=question or None,
                offline=self.offline,
            )
            caption = (
                f"Dossiê Consultivo IA — vela {res['candle']} ({len(res['views'])} modelos). "
                "Pronto para enviar ao ChatGPT, Claude ou Gemini."
            )
            self.client.send_document(res["dated_path"], caption=caption)

    def _send_ai_advice(self, question: str = "") -> None:
        from crypto_lab.paper.advisory import ask_ai_on_briefing, generate_advisory_briefing

        with tempfile.TemporaryDirectory() as tmp:
            res = generate_advisory_briefing(
                state_dir=self.state_dir,
                data_dir=self.data_dir,
                out_dir=Path(tmp),
                mode_filter="all",
                user_question=question or None,
                offline=self.offline,
            )
            ai_res = ask_ai_on_briefing(res["markdown"], out_dir=Path(tmp), candle_date=res["candle"])
            self.client.send_message(f"[Orientação da IA — {ai_res['model']}]\n\n{ai_res['answer']}")
