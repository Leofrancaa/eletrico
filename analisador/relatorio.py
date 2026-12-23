"""Geração do relatório (HTML autocontido + XLSX)."""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
from collections import Counter, defaultdict
from pathlib import Path

from . import DESENVOLVIDO_POR, IDEALIZADO_POR, __version__
from . import parametros
from .i18n import atual, campo, categoria, nome_parametro, t
from .avaliacao import ItemAvaliado, acoes_ta, clausulas_gerais, indicadores, info_checklist
from .extracao import detectar_fornecedor
from .regras import (CONFORME, EVIDENCIA_INSUFICIENTE, NAO_APLICAVEL, NAO_CONFORME, REQUER_DOCUMENTO,
                     REQUER_INSPECAO, REVISAO, CARACTERISTICA_EN, Contexto, medir_idioma)

ROTULO = {
    CONFORME: "Compliant", NAO_CONFORME: "Non-compliant", EVIDENCIA_INSUFICIENTE: "Not identified",
    REVISAO: "Human review", REQUER_DOCUMENTO: "Document required", REQUER_INSPECAO: "Inspection required",
    NAO_APLICAVEL: "Not applicable",
}
# mesma paleta de status da interface
COR = {
    CONFORME: "#1E8A5A", NAO_CONFORME: "#C8322B", EVIDENCIA_INSUFICIENTE: "#C47512", REVISAO: "#6B5BD6",
    REQUER_DOCUMENTO: "#7C8698", REQUER_INSPECAO: "#AAB2C0", NAO_APLICAVEL: "#D6DBE3",
}
ACAO = {NAO_CONFORME: "Send to the ART team", EVIDENCIA_INSUFICIENTE: "Send to the ART team for verification"}
CONFIANCA = {"alta": "high", "media": "medium", "baixa": "low"}
ORIGEM = {"regra": "rule", "ia": "AI", "classificacao": "classification"}
VERIFICACAO = {"regra": "rule", "termos": "text search", "ia": "AI / human", "documento": "document", "campo": "on site"}
SEVERIDADE = {"Critical": "Critical", "High": "High", "Medium": "Medium", "Low": "Low"}
ORDEM = [NAO_CONFORME, EVIDENCIA_INSUFICIENTE, CONFORME, REVISAO, REQUER_DOCUMENTO, REQUER_INSPECAO, NAO_APLICAVEL]
MAX_RECORTES = 2

e = html.escape

