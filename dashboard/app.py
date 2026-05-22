"""Dashboard Streamlit — métricas estilo TradingView Strategy Tester."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from state.journal import TradeJournal, journal_path_from_state
from state.store import BotState, StateStore

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"


def discover_bots() -> list[dict]:
    bots: list[dict] = []
    if not STATE_DIR.exists():
        return bots
    for state_file in sorted(STATE_DIR.glob("*.json")):
        if state_file.name.startswith("journal_"):
            continue
        try:
            state = StateStore(state_file).load()
        except (json.JSONDecodeError, OSError):
            state = BotState()
        journal_path = journal_path_from_state(state_file)
        bot_id = state_file.stem
        # Leer símbolo/intervalo del journal si existe
        events = TradeJournal.load_events(journal_path)
        symbol = events[-1].get("symbol", bot_id) if events else bot_id
        interval = events[-1].get("interval", "?") if events else "?"
        if events:
            symbol = events[0].get("symbol", symbol)
            interval = events[0].get("interval", interval)
        bots.append(
            {
                "bot_id": bot_id,
                "state_path": state_file,
                "journal_path": journal_path,
                "state": state,
                "symbol": symbol,
                "interval": interval,
            }
        )
    return bots


def load_env_meta(bot_id: str) -> dict:
    """Intenta leer capital asignado desde .env.{bot_id} o archivos .env.*."""
    for pattern in (f".env.{bot_id}", f".env.{bot_id.replace('_', '')}"):
        p = ROOT / pattern
        if p.exists():
            text = p.read_text(encoding="utf-8")
            meta: dict = {}
            for line in text.splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                meta[k.strip()] = v.strip()
            return meta
    # Heurística: bnbusdt_4h -> .env.bnb4h
    if "bnbusdt" in bot_id:
        p = ROOT / ".env.bnb4h"
    elif "aaveusdt" in bot_id:
        p = ROOT / ".env.aave1d"
    else:
        p = None
    if p and p.exists():
        meta = {}
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                meta[k.strip()] = v.strip()
        return meta
    return {}


def metric_card(label: str, value: str, sub: str = "", positive: bool | None = None) -> None:
    color = "#888"
    if positive is True:
        color = "#0ecb81"
    elif positive is False:
        color = "#f6465d"
    st.markdown(
        f"""
        <div style="background:#1e1e1e;padding:12px 16px;border-radius:8px;margin-bottom:8px;">
            <div style="color:#888;font-size:12px;">{label}</div>
            <div style="color:{color};font-size:22px;font-weight:600;">{value}</div>
            <div style="color:#666;font-size:11px;">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


st.set_page_config(page_title="RSI Bot Dashboard", layout="wide")
st.title("RSI + EMA200 — Dashboard")

include_dry = st.sidebar.checkbox("Incluir trades DRY_RUN", value=True)
auto_refresh = st.sidebar.checkbox("Auto-refresh (30s)", value=False)
if auto_refresh:
    st.markdown('<meta http-equiv="refresh" content="30">', unsafe_allow_html=True)

bots = discover_bots()
if not bots:
    st.warning("No hay archivos en `state/*.json`. Arranca al menos un bot con el runner.")
    st.stop()

bot_labels = [f"{b['symbol']} ({b['interval']}) — {b['bot_id']}" for b in bots]
selected = st.sidebar.selectbox("Bot", range(len(bots)), format_func=lambda i: bot_labels[i])
bot = bots[selected]

meta = load_env_meta(bot["bot_id"])
allocated = meta.get("BOT_ALLOCATED_CAPITAL_USDT")
initial_equity = float(allocated) if allocated else 10_000.0

events = TradeJournal.load_events(bot["journal_path"])
metrics = TradeJournal.compute_metrics(events, initial_equity, include_dry_run=include_dry)
state: BotState = bot["state"]

st.subheader(bot_labels[selected])
col1, col2, col3, col4, col5 = st.columns(5)

pnl_pos = metrics.total_pnl_usdt >= 0
metric_card(
    "Total P&L",
    f"{'+' if pnl_pos else ''}{metrics.total_pnl_usdt:,.2f} USDT",
    f"{'+' if pnl_pos else ''}{metrics.total_pnl_pct:.2f}%",
    positive=pnl_pos if metrics.total_trades else None,
)
metric_card(
    "Max equity drawdown",
    f"{metrics.max_drawdown_usdt:,.2f} USDT",
    f"{metrics.max_drawdown_pct:.2f}%",
    positive=False if metrics.max_drawdown_usdt > 0 else None,
)
metric_card("Total trades", str(metrics.total_trades), "")
wr = metrics.win_rate_pct
metric_card(
    "Profitable trades",
    f"{wr:.2f}%",
    f"{metrics.profitable_trades}/{metrics.total_trades}",
    positive=wr >= 50 if metrics.total_trades else None,
)
pf_text = f"{metrics.profit_factor:.3f}" if metrics.profit_factor is not None else "—"
metric_card(
    "Profit factor",
    pf_text,
    f"Gross +{metrics.gross_profit:.0f} / −{metrics.gross_loss:.0f}",
    positive=metrics.profit_factor is not None and metrics.profit_factor >= 1,
)

st.divider()
st.markdown("### Posición y estado")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Posición", state.position_side.upper())
c2.metric("Entrada", f"{state.entry_price:.4f}" if state.entry_price else "—")
c3.metric("Stop activo", f"{state.active_stop_price:.4f}" if state.active_stop_price else "—")
c4.metric("Trail activo", "Sí" if state.trail_activated else "No")

st.caption(
    f"Capital base métricas: **{initial_equity:,.0f} USDT** · "
    f"Journal: `{bot['journal_path'].name}` · "
    f"Última vela ms: {state.last_processed_candle_ms or '—'}"
)

closes = [
    e for e in events if e.get("event") == "close" and (include_dry or not e.get("dry_run"))
]
if closes:
    st.markdown("### Curva P&L acumulado")
    import pandas as pd

    rows = []
    cum = 0.0
    for e in closes:
        cum += float(e.get("pnl_usdt", 0))
        rows.append(
            {
                "ts": e.get("ts"),
                "pnl_usdt": float(e.get("pnl_usdt", 0)),
                "cumulative_pnl": cum,
                "equity": initial_equity + cum,
                "reason": e.get("reason"),
                "side": e.get("side"),
                "dry_run": e.get("dry_run"),
            }
        )
    df = pd.DataFrame(rows)
    st.line_chart(df.set_index("ts")[["equity"]])
    st.markdown("### Últimos cierres")
    show = df.tail(20).iloc[::-1]
    st.dataframe(show, use_container_width=True, hide_index=True)
else:
    st.info("Aún no hay trades cerrados en el journal. Espera señales o revisa DRY_RUN.")

opens = [e for e in events if e.get("event") == "open"]
if opens:
    with st.expander("Ver todos los eventos del journal"):
        st.dataframe(pd.DataFrame(events), use_container_width=True, hide_index=True)

st.sidebar.markdown("---")
st.sidebar.markdown("**Todos los bots**")
for b in bots:
    ev = TradeJournal.load_events(b["journal_path"])
    m = TradeJournal.compute_metrics(ev, initial_equity, include_dry_run=include_dry)
    st.sidebar.text(f"{b['symbol']} {b['interval']}: {m.total_trades} trades, PnL {m.total_pnl_usdt:+.1f}")
