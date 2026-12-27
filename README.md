# Bot de extremos de Bollinger (futuros USDT de BingX)

Opera solo, con las reglas de `estrategia.py`, y avisa por Telegram. Arranca en **demo** (dinero virtual VST); con `MODO=real` usa dinero real.

A 27/12/2026, `validar.py` no había elegido ninguna combinación: no hay ventaja demostrada.

## Puesta en marcha
1. **API key de BingX** (API Management): permiso de lectura y de trading de futuros perpetuos. **Sin retiradas ni transferencias.** Nunca la subas a GitHub.
2. Sube al repositorio privado `main.py`, `operador.py`, `estrategia.py`, `requirements.txt` y `Dockerfile`.
3. En Railway, variables: `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`, `BINGX_API_KEY`, `BINGX_API_SECRET`, `MODO=demo`.
4. En la demo de BingX comprueba que cada posición tiene **stop y objetivo** y que el tamaño es el esperado.
5. Para dinero real: pasa USDT a la cuenta de futuros perpetuos y cambia a `MODO=real`.

## Qué hace para limitar daños
- Entra a mercado con stop y objetivo puestos en BingX (precio de marca). Si el stop no aparece, cierra la posición.
- Calcula el tamaño para perder cerca de `RIESGO_USDT` en el stop. Un salto de precio puede hacer perder más.
- Margen aislado. No abre dos posiciones en la misma moneda ni toca las que abras a mano.
- Cierra a las 48 velas, como el backtest.
- Al perder `MAX_PERDIDA_DIA_USDT` en el día (UTC, incluye lo que operes a mano) no abre más. Las ya abiertas siguen con su stop.
- Si quitas a mano el stop de una posición del bot, la cierra.

**Para pararlo:** detén el servicio en Railway. Las posiciones abiertas conservan su stop y objetivo en BingX, pero ya no se cierran por tiempo.

Ejecuta **una sola copia** del bot por cuenta.

## Variables opcionales
| Variable | Por defecto | Para qué |
|---|---|---|
| `TIMEFRAME` | `15m` | `3m`, `5m`, `15m`… |
| `CONFIRMACION` | `maximo` | `actual` (entra en el extremo, como el bot anterior), `maximo` o `suave` |
| `RIESGO_USDT` | `1` | Pérdida prevista por operación |
| `MAX_NOCIONAL_USDT` | `100` | Tamaño máximo de una posición |
| `MAX_POSICIONES` | `3` | Posiciones abiertas a la vez |
| `MAX_PERDIDA_DIA_USDT` | `5` | Freno diario |
| `APALANCAMIENTO` | `3` | Apalancamiento |
| `MAX_VELAS` | `48` | Cierre por tiempo |
| `MONEDAS` | `40` | Solo las más líquidas |

También valen `BB_LEN`, `BB_MULT`, `RSI_ALTO`, `RSI_BAJO`, `VOL_MIN`, `MARGEN_ATR`, `RATIO`, `MIN_VOL_24H` y `EXCLUIR` (ver `estrategia.py`).