CSS = """
:root{--ink:#18202F;--mut:#5A6476;--line:#D8DFE9;--soft:#F4F6FA;--paper:#fff;--accent:#2F6FED;--navy:#16213A;
  --nc:#C8322B;--ei:#C47512;--ok:#1E8A5A}
*{box-sizing:border-box}
body{margin:0;font:14px/1.5 "Segoe UI","Microsoft YaHei",system-ui,-apple-system,Roboto,sans-serif;color:var(--ink);background:var(--soft);
  -webkit-print-color-adjust:exact;print-color-adjust:exact}
main{max-width:1080px;margin:0 auto;padding:28px 24px 48px;background:var(--paper);min-height:100vh}
h1,h2,.num,.kpi b,.issue .n{font-family:"Bahnschrift","DIN Alternate","Segoe UI","Microsoft YaHei",system-ui,sans-serif}
h1{font-size:24px;font-weight:600;margin:0}
h2{font-size:19px;font-weight:600;margin:40px 0 2px}
.sub{margin:0 0 14px;color:var(--mut);font-size:13px}
.mut{color:var(--mut)}
.topo{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:14px}
.btn{font:600 13px/1 "Segoe UI",system-ui,sans-serif;border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:6px;padding:9px 14px;cursor:pointer}
.btn:hover{border-color:var(--accent);color:var(--accent)}
.btn.prim{background:var(--accent);border-color:var(--accent);color:#fff}
.btn.prim:hover{background:#2459C4;color:#fff}
/* carimbo (title block) */
.carimbo{display:grid;grid-template-columns:2.2fr 1.6fr .6fr 1fr;border:1.5px solid var(--navy);border-radius:4px;margin-bottom:18px}
.carimbo>div{padding:7px 12px;border-right:1px solid var(--line);min-width:0}
.carimbo>div:nth-child(4){border-right:0}
.carimbo .rod{grid-column:1/-1;border-top:1px solid var(--line);border-right:0;display:flex;flex-wrap:wrap;gap:4px 24px;font-size:12px;color:var(--mut);background:var(--soft)}
.carimbo label{display:block;font-size:11px;color:var(--mut)}
.carimbo b{display:block;font-weight:600;font-size:14px;overflow-wrap:anywhere}
.veredito{border-radius:8px;padding:14px 18px;font-size:16px;font-weight:600;margin-bottom:14px;border:1px solid;border-left-width:6px}
.veredito small{display:block;font-size:13px;font-weight:400;margin-top:2px}
.v-nc{background:#FDF1F0;border-color:#F3C9C5;border-left-color:var(--nc);color:#8F1F19}
.v-ei{background:#FEF6EA;border-color:#F2D8B0;border-left-color:var(--ei);color:#7F4A0A}
.v-ok{background:#EDF8F2;border-color:#B9E2CB;border-left-color:var(--ok);color:#135C3B}
.kpis{display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:10px}
.kpi{border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.kpi b{display:block;font-size:32px;line-height:1.1;font-weight:600}.kpi span{font-size:13px;color:var(--mut)}
.acao{display:block;margin-top:10px;padding-top:8px;border-top:1px dashed var(--line);font-size:12.5px;font-weight:600;font-style:normal}
.bar{display:flex;height:12px;border-radius:6px;overflow:hidden;margin:16px 0 6px;gap:2px}.bar div{height:100%}
.leg{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:12.5px;color:#344054}
.leg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.fora{font-size:12.5px;color:var(--mut);margin-top:6px}
.aviso{font-size:12.5px;color:#7F4A0A;background:#FEF6EA;border-radius:6px;padding:8px 12px;margin-top:12px}
/* problemas */
.issue{border:1px solid var(--line);border-left:4px solid var(--nc);border-radius:8px;padding:14px 16px;margin:10px 0;display:grid;grid-template-columns:34px 1fr;gap:0 10px;break-inside:avoid}
.issue .n{font-size:22px;font-weight:700;color:var(--nc);line-height:1.15}
.issue h3{margin:0;font-size:15.5px;line-height:1.35}
.badge{display:inline-block;font-size:11px;font-weight:700;padding:1px 8px;border-radius:999px;background:var(--nc);color:#fff;margin-right:8px;vertical-align:2px}
.fx{display:grid;grid-template-columns:76px 1fr;gap:4px 10px;margin:10px 0 0;font-size:13.5px}
.fx dt{color:var(--mut);font-size:12.5px;padding-top:1px}.fx dd{margin:0}
.fx .f{color:#8F1F19;font-weight:600}
.recortes{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0 0}
.recortes figure{margin:0;border:1px solid var(--line);border-radius:6px;overflow:hidden;flex:0 1 calc(50% - 5px);min-width:240px;background:#fff}
.recortes img{display:block;width:100%;height:auto}
.recortes figcaption{font-size:11.5px;color:var(--mut);padding:3px 8px;border-top:1px solid var(--line);background:var(--soft)}
.onde{margin:8px 0 0;font-size:12.5px;color:var(--mut)}
.issue details{border:0;margin:4px 0 0}.issue summary{padding:0;font-size:12.5px;font-weight:600;color:var(--mut)}
.issue details>div{padding:6px 0 0}
.indicio{margin-top:8px;border:1px solid #D5D0F2;border-left:4px solid #6B5BD6;border-radius:6px;padding:7px 10px;background:#F7F6FD;break-inside:avoid}
.indicio>b{display:block;font-size:12px;color:#4A3DA8}
.indicio img{display:block;max-width:100%;height:auto;margin-top:6px;border:1px solid var(--line);border-radius:4px}
/* tabelas */
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid var(--line)}
th{font-size:12px;color:var(--mut);font-weight:600;background:var(--soft)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;width:110px}
tr{break-inside:avoid}
.crit{display:block;margin-top:2px;font-size:11px;font-weight:700;color:var(--nc)}
.ev{font-family:Consolas,ui-monospace,monospace;font-size:12px;color:#344054;margin:2px 0;overflow-wrap:anywhere}
.ev b{color:var(--mut);font-weight:600}
details{border:1px solid var(--line);border-radius:8px;margin:10px 0}summary{cursor:pointer;padding:10px 14px;font-weight:600}
details>div{padding:0 14px 12px}.ref{color:var(--mut);font-size:12px}
/* listas prontas para envio */
.envios{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.envio{border:1px solid var(--line);border-radius:8px;padding:12px 14px;display:flex;flex-direction:column;gap:8px;min-width:0}
.envio h3{margin:0;font-size:14.5px}
.envio pre{margin:0;flex:1;max-height:260px;overflow:auto;white-space:pre-wrap;font:12px/1.5 Consolas,ui-monospace,monospace;background:var(--soft);border-radius:6px;padding:10px}
.envio .btn{align-self:flex-start}
.detalhes{display:grid;grid-template-columns:200px 1fr;gap:4px 14px;font-size:12.5px;margin:0}
.detalhes dt{color:var(--mut)}.detalhes dd{margin:0}
footer{margin-top:36px;padding-top:12px;border-top:1px solid var(--line);font-size:12px;color:var(--mut);display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 20px}
@media (max-width:760px){.kpis,.envios{grid-template-columns:1fr}.carimbo{grid-template-columns:1fr 1fr}.carimbo>div:nth-child(2){border-right:0}}
@page{size:A4;margin:12mm}
@media print{body{background:#fff}main{padding:0;max-width:none}.no-print{display:none!important}
  details{border:none;margin:4px 0}summary{padding:6px 0}details>div{padding:0}h2{break-after:avoid}.kpis{break-inside:avoid}}
"""

JS = """
function copiar(id,bt){
  const t=document.getElementById(id).innerText;
  const ok=()=>{const o=bt.textContent;bt.textContent=bt.dataset.ok||'Copied';setTimeout(()=>bt.textContent=o,1600)};
  if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(ok,()=>antigo(t,ok))}else{antigo(t,ok)}
}
function antigo(t,ok){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();
  try{document.execCommand('copy');ok()}catch(e){}document.body.removeChild(a)}
let fechados=[];
window.addEventListener('beforeprint',()=>{fechados=[...document.querySelectorAll('details:not([open])')];fechados.forEach(d=>d.open=true)});
window.addEventListener('afterprint',()=>{fechados.forEach(d=>d.open=false);fechados=[]});
"""


def creditos() -> str:
    return t("Conceived by {a} · Developed by {b}", a=IDEALIZADO_POR, b=DESENVOLVIDO_POR)


def rotulo(status: str) -> str:
    return t(ROTULO[status])


