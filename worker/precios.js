// Intermediario de precios en vivo (Cloudflare Worker).
// La pagina le pide:  https://TU-WORKER.workers.dev/?t=AAPL,7203.T,CLP=X
// y el Worker le pregunta a Yahoo por cada ticker y devuelve un JSON chico.
// Solo responde a la pagina de GitHub (ORIGENES) para que nadie mas gaste tu cuota.

const ORIGENES = ["https://antoseitz.github.io"];
const MAX_TICKERS = 45;   // el plan gratis permite ~50 consultas externas por pedido

export default {
  async fetch(req) {
    const origen = req.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": ORIGENES.includes(origen) ? origen : ORIGENES[0],
      "Access-Control-Allow-Methods": "GET, OPTIONS",
      "Vary": "Origin",
      "Cache-Control": "no-store",
    };
    if (req.method === "OPTIONS") return new Response(null, { headers: cors });
    if (origen && !ORIGENES.includes(origen)) return new Response("no autorizado", { status: 403, headers: cors });

    const pedidos = (new URL(req.url).searchParams.get("t") || "")
      .split(",").map(s => s.trim())
      .filter(s => /^[A-Za-z0-9.\-=^]{1,20}$/.test(s))
      .slice(0, MAX_TICKERS);

    const datos = {};
    await Promise.all(pedidos.map(async t => { datos[t] = await cotizar(t); }));
    return new Response(JSON.stringify({ hora: Date.now(), datos }), {
      headers: { ...cors, "Content-Type": "application/json" },
    });
  },
};

async function cotizar(t) {
  for (const host of ["query1", "query2"]) {
    try {
      const r = await fetch(
        `https://${host}.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(t)}?interval=5m&range=1d`,
        { headers: { "User-Agent": "Mozilla/5.0", "Accept": "application/json" } });
      if (!r.ok) continue;
      const res = (await r.json())?.chart?.result?.[0];
      const m = res?.meta;
      if (!m || m.regularMarketPrice == null) continue;
      // serie del dia cada 5 min, para dibujar el mini grafico (redondeada para que pese poco)
      const c = res?.indicators?.quote?.[0]?.close || [];
      const dec = m.regularMarketPrice >= 1000 ? 1 : m.regularMarketPrice >= 10 ? 3 : 5;
      return {
        p: m.regularMarketPrice,                              // ultimo precio
        pc: m.chartPreviousClose ?? m.previousClose ?? null,  // cierre anterior
        ts: m.regularMarketTime,                              // hora del ultimo precio (segundos UNIX)
        cur: m.currency,
        v: c.map(x => x == null ? null : +x.toFixed(dec)),
      };
    } catch (e) { /* probar el otro servidor */ }
  }
  return null;
}
