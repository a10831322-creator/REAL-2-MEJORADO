"""Bot de extremos de Bollinger en futuros USDT de BingX: opera en demo (VST) o con dinero real.
Usa las mismas reglas que backtest.py y validar.py (estrategia.py)."""
import asyncio
import html
import logging
import time

import aiohttp
import ccxt.async_support as ccxt

import estrategia as est
import operador as op

TOKEN     = est.env("TELEGRAM_TOKEN", "")
CHAT_ID   = est.env("TELEGRAM_CHAT_ID", "")
API_KEY   = est.env("BINGX_API_KEY", "")
SECRET    = est.env("BINGX_API_SECRET", "")
MODO      = est.env("MODO", "demo").strip().lower()   # "demo" (dinero virtual) o "real"
TIMEFRAME = est.env("TIMEFRAME", "15m")
ENTRADA   = est.CONFIRMACION                          # "actual", "maximo" o "suave"
MONEDAS   = est.env("MONEDAS", 40)                    # las más líquidas, como en validar.py

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")


async def telegram(http, texto):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    datos = {"chat_id": CHAT_ID, "text": texto, "parse_mode": "HTML"}
    for _ in range(3):
        try:
            async with http.post(url, json=datos, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status == 200:
                    return True
                cuerpo = await r.json(content_type=None)
                if r.status == 429:               # demasiados mensajes: esperar
                    await asyncio.sleep(cuerpo.get("parameters", {}).get("retry_after", 5))
                    continue
                log.error("Telegram %s: %s", r.status, cuerpo.get("description"))
                return False
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            log.warning("Telegram: %s", type(e).__name__)   # sin imprimir la URL (lleva el token)
            await asyncio.sleep(3)
    return False


async def senales(datos, tf_ms):
    """Señales de la vela que acaba de cerrar, la más extrema primero."""
    apertura = (datos.milliseconds() // tf_ms - 1) * tf_ms
    turno = asyncio.Semaphore(4)

    async def una(simbolo):
        async with turno:
            try:
                velas = await datos.fetch_ohlcv(simbolo, TIMEFRAME, limit=300)
            except ccxt.BaseError as e:
                log.warning("%s: %s", simbolo, e)
                return None
        velas = [v for v in velas if v[0] <= apertura]      # solo velas cerradas
        if len(velas) <= est.INICIO or velas[-1][0] != apertura:
            return None
        ind, t = est.indicadores(velas), len(velas) - 1
        if ENTRADA == "actual":
            lado, k = est.extremo(ind, t, 0.0), t
        else:
            lado, k = est.entrada(velas, ind, t, ENTRADA) or (0, t)
        if not lado:
            return None
        stop, objetivo = est.niveles(velas, ind, k, t, lado)
        return abs(ind[0][k]), (simbolo, lado, velas[t][4], stop, objetivo, apertura)

    simbolos = (await est.monedas(datos))[:MONEDAS]
    res = [r for r in await asyncio.gather(*map(una, simbolos)) if r]
    log.info("Escaneadas %d monedas · %d señales", len(simbolos), len(res))
    return [s for _, s in sorted(res, key=lambda r: -r[0])]


async def main():
    if not (TOKEN and CHAT_ID and API_KEY and SECRET):
        raise SystemExit("Faltan TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, BINGX_API_KEY o BINGX_API_SECRET")
    if MODO not in ("demo", "real") or ENTRADA not in ("actual", "maximo", "suave"):
        raise SystemExit("MODO debe ser demo o real; CONFIRMACION: actual, maximo o suave")
    datos = ccxt.bingx({"enableRateLimit": True, "options": {"defaultType": "swap"}})   # precios
    cuenta = ccxt.bingx({"enableRateLimit": True, "options": {"defaultType": "swap"},
                         "apiKey": API_KEY, "secret": SECRET})
    cuenta.set_sandbox_mode(MODO == "demo")
    tf_ms = datos.parse_timeframe(TIMEFRAME) * 1000
    try:
        async with aiohttp.ClientSession() as http:
            async def avisar(texto):
                log.info(texto)
                return await telegram(http, f"[{MODO.upper()}] {html.escape(texto)}")

            bot = op.Operador(cuenta, tf_ms, avisar)
            try:
                saldo = await bot.iniciar()
            except ccxt.BaseError as e:
                await avisar(f"No pude entrar en la cuenta de BingX: {type(e).__name__}: {str(e)[:200]}")
                raise SystemExit("Revisa la API key, el secreto y sus permisos")
            if not await avisar(
                    f"🤖 Bot activo{' · ⚠️ DINERO REAL' if MODO == 'real' else ''}\n"
                    f"{TIMEFRAME} · entrada {ENTRADA} · riesgo {op.RIESGO_USDT:g} USDT · "
                    f"máx {op.MAX_POSICIONES} posiciones · límite diario {op.MAX_PERDIDA_DIA:g} USDT\n"
                    f"Saldo libre: {saldo}"):
                raise SystemExit("No se pudo escribir en Telegram: revisa token y chat id")

            ultima = datos.milliseconds() // tf_ms   # la vela ya cerrada al arrancar no se opera
            ultimo_fallo = 0.0
            while True:
                try:
                    await bot.vigilar()              # cada minuto
                    vela = datos.milliseconds() // tf_ms
                    if vela != ultima:               # al cerrar cada vela
                        ultima = vela
                        for senal in await senales(datos, tf_ms):
                            await bot.abrir(*senal)
                except Exception as e:
                    log.exception("Fallo en el ciclo")
                    if time.time() - ultimo_fallo > 3600:    # como mucho un aviso por hora
                        ultimo_fallo = time.time()
                        await avisar(f"⚠️ Fallo: {type(e).__name__}: {str(e)[:150]}")
                await asyncio.sleep(60 - time.time() % 60 + 5)
    finally:
        await datos.close()
        await cuenta.close()


if __name__ == "__main__":
    asyncio.run(main())