def fornecedor(ctx: Contexto) -> str:
    if not hasattr(ctx, "_fornecedor"):
        ctx._fornecedor = detectar_fornecedor(ctx.doc)
    return ctx._fornecedor


def titulo(it: dict) -> str:
    return campo(it, "exigencia") if atual() != "en" else (it.get("titulo") or it["exigencia"])


def _pg(n) -> str:
    return t("p.{n}", n=n)


def _ev_html(r) -> str:
    return "".join(f'<div class="ev"><b>{_pg(ev.pagina if ev.pagina else "—")}</b> {e(ev.trecho)}</div>' for ev in r.evidencias[:6])


def _paginas(r) -> str:
    return ", ".join(map(str, sorted({ev.pagina for ev in r.evidencias if ev.pagina})))


def _exigido(it: dict, r) -> str:
    if r.exigido:
        return r.exigido
    espec = campo(it, "especificacao")
    esp = f" — {espec}" if espec else ""
    return f"{titulo(it)}{esp}"


def _checklist() -> str:
    try:
        chk = info_checklist()
        return t("{fonte} ({aba}), {n} items, {data}", fonte=chk["fonte"], aba=chk["aba"], n=chk["itens"], data=chk["data"])
    except Exception:
        return ""


# ------------------------------------------------------------------ recortes do diagrama
def _chave_indicio(i: ItemAvaliado) -> str:
    return i.item["id"] + "#ia"


def _pedidos_recorte(itens: list[ItemAvaliado]) -> dict:
    """Não conformidades: até MAX_RECORTES evidências. Indícios da IA local: só o primeiro de cada item."""
    pedidos = {}
    for i in itens:
        ind = [ev for ev in i.resultado.indicios if ev.bbox and ev.pagina][:1]
        if ind:
            pedidos[_chave_indicio(i)] = ind
        if i.resultado.status != NAO_CONFORME:
            continue
        evs, pags = [], set()
        for ev in i.resultado.evidencias:
            if ev.bbox and ev.pagina and ev.pagina not in pags:
                evs.append(ev)
                pags.add(ev.pagina)
            if len(evs) == MAX_RECORTES:
                break
        if evs:
            pedidos[i.item["id"]] = evs
    return pedidos


def _recortes_cad(doc, itens: list[ItemAvaliado]) -> dict[str, list[tuple[int, str]]]:
    """DWG/DXF: renderiza a folha (ezdxf + matplotlib) e recorta em volta da evidência."""
    pedidos = _pedidos_recorte(itens)
    if not pedidos:
        return {}
    from .dwg import Recortador
    rec, out = Recortador(doc), {}
    try:
        for iid, evs in pedidos.items():
            for ev in evs:
                img = rec.recortar(ev.pagina, ev.bbox)
                if img:
                    out.setdefault(iid, []).append((ev.pagina, img))
    except Exception:  # sem imagem não derruba o relatório
        pass
    finally:
        rec.fechar()
    return out


def _recortes(pdf_path: Path, itens: list[ItemAvaliado]) -> dict[str, list[tuple[int, str]]]:
    """{id do item: [(página, data-uri PNG), ...]} – trecho do diagrama com a evidência destacada."""
    pedidos = _pedidos_recorte(itens)
    if not pedidos:
        return {}
    import pdfplumber
    out: dict[str, list[tuple[int, str]]] = {}
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for iid, evs in pedidos.items():
                for ev in evs:
                    try:
                        out.setdefault(iid, []).append((ev.pagina, _recorte(pdf.pages[ev.pagina - 1], ev.bbox)))
                    except Exception:  # um recorte com problema não derruba o relatório
                        continue
    except Exception:
        return {}
    return out


def _recorte(page, bbox, mx: float = 150, my: float = 70, res: int = 144) -> str:
    bx0, btop, bx1, bbot = page.bbox
    x0, top, x1, bot = bbox
    caixa = (max(bx0, x0 - mx), max(btop, top - my), min(bx1, x1 + mx), min(bbot, bot + my))
    img = page.crop(caixa).to_image(resolution=res)
    img.draw_rect((x0 - 3, top - 3, x1 + 3, bot + 3), fill=(255, 196, 0, 70), stroke=(200, 50, 43), stroke_width=2)
    buf = io.BytesIO()
    img.annotated.convert("RGB").quantize(colors=64).save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------------ blocos
def _indicios_html(i: ItemAvaliado, recs: dict) -> str:
    """Onde a IA local viu algo que pode atender ao item: ajuda a verificar, não muda o status."""
    inds = i.resultado.indicios
    if not inds:
        return ""
    trechos = "".join(f'<div class="ev"><b>{_pg(ev.pagina if ev.pagina else "—")}</b> {e(ev.trecho)}</div>' for ev in inds)
    figs = "".join(f'<img src="{src}" alt="{e(t("Diagram excerpt, page {p}", p=pg))}">' for pg, src in recs.get(_chave_indicio(i), []))
    return f'<div class="indicio"><b>{t("The local AI found a possible match. Check it:")}</b>{trechos}{figs}</div>'


def _indicios_txt(r) -> str:
    return "\n".join(f"{_pg(ev.pagina if ev.pagina else '—')}: {ev.trecho}" for ev in r.indicios)


