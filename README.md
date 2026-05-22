# Bot RSI cruce 50 + EMA 200 (Binance USDT-M Futures)

Bot en Python que replica la estrategia de TradingView: cruce de RSI en 50, filtro EMA 200, salida por cruce contrario, stop ATR y trailing ATR.

Un **proceso por par y timeframe** (por ejemplo BNB 4h y AAVE 1d en terminales separadas).

## Requisitos

- Python 3.11+
- Cuenta Binance con **Futures** y API key con permiso de trading
- Para pruebas: [Binance Demo Trading](https://demo.binance.com) y claves de Futures demo

## Instalación

```powershell
cd c:\Users\Yonex\OneDrive\Desktop\bots
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuración

1. Copia un ejemplo de entorno:

```powershell
copy env.example.bnb4h .env.bnb4h
copy env.example.aave1d .env.aave1d
```

2. Edita el `.env` con tus claves (nunca las subas a git).

| Variable | Descripción |
|----------|-------------|
| `BINANCE_USE_DEMO` | `true` → `demo-fapi.binance.com` vía ccxt demo |
| `SYMBOL` | Par, ej. `BNBUSDT` |
| `INTERVAL` | Vela: `4h`, `1d`, etc. |
| `CAPITAL_PCT` | % de la base de equity de este bot por operación |
| `BOT_ALLOCATED_CAPITAL_USDT` | Capital fijo del bot (ej. `1000`). Si está definido, el sizing **no** usa el saldo total de la cuenta |
| `BOT_WALLET_SHARE_PCT` | Solo si **no** hay capital asignado: % del saldo total de la cuenta; con capital asignado suele ser `100` |
| `DRY_RUN` | `true` = solo logs, sin órdenes |

### Capital fijo por bot (varios bots en la misma cuenta)

Con **10 000 USDT** en demo y quieres **1 000 USDT por moneda/bot**:

```env
BOT_ALLOCATED_CAPITAL_USDT=1000
BOT_WALLET_SHARE_PCT=100
CAPITAL_PCT=100
```

Cada trade usa hasta `1000 × 100% × 100% = 1000 USDT` de notional (limitado al saldo real si la cuenta no alcanza).

Para usar **10% del capital asignado** por trade (como `qtyPctEquity=10` en Pine sobre 1k):

```env
BOT_ALLOCATED_CAPITAL_USDT=1000
CAPITAL_PCT=10
```

→ ~**100 USDT** de notional por operación, aunque la cuenta tenga 10k.

Sin `BOT_ALLOCATED_CAPITAL_USDT`, el comportamiento anterior se mantiene: base = saldo de la cuenta × `BOT_WALLET_SHARE_PCT`.

### API keys demo

1. Entra en [demo.binance.com](https://demo.binance.com)
2. Activa **Demo Trading** → **Futures**
3. Crea API key (Futures, trade habilitado)
4. Pon `BINANCE_USE_DEMO=true` y las claves en tu `.env`

### Producción

- Claves **distintas** a demo
- `BINANCE_USE_DEMO=false`
- Empieza con `CAPITAL_PCT` bajo (p. ej. 5–10)

## Ejecución

Primero valida señales sin operar:

```powershell
# En .env: DRY_RUN=true
.\scripts\run.ps1 -EnvFile .env.bnb4h
```

Cuando coincida con TradingView en velas cerradas:

```powershell
# DRY_RUN=false
.\scripts\run.ps1 -EnvFile .env.aave1d
```

O directamente:

```powershell
python -m runner.main --env .env.bnb4h
```

## Dos pares a la vez

| Terminal | Comando |
|----------|---------|
| 1 | `.\scripts\run.ps1 -EnvFile .env.bnb4h` |
| 2 | `.\scripts\run.ps1 -EnvFile .env.aave1d` |

Cada instancia usa su propio `STATE_FILE`.

## Journal y dashboard

Cada bot escribe un **journal** al abrir/cerrar trades:

```text
state/bnbusdt_4h.json      # estado operativo
state/journal_bnbusdt_4h.jsonl   # historial (opens/closes + PnL)
```

El runner no cambia la estrategia; solo registra eventos para métricas.

**Dashboard** (métricas estilo TradingView: P&L, drawdown, trades, win rate, profit factor):

```powershell
pip install streamlit
streamlit run dashboard/app.py
```

Abre `http://localhost:8501`. Elige el bot en la barra lateral. Con `DRY_RUN=true` también se registran trades simulados (puedes filtrarlos en el dashboard).

## Estrategia (resumen)

- **Long:** RSI cruza por encima de 50 y `close > EMA200` (si filtro activo)
- **Short:** RSI cruza por debajo de 50 y `close < EMA200`
- **Salida:** cruce contrario del RSI (opcional)
- **Riesgo:** SL = entrada ± `SL_MULT × ATR`; trailing activado tras `TRAIL_OFFSET × ATR` con distancia `TRAIL_MULT × ATR`

Las señales se evalúan solo en **velas cerradas** (penúltima vela del dataframe).

## Limitaciones vs backtest TV

- Comisiones y slippage reales en demo/live
- **Funding** en perpetuos no está en el Pine
- El trailing se gestiona con órdenes `STOP_MARKET` actualizadas; puede diferir ligeramente del motor `strategy.exit` de TradingView
- Latencia y rechazos de orden afectan pares con muchos trades (ej. BNB 4h)

## Estructura

```
config/       settings desde .env
strategy/     indicadores y señales
exchange/     cliente ccxt Binance USDT-M
runner/       bucle principal
state/        JSON por instancia
scripts/      run.ps1
```

## Checklist antes de dinero real

1. `DRY_RUN=true` 24–48 h y comparar con gráfico TV
2. Demo con `DRY_RUN=false` varias semanas (recomendado: AAVE 1d primero)
3. `CAPITAL_PCT` bajo y apalancamiento `LEVERAGE=1`
4. IP whitelist en la API key





instalacion
cd c:\Users\Yonex\OneDrive\Desktop\bots
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

ejecutar un bot y u otro 
cd c:\Users\Yonex\OneDrive\Desktop\bots
.\.venv\Scripts\Activate.ps1
.\scripts\run.ps1 -EnvFile .env.bnb4h
.\scripts\run.ps1 -EnvFile .env.aave1d




Dashboard
cd c:\Users\Yonex\OneDrive\Desktop\bots
.\.venv\Scripts\Activate.ps1
pip install streamlit   # si aún no está
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py