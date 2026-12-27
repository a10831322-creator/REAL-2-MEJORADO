"""Ejecuta las señales en futuros de BingX (demo VST o dinero real).
El stop y el objetivo quedan puestos en el exchange: protegen aunque el bot se caiga."""
import asyncio
import logging
import re

import ccxt.async_support as ccxt

import estrategia as est

RIESGO_USDT     = est.env("RIESGO_USDT", 1.0)           # pérdida prevista si salta el stop
MAX_NOCIONAL    = est.env("MAX_NOCIONAL_USDT", 100.0)   # tamaño máximo de una posición
MAX_POSICIONES  = est.env("MAX_POSICIONES", 3)          # cuenta también las abiertas a mano
MAX_PERDIDA_DIA = est.env("MAX_PERDIDA_DIA_USDT", 5.0)  # al llegar, no abre más hasta mañana (UTC)
APALANCAMIENTO  = est.env("APALANCAMIENTO", 3)
MAX_VELAS       = est.env("MAX_VELAS", 48)              # cierre por tiempo, como en el backtest
COSTE           = 0.0016   # ida y vuelta: comisión 0,05 % + deslizamiento 0,03 % por lado
MAX_DERIVA      = 0.25     # no entra si el precio ya se movió 1/4 del riesgo desde la señal
PREFIJO         = "bbx"    # marca las órdenes de entrada del bot
TIPOS_PNL       = ("REALIZED_PNL", "TRADING_FEE", "FUNDING_FEE", "INSURANCE_CLEAR", "ADL")
DIA             = 86_400_000
log = logging.getLogger("bot")


def tamano(precio, stop):
    """Cantidad que pierde RIESGO_USDT en el stop (con costes), sin pasar de MAX_NOCIONAL."""
    return min(RIESGO_USDT / (abs(precio - stop) + precio * COSTE), MAX_NOCIONAL / precio)