def _tabela(itens: list[ItemAvaliado], col3: str | None = None, recs: dict | None = None) -> str:
    col3 = col3 or t("Finding and evidence")
    linhas = []
    for i in itens:
        it, r = i.item, i.resultado
        crit = f'<div class="crit">{t("Critical")}</div>' if it.get("critico") and r.status == NAO_CONFORME else ""
        espec = campo(it, "especificacao")
        esp = f"<div class='mut'>{e(espec)}</div>" if espec else ""
        conf = t("confidence: {c} · {o}", c=t(CONFIANCA.get(r.confianca, r.confianca)), o=t(ORIGEM.get(r.origem, r.origem)))
        linhas.append(
            f"<tr><td><b>{it['id']}</b>{crit}<div class='ref'>{e(campo(it, 'referencia'))}</div></td>"
            f"<td><div>{e(titulo(it))}</div>{esp}</td>"
            f"<td>{e(r.observacao)}{_ev_html(r)}<div class='mut' style='font-size:11px'>{e(conf)}</div>{_indicios_html(i, recs or {})}</td></tr>")
    return (f"<table><thead><tr><th style='width:150px'>{t('Item')}</th><th style='width:38%'>{t('Requirement')}</th>"
            f"<th>{col3}</th></tr></thead><tbody>{''.join(linhas)}</tbody></table>")


def _cartao_problema(n: int, i: ItemAvaliado, recortes: list[tuple[int, str]], recs: dict) -> str:
    it, r = i.item, i.resultado
    badge = f'<span class="badge">{t("Critical")}</span>' if it.get("critico") else ""
    pags = _paginas(r)
    if pags:
        onde = t("Pages {p}", p=pags) if "," in pags else t("Page {p}", p=pags)
    else:
        onde = t("Checked across the whole diagram")
    found = f'<dt>{t("Found")}</dt><dd class="f">{e(r.encontrado)}</dd>' if r.encontrado else ""
    figs = "".join(f'<figure><img src="{src}" alt="{e(t("Diagram excerpt, page {p}", p=pg))}">'
                   f'<figcaption>{t("Page {p}", p=pg)}</figcaption></figure>' for pg, src in recortes)
    n_ev = len(r.evidencias[:6])
    sumario = t("Requirement text and evidence ({n})", n=n_ev) if n_ev else t("Requirement text")
    espec = campo(it, "especificacao")
    ev = (f"<details><summary>{sumario}</summary><div>"
          f"<p style='margin:0 0 6px;font-size:13px'>{e(campo(it, 'exigencia'))}"
          f"{(' — ' + e(espec)) if espec else ''}</p>{_ev_html(r)}</div></details>")
    return (f'<div class="issue" id="{it["id"]}"><div class="n">{n}</div><div>'
            f"<h3>{badge}{e(r.observacao)}</h3>"
            f'<dl class="fx">{found}<dt>{t("Required")}</dt><dd>{e(_exigido(it, r))} '
            f'<span class="ref">({e(campo(it, "referencia"))})</span></dd></dl>'
            f'{f"<div class=recortes>{figs}</div>" if figs else ""}'
            f'<p class="onde">{onde} · {t("item {id}", id=it["id"])} · {e(campo(it, "categoria"))}</p>{_indicios_html(i, recs)}{ev}</div></div>')


def texto_art(nome: str, ncs: list[ItemAvaliado], data: str) -> str:
    if not ncs:
        return t("No non-compliance found in the diagram.")
    linhas = [t("Electrical diagram: {nome}", nome=nome),
              t("Non-compliances found by the automatic analysis ({data}):", data=data), ""]
    for k, i in enumerate(ncs, 1):
        it, r = i.item, i.resultado
        crit = t("[CRITICAL] ") if it.get("critico") else ""
        linhas.append(f"{k}. {crit}{it['id']} – {campo(it, 'referencia')}: {r.observacao}")
        if r.encontrado:
            linhas.append("   " + t("Found: {v}", v=r.encontrado))
        linhas.append("   " + t("Required: {v}", v=_exigido(it, r)))
        if _paginas(r):
            linhas.append("   " + t("Pages: {v}", v=_paginas(r)))
    return "\n".join(linhas)


def texto_fornecedor(nome: str, eis: list[ItemAvaliado]) -> str:
    if not eis:
        return t("Nothing to request: every verifiable requirement was confirmed in the diagram.")
    linhas = [t("Electrical diagram: {nome}", nome=nome),
              t("Please provide the information below. It could not be confirmed from the diagram; "
                "indicate it in a revised diagram or send the supporting document."), ""]
    for k, i in enumerate(eis, 1):
        it, r = i.item, i.resultado
        linhas.append(f"{k}. {titulo(it)} ({campo(it, 'referencia')})")
        linhas.append(f"   {r.observacao}")
    return "\n".join(linhas)


def texto_ta(nome: str, acoes: list[ItemAvaliado]) -> str:
    """Texto para o Technical Agreement: cláusulas gerais + texto técnico de cada item não demonstrado."""
    linhas = [t("Technical Agreement — electrical requirements (diagram: {nome})", nome=nome), "",
              t("General clauses"), ""]
    for c in clausulas_gerais():
        linhas.append(f"{c['id']} – {c['tema']}: {c['texto']}")
    linhas += ["", t("Specific clauses — items not demonstrated in the diagram ({n})", n=len(acoes)), ""]
    for k, i in enumerate(acoes, 1):
        it, r = i.item, i.resultado
        linhas.append(f"{k}. [{it['id']} · {t(SEVERIDADE.get(it.get('severidade'), it.get('severidade') or ''))} · {rotulo(r.status)}] "
                      f"{campo(it, 'especificacao')}")
    cods = parametros.usados(i.item.get("especificacao", "") for i in acoes)
    if cods:
        linhas += ["", t("Customer parameters used")]
        linhas += [f"- {nome_parametro(c)}: {parametros.valor(c, atual())}" for c in cods]
    return "\n".join(linhas)


