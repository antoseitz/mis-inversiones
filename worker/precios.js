// Intermediario de precios en vivo (Cloudflare Worker).
// La pagina le pide:  https://TU-WORKER.workers.dev/?t=AAPL,7203.T,CLP=X
// y el Worker le pregunta a Yahoo por cada ticker y devuelve un JSON chico.
// Solo responde a la pagina de GitHub (ORIGENES) para que nadie mas gaste tu cuota.

const ORIGENES = ["https://antoseitz.github.io"];
const MAX_TICKERS = 25;   // el plan gratis permite ~50 consultas externas por pedido (y cada ticker puede usar 2)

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
    if (!ORIGENES.includes(origen)) return new Response("no autorizado", { status: 403, headers: cors });

    const params = new URL(req.url).searchParams;
    // modo grafico: ?g=7203.T&r=1y&i=1d  -> velas (para dibujar cualquier bolsa, incluida Asia)
    // modo noticias: ?n=AAPL  -> titulares recientes (Yahoo)
    // modo listas de Yahoo: ?s=day_gainers | most_actives | day_losers  -> las del dia en EE.UU.
    const sc = params.get("s");
    if (sc && LISTAS_YAHOO.includes(sc)) {
      return new Response(JSON.stringify(await listaYahoo(sc)), {
        headers: { ...cors, "Content-Type": "application/json" },
      });
    }
    // modo noticias en espanol (Google News, Chile): ?gn=Falabella
    const gn = params.get("gn");
    if (gn && /^[\p{L}0-9.\-& ]{1,60}$/u.test(gn)) {
      return new Response(JSON.stringify(await noticiasGoogle(gn)), {
        headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "max-age=900" },
      });
    }
    const nt = params.get("n");
    if (nt && /^[A-Za-z0-9.\-=^ ]{1,60}$/.test(nt)) {
      return new Response(JSON.stringify(await noticias(nt)), {
        headers: { ...cors, "Content-Type": "application/json" },
      });
    }
    const g = params.get("g");
    if (g && /^[A-Za-z0-9.\-=^]{1,20}$/.test(g)) {
      const r = RANGOS[params.get("r")] ? params.get("r") : "1y";
      const i = RANGOS[r].includes(params.get("i")) ? params.get("i") : RANGOS[r][0];
      return new Response(JSON.stringify(await velas(g, r, i)), {
        headers: { ...cors, "Content-Type": "application/json" },
      });
    }

    const pedidos = (params.get("t") || "")
      .split(",").map(s => s.trim())
      .filter(s => /^[A-Za-z0-9.\-=^]{1,20}$/.test(s))
      .map(s => s.toUpperCase())
      .filter((s, i, a) => a.indexOf(s) === i)
      .slice(0, MAX_TICKERS);

    const datos = {};
    await Promise.all(pedidos.map(async t => { datos[t] = await cotizar(t); }));
    return new Response(JSON.stringify({ hora: Date.now(), datos }), {
      headers: { ...cors, "Content-Type": "application/json" },
    });
  },
};

// rango -> intervalos permitidos (el primero es el por defecto)
const RANGOS = { "1d": ["5m", "15m"], "5d": ["15m", "60m"], "1mo": ["60m", "1d"], "6mo": ["1d"], "1y": ["1d"], "5y": ["1wk"] };

const LISTAS_YAHOO = ["day_gainers", "most_actives", "day_losers"];
async function listaYahoo(id) {
  for (const host of ["query1", "query2"]) {
    try {
      const resp = await fetch(
        `https://${host}.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds=${id}&count=100&formatted=false&lang=en-US&region=US`,
        { headers: { "User-Agent": "Mozilla/5.0", "Accept": "application/json" } });
      if (!resp.ok) continue;
      const q = (await resp.json())?.finance?.result?.[0]?.quotes || [];
      if (!q.length) continue;
      return { id, hora: Date.now(), acciones: q.map(x => ({
        t: x.symbol, n: x.shortName || x.longName || "", p: x.regularMarketPrice,
        d: x.regularMarketChangePercent, vol: x.regularMarketVolume, vp: x.averageDailyVolume3Month,
        cap: x.marketCap })).filter(x => x.t) };
    } catch (e) { /* probar el otro servidor */ }
  }
  return { id, acciones: [] };
}

async function noticiasGoogle(q) {
  try {
    const url = `https://news.google.com/rss/search?q=${encodeURIComponent(q)}&hl=es-419&gl=CL&ceid=CL:es-419`;
    const xml = await (await fetch(url, { headers: { "User-Agent": "Mozilla/5.0" } })).text();
    const limpiar = s => (s || "").replace(/<!\[CDATA\[|\]\]>/g, "").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").trim();
    const items = [...xml.matchAll(/<item>([\s\S]*?)<\/item>/g)].slice(0, 15).map(m => {
      const x = m[1], tag = t => limpiar((x.match(new RegExp(`<${t}[^>]*>([\\s\\S]*?)<\\/${t}>`)) || [])[1]);
      const fuente = tag("source"), titulo = tag("title").replace(new RegExp(` - ${fuente.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`), "");
      return { titulo, link: tag("link"), fuente, ts: Math.round(new Date(tag("pubDate")).getTime() / 1000) || null };
    });
    return items;
  } catch (e) { return []; }
}

async function noticias(q) {
  for (const host of ["query1", "query2"]) {
    try {
      const resp = await fetch(
        `https://${host}.finance.yahoo.com/v1/finance/search?q=${encodeURIComponent(q)}&quotesCount=0&newsCount=8`,
        { headers: { "User-Agent": "Mozilla/5.0", "Accept": "application/json" } });
      if (!resp.ok) continue;
      const n = (await resp.json())?.news || [];
      return n.map(x => ({ titulo: x.title, fuente: x.publisher, link: x.link, ts: x.providerPublishTime }))
              .filter(x => x.titulo && /^https:\/\//.test(x.link || ""));
    } catch (e) { /* probar el otro servidor */ }
  }
  return [];
}

async function velas(t, r, i) {
  for (const host of ["query1", "query2"]) {
    try {
      const resp = await fetch(
        `https://${host}.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(t)}?interval=${i}&range=${r}`,
        { headers: { "User-Agent": "Mozilla/5.0", "Accept": "application/json" } });
      if (!resp.ok) continue;
      const res = (await resp.json())?.chart?.result?.[0];
      if (!res?.timestamp) continue;
      const q = res.indicators?.quote?.[0] || {};
      return { t: res.timestamp, o: q.open, h: q.high, l: q.low, c: q.close, v: q.volume,
               cur: res.meta?.currency, tz: res.meta?.exchangeTimezoneName, pc: res.meta?.chartPreviousClose };
    } catch (e) { /* probar el otro servidor */ }
  }
  return null;
}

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
        vol: m.regularMarketVolume ?? null,                   // volumen transado hoy (hasta ahora)
        v: c.map(x => x == null ? null : +x.toFixed(dec)),
      };
    } catch (e) { /* probar el otro servidor */ }
  }
  return null;
}