class Operador:
    def __init__(self, ex, tf_ms, avisar):
        self.ex, self.tf_ms, self.avisar = ex, tf_ms, avisar
        self.hedged = False
        self.mias = {}      # (símbolo, lado) -> (hora de entrada, cantidad), o None si no es del bot
        self.motivos = {}   # por qué se mandó cerrar cada posición
        self.dia_parado = None

    async def iniciar(self):
        """Comprueba las claves y devuelve el saldo libre de futuros."""
        await self.ex.load_markets()
        self.hedged = (await self.ex.fetch_position_mode())["hedged"]
        saldo = await self.ex.fetch_balance()
        return ", ".join(f"{v:.2f} {k}" for k, v in saldo["free"].items() if v) or "0"

    # ---------- consultas ----------
    async def posiciones(self):
        """{(símbolo, +1 long | -1 short): posición} de todo lo abierto en la cuenta."""
        abiertas = {}
        for p in await self.ex.fetch_positions():
            cantidad = p["contracts"] or 0
            if cantidad:
                corto = p["side"] == "short" or cantidad < 0
                abiertas[p["symbol"], -1 if corto else 1] = p
        return abiertas

    async def protecciones(self, simbolo, lado):
        """Stops y objetivos pendientes que cerrarían esa posición."""
        cierre, nombre = ("sell", "LONG") if lado == 1 else ("buy", "SHORT")
        return [o for o in await self.ex.fetch_open_orders(simbolo)
                if o["side"] == cierre
                and o["info"].get("positionSide") in (nombre, "BOTH", None)
                and str(o["info"].get("type")).startswith(("STOP", "TAKE_PROFIT", "TRAILING"))]

    async def tiene_stop(self, simbolo, lado):
        for _ in range(3):                      # BingX puede tardar en mostrarlo
            ordenes = await self.protecciones(simbolo, lado)
            if any(o["info"]["type"].startswith(("STOP", "TRAILING")) for o in ordenes):
                return True
            await asyncio.sleep(1)
        return False

    async def resultado_hoy(self, abiertas):
        """USDT del día (UTC): cerrado, comisiones, funding y lo flotante."""
        ahora = self.ex.milliseconds()
        r = await self.ex.swapV2PrivateGetUserIncome({"startTime": ahora - ahora % DIA, "limit": 1000})
        cerrado = sum(float(x["income"]) for x in r.get("data") or [] if x["incomeType"] in TIPOS_PNL)
        return cerrado + sum(p["unrealizedPnl"] or 0 for p in abiertas.values())

    async def origen(self, simbolo, lado):
        """Tras un reinicio: (hora, cantidad) si esa posición la abrió el bot; si no, None."""
        entrada, nombre = ("buy", "LONG") if lado == 1 else ("sell", "SHORT")
        ordenes = await self.ex.fetch_orders(simbolo, since=self.ex.milliseconds() - 6 * DIA)
        for o in sorted(ordenes, key=lambda o: o["timestamp"], reverse=True):
            if (o["side"] == entrada and o["filled"]
                    and o["info"].get("positionSide") in (nombre, "BOTH", None)):
                mia = (o["clientOrderId"] or "").lower().startswith(PREFIJO)
                return (o["timestamp"], o["filled"]) if mia else None
        return None

    # ---------- órdenes ----------
    async def cerrar(self, simbolo, lado, cantidad, motivo):
        try:
            await self.ex.create_order(simbolo, "market", "sell" if lado == 1 else "buy", cantidad,
                                       None, {"hedged": self.hedged, "reduceOnly": True})
            self.motivos[simbolo, lado] = motivo
        except ccxt.BaseError as e:
            await self.avisar(f"🚨 NO SE PUDO CERRAR {simbolo} ({motivo}). Revísala en BingX. "
                              f"{type(e).__name__}: {str(e)[:150]}")

    async def vigilar(self):
        """Cierra por tiempo, cierra lo que se quede sin stop y limpia órdenes sobrantes."""
        abiertas = await self.posiciones()
        for clave in [c for c in self.mias if c not in abiertas]:
            if self.mias.pop(clave):            # era del bot y ya está cerrada
                simbolo, lado = clave
                for o in await self.protecciones(simbolo, lado):
                    try:
                        await self.ex.cancel_order(o["id"], simbolo)
                    except ccxt.OrderNotFound:  # BingX ya la había cancelado
                        pass
                motivo = self.motivos.pop(clave, "stop u objetivo")
                hoy = await self.resultado_hoy(abiertas)
                await self.avisar(f"⏹ Cerrada {simbolo} ({motivo}). Hoy: {hoy:+.2f} USDT")
        for (simbolo, lado), p in abiertas.items():
            try:
                if (simbolo, lado) not in self.mias:
                    self.mias[simbolo, lado] = await self.origen(simbolo, lado)
                if not self.mias[simbolo, lado]:
                    continue                    # posición tuya: el bot no la toca
                entrada, cantidad = self.mias[simbolo, lado]
                cantidad = min(cantidad, abs(p["contracts"]))
                if self.ex.milliseconds() // self.tf_ms - entrada // self.tf_ms >= MAX_VELAS:
                    await self.cerrar(simbolo, lado, cantidad, "tiempo máximo")
                elif not await self.tiene_stop(simbolo, lado):
                    await self.cerrar(simbolo, lado, cantidad, "⚠️ no tenía stop")
            except ccxt.BaseError as e:
                log.warning("Vigilando %s: %s", simbolo, e)
        return abiertas

    async def abrir(self, simbolo, lado, cierre, stop, objetivo, t_vela):
        """Entrada a mercado con stop y objetivo adjuntos. True si queda abierta y protegida."""
        ex = self.ex
        try:
            abiertas = await self.posiciones()
            if len(abiertas) >= MAX_POSICIONES or any(s == simbolo for s, _ in abiertas):
                return False
            if await self.resultado_hoy(abiertas) <= -MAX_PERDIDA_DIA:
                if self.dia_parado != ex.milliseconds() // DIA:
                    self.dia_parado = ex.milliseconds() // DIA
                    await self.avisar("🛑 Límite de pérdida diaria: no abro más hasta las 00:00 UTC")
                return False
            if simbolo not in ex.markets:           # moneda listada después de arrancar
                await ex.load_markets(True)
            mercado = ex.market(simbolo)
            if await ex.fetch_open_orders(simbolo):
                return False
            precio = (await ex.fetch_ticker(simbolo))["last"]
            if (lado * (precio - stop) <= 0 or lado * (objetivo - precio) <= 0
                    or abs(precio - cierre) > MAX_DERIVA * abs(cierre - stop)):
                log.info("%s: el precio ya se ha movido, no entro", simbolo)
                return False
            if abs(precio - stop) / precio > 0.5 / APALANCAMIENTO:
                log.info("%s: stop demasiado cerca de la liquidación", simbolo)
                return False
            cantidad = float(ex.amount_to_precision(simbolo, tamano(precio, stop)))
            minimo = mercado["limits"]
            if (cantidad < (minimo["amount"]["min"] or 0)
                    or cantidad * precio < (minimo["cost"]["min"] or 0)):
                log.info("%s: con este riesgo no llega al mínimo de BingX", simbolo)
                return False
            if (await ex.fetch_margin_mode(simbolo))["marginMode"] != "isolated":
                await ex.set_margin_mode("isolated", simbolo)
            lado_apal = ("LONG" if lado == 1 else "SHORT") if self.hedged else "BOTH"
            await ex.set_leverage(APALANCAMIENTO, simbolo, {"side": lado_apal})
        except ccxt.BaseError as e:
            await self.avisar(f"⚠️ {simbolo}: no se abre. {type(e).__name__}: {str(e)[:150]}")
            return False

        base = re.sub("[^a-z0-9]", "", mercado["base"].lower())
        error = None
        try:
            await ex.create_order(simbolo, "market", "buy" if lado == 1 else "sell", cantidad, None, {
                "hedged": self.hedged, "clientOrderId": f"{PREFIJO}{t_vela // 1000}{base}"[:40],
                "stopLoss": {"triggerPrice": stop}, "takeProfit": {"triggerPrice": objetivo}})
        except ccxt.BaseError as e:
            error = e   # con un corte de red puede haberse ejecutado: manda lo que diga la cuenta

        for _ in range(3):
            await asyncio.sleep(1)
            posicion = (await self.posiciones()).get((simbolo, lado))
            if posicion:
                break
        else:
            motivo = f"{type(error).__name__}: {str(error)[:150]}" if error else "no aparece la posición"
            await self.avisar(f"⚠️ {simbolo}: la entrada no se confirmó ({motivo})")
            return False
        cantidad = abs(posicion["contracts"])
        self.mias[simbolo, lado] = (ex.milliseconds(), cantidad)
        if not await self.tiene_stop(simbolo, lado):
            await self.cerrar(simbolo, lado, cantidad, "⚠️ BingX no puso el stop")
            return False
        await self.avisar(
            f"{'🟢 LONG' if lado == 1 else '🔴 SHORT'} {simbolo} · {cantidad:g} a ~{precio:g}\n"
            f"Stop {ex.price_to_precision(simbolo, stop)} · objetivo "
            f"{ex.price_to_precision(simbolo, objetivo)} · riesgo ~"
            f"{cantidad * (abs(precio - stop) + precio * COSTE):.2f} USDT")
        return True