def parametros_pendentes(acoes: list[ItemAvaliado]) -> list[str]:
    """Parâmetros indefinidos citados nos textos do TA (aparecem como ____)."""
    pend = set(parametros.pendentes())
    return [c for c in parametros.usados(i.item.get("especificacao", "") for i in acoes) if c in pend]


def _pct(v) -> str:
    return "—" if v is None else f"{v:.0f}%"


def _n(n: int, um: str, varios: str, **kw) -> str:
    """Singular/plural (o chinês usa o mesmo texto)."""
    return t(um if n == 1 else varios, n=n, **kw)


# ------------------------------------------------------------------ HTML
def gerar_html(ctx: Contexto, itens: list[ItemAvaliado], destino: Path) -> Path:
    ind = indicadores(itens)
    doc = ctx.doc
    agora = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    por = defaultdict(list)
    for i in itens:
        por[i.resultado.status].append(i)
    origem = Counter(p.origem for p in doc.paginas_pdf)
    idi = medir_idioma(doc)
    feats = ", ".join(t(CARACTERISTICA_EN.get(k, k)) for k, v in ctx.caracteristicas.items() if v) or "—"
    cont = ind["contagem"]
    n_ok, n_nc, n_ei = cont.get(CONFORME, 0), cont.get(NAO_CONFORME, 0), cont.get(EVIDENCIA_INSUFICIENTE, 0)
    verif = ind["verificaveis"]                    # = n_ok + n_nc + n_ei (barra)
    ident = ind["avaliados"]                       # = n_ok + n_nc (base do percentual)
    nao_aval = ind["pendentes"] + ind["fora_escopo"]
    n_na = ind["nao_aplicavel"]
    pct = "—" if ind["percentual"] is None else f"{ind['percentual']:.0f}%"
    crit = ind["nc_criticos"]
    checklist = _checklist() or t("{n} items", n=ind["total"])
    forn = fornecedor(ctx)
    txt_crit = t(" ({n} critical)", n=crit) if crit else ""

    # veredito
    if n_nc:
        titulo_v = t("{a}. {b}.", a=_n(n_nc, "{n} non-compliance found", "{n} non-compliances found") + txt_crit,
                     b=t("Send to the ART team"))
        partes = [t("A critical non-compliance prevents acceptance under NR-12, regardless of the percentage.")] if crit else []
        if n_ei:
            partes.append(_n(n_ei, "{n} more item could not be identified — send to the ART team for verification.",
                             "{n} more items could not be identified — send to the ART team for verification."))
        detalhe = t("{a} {b}", a=partes[0], b=partes[1]) if len(partes) == 2 else "".join(partes)
        ver = f'<div class="veredito v-nc">{e(titulo_v)}<small>{e(detalhe)}</small></div>'
    elif n_ei:
        ver = (f'<div class="veredito v-ei">{_n(n_ei, "No non-compliance found, but {n} item could not be identified.", "No non-compliance found, but {n} items could not be identified.")}'
               f'<small>{t("Send to the ART team for verification.")}</small></div>')
    else:
        ver = f'<div class="veredito v-ok">{t("No issues found in the {n} items the diagram can verify.", n=verif)}</div>'

    segs = [(CONFORME, n_ok), (NAO_CONFORME, n_nc), (EVIDENCIA_INSUFICIENTE, n_ei)]
    barra = "".join(f'<div title="{rotulo(s)}: {n}" style="flex:{n};background:{COR[s]}"></div>' for s, n in segs if n)
    leg = "".join(f'<span><i style="background:{COR[s]}"></i>{rotulo(s)}: {n}</span>' for s, n in segs)

    ncs = sorted(por.get(NAO_CONFORME, []), key=lambda i: (not i.item.get("critico"), i.item["linha_excel"]))
    eis = sorted(por.get(EVIDENCIA_INSUFICIENTE, []), key=lambda i: (not i.resultado.indicios, i.item["linha_excel"]))
    n_ind = sum(1 for i in eis if i.resultado.indicios)
    recs = _recortes(doc.caminho, ncs + eis) if doc.tipo == "pdf" else _recortes_cad(doc, ncs + eis)
    problemas = "".join(_cartao_problema(k, i, recs.get(i.item["id"], []), recs) for k, i in enumerate(ncs, 1)) or \
        f'<p class="mut">{t("No non-compliance detected by the rules.")}</p>'

    # resumo por categoria: só categorias com itens verificáveis no diagrama
    cats = defaultdict(Counter)
    for i in itens:
        cats[i.item["categoria"]][i.resultado.status] += 1
    com = {c: n for c, n in cats.items() if n[CONFORME] + n[NAO_CONFORME] + n[EVIDENCIA_INSUFICIENTE]}
    sem = [c for c in cats if c not in com]
    cols = [NAO_CONFORME, EVIDENCIA_INSUFICIENTE, CONFORME]
    cab = "".join(f'<th class="num">{rotulo(k)}</th>' for k in cols)

    def celula(k, v):
        if not v:
            return '<td class="num mut">–</td>'
        cor = {NAO_CONFORME: "var(--nc)", EVIDENCIA_INSUFICIENTE: "var(--ei)"}.get(k)
        estilo = f' style="color:{cor};font-weight:700"' if cor else ""  # sem barra invertida: Python < 3.12
        return f'<td class="num"{estilo}>{v}</td>'
    linhas_cat = "".join(f"<tr><td>{e(categoria(c))}</td>" + "".join(celula(k, n.get(k, 0)) for k in cols) + "</tr>"
                         for c, n in sorted(com.items(), key=lambda x: (-x[1][NAO_CONFORME], -x[1][EVIDENCIA_INSUFICIENTE], x[0])))
    nota_sem = (f'<p class="fora">{e(t("Categories with no item verifiable from a diagram (documents, on-site inspection or human review): {cats}.", cats=", ".join(categoria(c) for c in sem)))}</p>') if sem else ""

    def secao(lista, tit, texto=""):
        if not lista:
            return ""
        return (f"<details><summary>{tit} ({len(lista)})</summary><div>"
                f"{('<p class=mut>' + texto + '</p>') if texto else ''}{_tabela(lista)}</div></details>")

    # sugestões da IA local: fora do percentual, sempre para validação humana
    ordem_ia = {"problema": 0, "local": 1, "incerto": 2}
    sug_ia = sorted([i for i in por.get(REVISAO, []) if i.resultado.sugestao_ia],
                    key=lambda i: (ordem_ia[i.resultado.sugestao_ia], i.item["linha_excel"]))
    revisao_humana = [i for i in por.get(REVISAO, []) if not i.resultado.sugestao_ia]
    if sug_ia:
        n_sug = Counter(i.resultado.sugestao_ia for i in sug_ia)
        bloco_ia = (f'<h2>{t("AI review aid")}</h2>'
                    f'<p class="sub">{t("For the items that need the drawing to be interpreted, the local AI points to where to look: {p} possible issue(s), {l} page(s) with related content, {i} with nothing conclusive. The AI does not decide compliance: these items still need human review and are not part of the percentage.", p=n_sug["problema"], l=n_sug["local"], i=n_sug["incerto"])}</p>'
                    f'{_tabela(sug_ia, t("Where to look"))}')
    else:
        bloco_ia = ""

    avisos = "".join(f'<div class="aviso">{e(a)}</div>' for a in doc.avisos)
    nome = doc.caminho.name
    t_art, t_forn = texto_art(nome, ncs, agora), texto_fornecedor(nome, eis)
    t_ta = texto_ta(nome, acoes_ta(itens))
    pend = parametros_pendentes(acoes_ta(itens))
    aviso_par = (f'<div class="aviso">{e(t("Customer parameters not defined: {lista}. The Technical Agreement text shows ____ in their place; define them in Options › Customer parameters.", lista=", ".join(nome_parametro(c) for c in pend)))}</div>'
                 if pend else "")
    aviso_crit = (f'<div class="aviso">{e(t("{n} critical item(s) without evidence in the diagram: the NR-10/NR-12 compliance report cannot be issued until they are demonstrated.", n=ind["ei_criticos"]))}</div>'
                  if ind["ei_criticos"] else "")
    detalhes = "".join(f"<dt>{k}</dt><dd>{e(v)}</dd>" for k, v in (
        (t("Pages"), t("{n} ({v} vector, {o} OCR, {s} without readable text)", n=len(doc.paginas_pdf),
                       v=origem.get("vetorial", 0), o=origem.get("ocr", 0), s=origem.get("sem_texto", 0))
         if doc.tipo == "pdf" else
         t("{n} from the {tipo} file: {folhas}", n=len(doc.paginas_pdf), tipo=doc.tipo.upper(),
           folhas=", ".join(f"{k} = {v}" for k, v in doc.folhas.items()) or "—")),
        (t("Parts list pages"), ", ".join(map(str, ctx.bom)) if ctx.bom else t("not found")),
        (t("Language markers"), t("Portuguese {pt}, English {en}, Chinese {zh}", **idi)),
        (t("Detected equipment features"), feats),
        (t("Checklist"), checklist),
        (t("Analyzer"), t("version {v}", v=__version__)),
        (t("Warnings"), "; ".join(doc.avisos) or t("none")),
    ))
    nao_ident = f'<span class="mut" style="font-weight:400">{t("not identified")}</span>'
    copiar = t("Copy text")
    copiado = e(t("Copied"))

    corpo = f"""
<div class="topo"><h1>{t("Electrical diagram compliance report")}</h1>
<button class="btn no-print" onclick="window.print()">{t("Print / Save as PDF")}</button></div>
<div class="carimbo">
 <div><label>{t("Diagram")}</label><b>{e(nome)}</b></div>
 <div><label>{t("Supplier (from the title block)")}</label><b>{e(forn) if forn else nao_ident}</b></div>
 <div><label>{t("Pages")}</label><b>{len(doc.paginas_pdf)}</b></div>
 <div><label>{t("Analyzed on")}</label><b>{agora}</b></div>
 <div class="rod"><span>{e(t("Checklist: {c}", c=checklist))}</span><span>Electrical Diagram Analyzer {__version__}</span></div>
</div>

{ver}
<div class="kpis">
 <div class="kpi"><b>{pct}</b><span>{t("weighted compliance (severity weights): {ok} of the {n} requirements identified in the diagram are compliant. The {ei} not identified are not counted: they go to the ART team.", ok=n_ok, n=ident, ei=n_ei)}</span><em class="acao" style="color:var(--mut)">NR-10: {_pct(ind["percentual_nr10"])} · NR-12: {_pct(ind["percentual_nr12"])}</em></div>
 <div class="kpi"><b style="color:var(--nc)">{n_nc}</b><span>{t("non-compliant")}{txt_crit}</span><em class="acao" style="color:var(--nc)">{t("Action: send to the ART team")}</em></div>
 <div class="kpi"><b style="color:var(--ei)">{n_ei}</b><span>{t("not identified")}</span><em class="acao" style="color:var(--ei)">{t("Action: send to the ART team for verification")}</em></div>
</div>
<div class="bar">{barra}</div>
<div class="leg">{leg}<span class="mut">{t("= {n} verifiable requirements", n=verif)}</span></div>
<div class="fora">{t("The other {total} requirements of the checklist are not part of the percentage: {nao} cannot be verified from a diagram (documents, on-site inspection or human review) and {na} do not apply to this equipment. They are listed at the end of the report.", total=nao_aval + n_na, nao=nao_aval, na=n_na)}</div>
{aviso_crit}{aviso_par}{avisos}

<h2>{t("Main issues")}</h2>
<p class="sub">{t("Non-compliances found in the diagram, critical first. The highlighted area shows where each one was found.")}</p>
{problemas}

<h2>{t("Not identified in the diagram")}</h2>
<p class="sub">{t("It was not possible to identify these requirements in the diagram. Send them to the ART team for verification.")}{(" " + _n(n_ind, "In {n} of them the local AI found a possible match: it comes first, with the page to check.", "In {n} of them the local AI found a possible match: they come first, with the page to check.")) if n_ind else ""}</p>
{_tabela(eis, t("What could not be identified"), recs) if eis else f'<p class="mut">{t("Nothing left to identify.")}</p>'}

{bloco_ia}
<h2>{t("Technical Agreement text")}</h2>
<p class="sub">{t("General clauses plus the technical text of every item not demonstrated in the diagram (non-compliant, not identified, document or inspection required). Insert it in the Technical Agreement with the supplier.")}</p>
<div class="envio"><pre id="txt-ta" style="max-height:420px">{e(t_ta)}</pre>
 <button class="btn no-print" data-ok="{copiado}" onclick="copiar('txt-ta',this)">{copiar}</button></div>
<div class="no-print">
<h2>{t("Ready to send")}</h2>
<p class="sub">{t("Copy and paste into an email or message.")}</p>
<div class="envios">
 <div class="envio"><h3 style="color:var(--nc)">{t("For the ART team ({n})", n=n_nc)}</h3><pre id="txt-art">{e(t_art)}</pre>
  <button class="btn" data-ok="{copiado}" onclick="copiar('txt-art',this)">{copiar}</button></div>
 <div class="envio"><h3 style="color:var(--ei)">{t("Request to the supplier ({n})", n=n_ei)}</h3><pre id="txt-forn">{e(t_forn)}</pre>
  <button class="btn" data-ok="{copiado}" onclick="copiar('txt-forn',this)">{copiar}</button></div>
</div>
</div>

<h2>{t("Summary by category")}</h2>
<p class="sub">{t("Only categories with requirements that can be verified from the diagram. Categories with issues first.")}</p>
<table><thead><tr><th>{t("Category")}</th>{cab}</tr></thead><tbody>{linhas_cat}</tbody></table>
{nota_sem}

<h2>{t("Other items")}</h2>
<p class="sub">{t("For reference. These are not part of the percentage, except the compliant ones.")}</p>
{secao(por.get(CONFORME, []), rotulo(CONFORME))}
{secao(revisao_humana, t("Needs human review"), t("In the diagram, but requires interpreting the drawing (wiring, position, logic)."))}
{secao(por.get(REQUER_DOCUMENTO, []), t("Needs a document from the supplier"), t("Design calculations, ART, manual, reports (SISTEMA, risk assessment), datasheets."))}
{secao(por.get(REQUER_INSPECAO, []), t("Needs on-site inspection / testing"))}
{secao(por.get(NAO_APLICAVEL, []), rotulo(NAO_APLICAVEL), t("Feature not detected in the diagram. If the equipment has it, the item applies again."))}

<h2>{t("Analysis details")}</h2>
<dl class="detalhes">{detalhes}</dl>

<footer><span>{t("Report generated automatically from the diagram. It does not replace the NR-12 compliance report with ART.")}</span>
<span>{e(creditos())}</span></footer>
"""
    lang = {"en": "en", "pt": "pt-BR", "zh": "zh-CN"}[atual()]
    page = (f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{e(t('Compliance – {nome}', nome=doc.caminho.stem))}</title><style>{CSS}</style></head><body><main>{corpo}</main>"
            f"<script>{JS}</script></body></html>")
    destino.write_text(page, encoding="utf-8")
    return destino


