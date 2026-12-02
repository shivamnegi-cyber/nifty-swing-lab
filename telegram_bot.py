"""
Telegram reporting — the primary monitoring channel.

Sends the morning status report, the evening summary, and immediate alerts on
critical failure. Every number comes from real recorded results; nothing is
fabricated. If Telegram isn't configured, it logs a warning and returns False
(it never crashes the run).

Setup: talk to @BotFather to create a bot and get TELEGRAM_BOT_TOKEN, then get
your TELEGRAM_CHAT_ID (see DEPLOYMENT.md). Set both as environment variables /
GitHub secrets.
"""

import logging

import config

log = logging.getLogger("telegram")
API = "https://api.telegram.org/bot{token}/sendMessage"


def send(text):
    if not config.telegram_configured():
        log.warning("Telegram not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID missing) — skipping send.")
        return False
    try:
        import requests
        r = requests.post(
            API.format(token=config.TELEGRAM_BOT_TOKEN),
            data={"chat_id": config.TELEGRAM_CHAT_ID, "text": text,
                  "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=20,
        )
        if not r.ok:
            log.error("Telegram send failed: %s %s", r.status_code, r.text[:200])
        return r.ok
    except Exception as e:
        log.error("Telegram send error: %s", e)
        return False


def alert(message):
    return send(f"🚨 <b>ALERT</b>\n{message}")


def _rupees(x):
    return f"₹{x:,.0f}"


_METALS = {"GOLDBEES": "Gold", "SILVERBEES": "Silver", "GOLD1": "Gold", "SETFGOLD": "Gold"}


def _mix(pos):
    n_metal = sum(1 for h in pos if h["ticker"] in _METALS)
    return f"{len(pos)-n_metal} equity · {n_metal} gold/silver"


def _pos_lines(pos):
    return "\n".join(
        f"  • {h['ticker']}{' ['+_METALS[h['ticker']]+']' if h['ticker'] in _METALS else ''}: "
        f"{h['shares']} sh @ ₹{h['entry']}, now ₹{h['price']}"
        for h in pos) or "  • none"


# 1) OPEN (~09:15) — readiness check: everything cross-checked, system ready
def open_text(ctx):
    warn = ctx.get("warnings") or []
    all_ok = not warn
    head = "✅ All checks passed — system ready." if all_ok else "⚠️ Ready, with notes below."
    warn_lines = "\n".join(f"  ⚠️ {w}" for w in warn)
    return (
        f"🌅 <b>Market open — {ctx['date']}</b>\n"
        f"{head}\n"
        f"Mode: <b>{ctx['mode']}</b>  |  System: {ctx['system']}\n"
        f"Data feed: {ctx['data']}\n"
        f"Instruments monitored: {ctx['n_stocks']} (stocks + gold/silver ETFs)\n"
        f"Capital: {_rupees(ctx['capital'])}  |  Portfolio value: {_rupees(ctx['value'])}\n"
        f"Holding {len(ctx['open_positions'])} ({_mix(ctx['open_positions'])}), each with stop-loss &amp; target.\n"
        f"Strategy: {ctx['strategy']} · {ctx['risk_pct']}% risk/trade · "
        f"stop {ctx['atr_stop']}×ATR / target {ctx['atr_target']}×ATR.\n"
        + (f"Notes:\n{warn_lines}" if warn else "Everything cross-checked. Have a good day.")
    )


# 2) MIDDAY (~12:00) — what's happening so far today
def midday_text(ctx):
    pos = ctx["open_positions"]
    return (
        f"🕛 <b>Midday update — {ctx['date']}</b>\n"
        f"System: {ctx['system']}  |  figures as of last close {ctx['asof']}\n"
        f"Portfolio: <b>{_rupees(ctx['value'])}</b> ({ctx['total_pnl_pct']} overall)\n"
        f"Today so far: {ctx['day_pnl']} · {ctx['trades_today']} trade(s) "
        f"(in {ctx['entries_today']}, out {ctx['exits_today']})\n"
        f"Holding {len(pos)} ({_mix(pos)}):\n{_pos_lines(pos)}\n"
        f"Missed/rejected signals today: {ctx['missed']}"
    )


# 3) PRECLOSE (~15:00) — status just before the 15:30 close
def preclose_text(ctx):
    pos = ctx["open_positions"]
    return (
        f"🔔 <b>Before the close — {ctx['date']}</b>\n"
        f"System: {ctx['system']}\n"
        f"Portfolio: <b>{_rupees(ctx['value'])}</b> ({ctx['total_pnl_pct']} overall)\n"
        f"Day so far: {ctx['day_pnl']} · {ctx['trades_today']} trade(s) today\n"
        f"Realised: {ctx['realised']}  |  Unrealised: {ctx['unrealised']}\n"
        f"Carrying {len(pos)} position(s) overnight ({_mix(pos)}):\n{_pos_lines(pos)}\n"
        f"All stops &amp; targets remain active."
    )


def evening_text(ctx):
    pos = ctx.get("open_positions", [])
    pos_lines = "\n".join(
        f"  • {h['ticker']}{' ['+_METALS[h['ticker']]+']' if h['ticker'] in _METALS else ''}: "
        f"{h['shares']} sh, unrl {('+' if h['unreal_abs']>=0 else '−')}₹{abs(h['unreal_abs']):,.0f}"
        for h in pos) or "  • none"
    n_metal = sum(1 for h in pos if h["ticker"] in _METALS)
    mix_line = f"Asset mix: {len(pos)-n_metal} equity · {n_metal} gold/silver\n" if pos else ""
    bench_lines = "\n".join(f"  • {b['name']}: {b['cagr']}% CAGR, Sharpe {b['sharpe']}"
                            for b in ctx.get("benchmarks", [])) or "  • n/a"
    return (
        f"🌙 <b>Evening report — {ctx['date']}</b>\n"
        f"Mode: <b>{ctx['mode']}</b>  |  System: {ctx['system']}\n"
        f"— Today —\n"
        f"Trades: {ctx['trades_today']} (entries {ctx['entries_today']}, exits {ctx['exits_today']})\n"
        f"Day P&L: <b>{ctx['day_pnl']}</b>\n"
        f"— Portfolio (since {ctx['start']}) —\n"
        f"Value: <b>{_rupees(ctx['value'])}</b>  ({ctx['total_pnl_pct']})\n"
        f"Realised P&L: {ctx['realised']}  |  Unrealised: {ctx['unrealised']}\n"
        f"Est. costs to date: {ctx['costs']}\n"
        f"Closed trades: {ctx['n_closed']}  |  Win rate: {ctx['win_rate']}%  "
        f"| Max drawdown: {ctx['maxdd']}%\n"
        f"Missed/rejected signals today: {ctx.get('missed', 0)}\n"
        f"Open positions ({len(pos)}):\n{mix_line}{pos_lines}\n"
        f"— Benchmarks ({ctx.get('bt_years','3')}y backtest) —\n{bench_lines}\n"
        f"Errors: {ctx.get('errors','none')}"
    )