# ------------------------------------------------------------------ XLSX
def _cor_texto(hexcor: str) -> str:
    r, g, b = (int(hexcor.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4))
    return "FFFFFF" if (0.299 * r + 0.587 * g + 0.114 * b) < 150 else "18202F"


def gerar_xlsx(ctx: Contexto, itens: list[ItemAvaliado], destino: Path) -> Path:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    ind = indicadores(itens)
    checklist = _checklist()
    nome = ctx.doc.caminho.name
    agora = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    negrito = Font(bold=True)
    quebra = Alignment(wrap_text=True, vertical="top")
    sim = t("yes")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = t("Summary")
    linhas = [(t("File"), nome), (t("Supplier (from the title block)"), fornecedor(ctx) or t("not identified")),
              (t("Date"), agora),
              (t("Compliance (items identified in the diagram, weighted)"), _pct(ind["percentual"])),
              ("NR-10", _pct(ind["percentual_nr10"])), ("NR-12", _pct(ind["percentual_nr12"])),
              (t("Items verifiable from the diagram"), ind["verificaveis"]),
              (t("Items identified in the diagram"), ind["avaliados"]),
              (t("Items not identified (ART team)"), ind["nao_identificados"]), (t("Critical non-compliances"), ind["nc_criticos"]),
              (t("Critical items not identified"), ind["ei_criticos"]),
              (t("Technical Agreement actions"), ind["acoes_ta"])]
    linhas += [(rotulo(s), ind["contagem"].get(s, 0)) for s in ORDEM]
    linhas += [(), (t("Checklist"), checklist), (t("Analyzer"), f"Electrical Diagram Analyzer {__version__}"),
               (t("Credits"), creditos())]
    for l in linhas:
        ws.append(l)
    for c in ws["A"]:
        c.font = negrito
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 70

    ncs = sorted([i for i in itens if i.resultado.status == NAO_CONFORME],
                 key=lambda i: (not i.item.get("critico"), i.item["linha_excel"]))
    eis = sorted([i for i in itens if i.resultado.status == EVIDENCIA_INSUFICIENTE], key=lambda i: i.item["linha_excel"])

    def aba(titulo_aba, cab, linhas_aba, larguras):
        w = wb.create_sheet(titulo_aba)
        w.append(cab)
        for c in w[1]:
            c.font = negrito
        for l in linhas_aba:
            w.append(l)
        for col, lg in zip("ABCDEFGHIJKLMNOP", larguras):
            w.column_dimensions[col].width = lg
        for row in w.iter_rows(min_row=2):
            for c in row:
                c.alignment = quebra
        w.freeze_panes = "A2"
        return w

    aba(t("ART team"), ["ID", t("Critical"), t("Reference"), t("Requirement"), t("Finding"), t("Found"), t("Required"), t("Pages"), t("Possible match (local AI, check)")],
        [[i.item["id"], sim if i.item.get("critico") else "", campo(i.item, "referencia"), titulo(i.item), i.resultado.observacao,
          i.resultado.encontrado, _exigido(i.item, i.resultado), _paginas(i.resultado), _indicios_txt(i.resultado)] for i in ncs],
        (7, 8, 22, 45, 45, 40, 40, 12, 50))
    aba(t("ART team verification"), ["ID", t("Reference"), t("Requirement"), t("What could not be identified"), t("Possible match (local AI, check)")],
        [[i.item["id"], campo(i.item, "referencia"), titulo(i.item), i.resultado.observacao, _indicios_txt(i.resultado)] for i in eis],
        (7, 24, 55, 70, 50))

    acoes = acoes_ta(itens)
    aba(t("Technical Agreement"), ["ID", t("Severity"), t("Status"), t("Reference"), t("Requirement"), t("Technical Agreement text")],
        [[c["id"], "", "", "", c["tema"], c["texto"]] for c in clausulas_gerais()] +
        [[i.item["id"], t(SEVERIDADE.get(i.item.get("severidade"), i.item.get("severidade") or "")), rotulo(i.resultado.status),
          campo(i.item, "referencia"), titulo(i.item), campo(i.item, "especificacao")] for i in acoes],
        (8, 10, 18, 26, 40, 90))

    wd = wb.create_sheet(t("Items"))
    cab = ["ID", t("Excel row"), t("Category"), t("Reference"), t("Requirement"), t("Specification"), t("Verification"),
           t("Status"), t("Critical"), t("Action"), t("Finding"), t("Found"), t("Required"), t("Evidence"), t("Confidence"),
           t("Source"), t("Severity"), t("Compliance report")]
    wd.append(cab)
    for c in wd[1]:
        c.font = negrito
    for i in sorted(itens, key=lambda i: (ORDEM.index(i.resultado.status), i.item["linha_excel"])):
        it, r = i.item, i.resultado
        wd.append([it["id"], it["linha_excel"], campo(it, "categoria"), campo(it, "referencia"), titulo(it),
                   campo(it, "especificacao"), t(VERIFICACAO.get(it["verificacao"], it["verificacao"])), rotulo(r.status),
                   sim if it.get("critico") else "", t(ACAO[r.status]) if r.status in ACAO else "", r.observacao,
                   r.encontrado, r.exigido, "\n".join(f"{_pg(ev.pagina)}: {ev.trecho}" for ev in r.evidencias[:6]),
                   t(CONFIANCA.get(r.confianca, r.confianca)), t(ORIGEM.get(r.origem, r.origem)),
                   t(SEVERIDADE.get(it.get("severidade"), it.get("severidade") or "")), " / ".join(it.get("laudo", []))])
        c = wd.cell(wd.max_row, 8)
        c.fill = PatternFill("solid", fgColor=COR[r.status].lstrip("#"))
        c.font = Font(color=_cor_texto(COR[r.status]), bold=True)
    for col, w in zip("ABCDEFGHIJKLMNOPQR", (8, 7, 26, 20, 50, 40, 11, 20, 7, 24, 50, 35, 35, 60, 9, 12, 10, 14)):
        wd.column_dimensions[col].width = w
    for row in wd.iter_rows(min_row=2):
        for c in row:
            c.alignment = quebra
    wd.freeze_panes = "A2"
    wd.auto_filter.ref = wd.dimensions
    wb.save(destino)
    return destino
