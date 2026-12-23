"""Regras determinísticas.

Cada regra recebe o Contexto (documento já extraído) e devolve um Resultado.
Princípio: ausência de evidência no texto => EVIDENCIA_INSUFICIENTE, não NÃO CONFORME.
NÃO CONFORME só quando há evidência positiva de violação (ex.: seção de PE menor
que a Tabela 1, IP < 54, tomada sem DR, diagrama fora do português).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from .extracao import Documento, Linha, Pagina, normalizar, paginas_bom
from .i18n import t
from .lexico import CORES, EN_MARCADORES, FUNCAO_BOTAO, LEX, LEX_COR, PT_MARCADORES

CONFORME = "CONFORME"
NAO_CONFORME = "NAO_CONFORME"
EVIDENCIA_INSUFICIENTE = "EVIDENCIA_INSUFICIENTE"
NAO_APLICAVEL = "NAO_APLICAVEL"
REVISAO = "REVISAO"                 # pendente de IA / revisão humana
REQUER_DOCUMENTO = "REQUER_DOCUMENTO"
REQUER_INSPECAO = "REQUER_INSPECAO"


@dataclass
class Evidencia:
    pagina: int
    trecho: str
    bbox: tuple[float, float, float, float] | None = None  # x0, top, x1, bottom (pt) – recorte no relatório


@dataclass
class Resultado:
    status: str
    observacao: str = ""
    evidencias: list[Evidencia] = field(default_factory=list)
    confianca: str = "media"   # alta | media | baixa
    origem: str = "regra"      # regra | ia | classificacao
    encontrado: str = ""       # o que o diagrama mostra (relatório: "Found")
    exigido: str = ""          # o que a norma pede (relatório: "Required")
    sugestao_ia: str = ""      # só origem="ia": "local" | "problema" | "incerto" (não entra no percentual)
    por_ausencia: bool = False  # NÃO CONFORME porque nada foi achado no texto (a IA local pode reler o diagrama)
    indicios: list[Evidencia] = field(default_factory=list)  # onde a IA local viu algo a conferir (não muda o status)


def bbox_trecho(linha: Linha, ini: int, fim: int):
    """Caixa das palavras da linha que cobrem o intervalo [ini, fim) de linha.norm."""
    pos, sel = 0, []
    for w in linha.palavras:
        n = len(normalizar(w.texto))
        if pos < fim and pos + n > ini:
            sel.append(w)
        pos += n + 1
    if not sel:
        return None
    return (min(w.x0 for w in sel), min(w.top for w in sel), max(w.x1 for w in sel), max(w.bottom for w in sel))


# ------------------------------------------------------------------ contexto
class Contexto:
    def __init__(self, doc: Documento):
        self.doc = doc
        self._cache: dict[str, list[Evidencia]] = {}
        self.bom = paginas_bom(doc)
        self.sumario = {p.numero for p in doc.paginas if p.numero > 0 and p.numero <= 10
                        and LEX["sumario"].search(p.texto_norm)}
        self.caracteristicas = {k: bool(self.buscar(k)) for k in (
            "tomada", "motor", "servo_ou_inversor", "solda_arco", "solda_resistencia", "cortina",
            "mesa_giratoria", "bimanual", "rf", "robo", "torre", "solda", "pneumatica", "circuito_excecao",
            "inercia", "movimento_cabos")}
        self.caracteristicas["neutro"] = any(
            re.fullmatch(r"-?n\d?", w.norm) for p in doc.paginas for w in p.palavras)

    def buscar(self, chave_ou_regex, paginas: list[Pagina] | None = None, limite: int = 8) -> list[Evidencia]:
        """Linhas que casam com o padrão; devolve trecho ±70 caracteres em torno do achado."""
        rx = LEX[chave_ou_regex] if isinstance(chave_ou_regex, str) else chave_ou_regex
        chave = (chave_ou_regex if isinstance(chave_ou_regex, str) else rx.pattern,
                 tuple(p.numero for p in paginas) if paginas else None)
        if chave in self._cache:
            return self._cache[chave][:limite] if limite else self._cache[chave]
        out = []
        for p in paginas or self.doc.paginas:
            for l in p.linhas:
                m = rx.search(l.norm)
                if m:
                    txt = l.texto
                    a, b = max(0, m.start() - 70), min(len(txt), m.end() + 70)
                    out.append(Evidencia(p.numero, ("…" if a else "") + txt[a:b].strip() + ("…" if b < len(txt) else ""),
                                         bbox_trecho(l, m.start(), m.end())))
        out.sort(key=lambda e: e.pagina in self.sumario)  # evidência do sumário vai por último
        self._cache[chave] = out
        return out[:limite] if limite else out

    def paginas_com(self, chave, incluir_sumario: bool = True) -> list[Pagina]:
        nums = {e.pagina for e in self.buscar(chave, limite=0)}
        if not incluir_sumario:
            nums -= self.sumario
        return [p for p in self.doc.paginas if p.numero in nums]


CARACTERISTICA_EN = {
    "tomada": "socket outlets", "motor": "motors", "servo_ou_inversor": "servo/inverter drives",
    "solda_arco": "arc welding", "solda_resistencia": "resistance welding", "cortina": "light curtain/scanner",
    "mesa_giratoria": "turntable/positioner", "bimanual": "two-hand control", "rf": "wireless control",
    "robo": "robot", "torre": "light tower", "neutro": "neutral conductor",
    "solda": "welding", "pneumatica": "pneumatics", "circuito_excecao": "circuits not switched off by the main disconnector",
    "inercia": "movements with run-down (robot/turntable/positioner)", "movimento_cabos": "cables in motion (robot/cable carrier)",
}

# Parâmetros do cliente (planilha + valores definidos na interface): ver analisador/parametros.py
from .parametros import PARAMETROS, numero as param_num  # noqa: E402

REGRAS: dict[str, Callable[[Contexto], Resultado]] = {}


def regra(nome):
    def deco(fn):
        REGRAS[nome] = fn
        return fn
    return deco


def _presenca(ctx, chave, ok_msg, falta_msg, confianca="media"):
    ev = ctx.buscar(chave)
    if ev:
        return Resultado(CONFORME, ok_msg, ev[:5], confianca)
    return Resultado(EVIDENCIA_INSUFICIENTE, falta_msg, [], "media")


# ------------------------------------------------------------------ alimentação
@regra("entrada_alimentacao")
def _entrada(ctx):
    return _presenca(ctx, "entrada_alimentacao",
                     t("Incoming power supply point identified. Confirm it is the only one."),
                     t("Incoming power supply point (L1/L2/L3/PE terminals) not identified."))


@regra("pe_na_entrada")
def _pe_entrada(ctx):
    pags = ctx.paginas_com("entrada_alimentacao", False) + ctx.paginas_com("seccionador", False)
    ev = ctx.buscar(re.compile(r"(?<![a-z])pe(?![a-z])"), pags) if pags else []
    if ev:
        return Resultado(CONFORME, t("PE terminal present on the incoming supply page."), ev[:3])
    return Resultado(EVIDENCIA_INSUFICIENTE, t("PE terminal not found next to the incoming supply."))


@regra("seccionador_geral")
def _secc(ctx):
    return _presenca(ctx, "seccionador",
                     t("Main disconnect switch/breaker identified. Lockability in the O position and handle height: verify on site."),
                     t("Main disconnect switch not identified in the diagram."))


@regra("chave_faca")
def _faca(ctx):
    ev = ctx.buscar("chave_faca")
    if ev:
        return Resultado(NAO_CONFORME, t("Knife-type switch shown in the diagram."), ev, "alta",
                         encontrado=t("Knife-type switch used as disconnecting device"),
                         exigido=t("Switch-disconnector or circuit breaker (no knife-type switch)"))
    sec = ctx.buscar("seccionador")
    if sec:
        return Resultado(CONFORME, t("No knife-type switch; the disconnecting device is a breaker/switch-disconnector."), sec[:2])
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Disconnecting device not identified."))


@regra("unifilar")
def _unifilar(ctx):
    return _presenca(ctx, "unifilar", t("Power distribution diagram present."),
                     t("Single-line/power distribution diagram not identified."))


# ------------------------------------------------------------------ proteção
@regra("protecao_motor")
def _prot_motor(ctx):
    ev = ctx.buscar("protecao_motor")
    if ev:
        return Resultado(CONFORME, t("Motor protection (motor circuit breaker/thermal relay) identified."), ev[:4])
    if ctx.caracteristicas["servo_ou_inversor"]:
        return Resultado(CONFORME, t("Servo/inverter drives (built-in protection). Confirm that every motor > 0.5 kW is fed through them."),
                         ctx.buscar("servo_ou_inversor")[:3], "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Motors detected, no overload protection identified."), ctx.buscar("motor")[:3])


@regra("sequencia_fase")
def _seq(ctx):
    return _presenca(ctx, "sequencia_fase", t("Phase failure/sequence relay identified."),
                     t("Phase sequence/failure relay not found. Required if phase reversal creates a hazard (direct-on-line AC motors)."))


@regra("dps")
def _dps(ctx):
    ev = ctx.buscar("dps")
    if ev:
        return Resultado(CONFORME, t("Surge protective device (SPD) identified."), ev[:3])
    return Resultado(NAO_CONFORME, t("No surge protective device (SPD) found in the diagram; the TA requires a class II SPD in the main panel."),
                     [], "media", encontrado=t("No SPD anywhere in the diagram"),
                     exigido=t("Class II SPD in the main panel (NBR 5419-4)"), por_ausencia=True)


@regra("dr_tomadas")
def _dr(ctx):
    tom = ctx.buscar("tomada")
    dr = ctx.buscar("dr")
    if dr:
        return Resultado(CONFORME, t("Socket outlet(s) with RCD protection identified."), dr[:3] + tom[:2])
    return Resultado(NAO_CONFORME, t("Socket outlet(s) in the diagram without an identified 30 mA RCD."), tom[:4], "media",
                     encontrado=t("Socket outlet(s) without RCD protection"),
                     exigido=t("30 mA RCD protecting the socket outlets"), por_ausencia=True)


@regra("fonte_comando")
def _fonte(ctx):
    f = ctx.buscar("fonte_24")
    if not f:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("24 Vdc control power supply not identified."))
    prot = ctx.buscar("protecao_ramal", ctx.paginas_com("fonte_24"))
    if prot:
        return Resultado(CONFORME, t("24 Vdc power supply with branch protection identified."), f[:2] + prot[:2])
    return Resultado(EVIDENCIA_INSUFICIENTE, t("24 Vdc power supply identified, branch protection not found."), f[:3])


@regra("tensao_residual")
def _residual(ctx):
    return _presenca(ctx, "tensao_residual",
                     t("Residual voltage/discharge time warning present in the diagram. Confirm the label on the panel."),
                     t("Servos/inverters present but no residual voltage/discharge time warning."))


# ------------------------------------------------------------------ aterramento
@regra("equipotencializacao")
def _equip(ctx):
    ev = ctx.buscar("aterramento")
    pe = ctx.buscar(re.compile(r"(?<![a-z])pe(?![a-z])"), limite=0)
    pags_pe = len({e.pagina for e in pe})
    if ev or pags_pe >= 3:
        return Resultado(CONFORME, t("Grounding/PE documented ({n} pages with a PE conductor).", n=pags_pe),
                         ev[:3] + pe[:2], "media" if ev else "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Grounding/equipotential bonding diagram not identified."))


_CABO_COMPOSTO = re.compile(
    r"(?<![\d.])([23])\s*x\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:mm2)?\s*\+\s*([123])\s*x\s*(\d{1,3}(?:[.,]\d{1,2})?)")
SECOES = {0.08, 0.14, 0.2, 0.25, 0.3, 0.34, 0.5, 0.75, 1.0, 1.5, 2.5, 4.0, 6.0, 10.0, 16.0, 25.0, 35.0,
          50.0, 70.0, 95.0, 120.0, 150.0, 185.0, 240.0, 300.0}


def _f(s):
    return float(s.replace(",", "."))


def pe_minimo(fase: float) -> float:
    """IEC 60204-1 Tabela 1 (cobre)."""
    if fase <= 16:
        return fase
    if fase <= 35:
        return 16.0
    return fase / 2


@regra("secao_pe")
def _secao_pe(ctx):
    ok, nok = [], []
    for p in ctx.doc.paginas:
        for l in p.linhas:
            for m in _CABO_COMPOSTO.finditer(l.norm):
                n1, s1, n2, s2 = int(m[1]), _f(m[2]), int(m[3]), _f(m[4])
                if s1 not in SECOES or s2 not in SECOES:
                    continue
                pe = s2 * 3 if n2 == 3 else s2  # 3 PE simétricos (cabos de inversor)
                ev = Evidencia(p.numero, t("{cabo} → phase {s1:g} mm², PE {pe:g} mm² (min. {minimo:g} mm²)", cabo=m.group(0), s1=s1, pe=pe, minimo=pe_minimo(s1)),
                               bbox_trecho(l, m.start(), m.end()))
                ev.cabo = (m.group(0).replace(" ", ""), s1, pe)
                (ok if pe >= pe_minimo(s1) else nok).append(ev)
    if nok:
        cabos: dict[tuple, set] = {}
        for ev in nok:
            cabos.setdefault(ev.cabo, set()).add(ev.pagina)
        enc = "; ".join(t("{cabo} → PE {pe:g} mm² for {s1:g} mm² phases (p. {pags})", cabo=c, pe=pe, s1=s1,
                          pags=", ".join(map(str, sorted(pg))))
                        for (c, s1, pe), pg in cabos.items())
        exi = "; ".join(sorted({t("PE ≥ {minimo:g} mm² for {s1:g} mm² phases", minimo=pe_minimo(s1), s1=s1) for (_, s1, _) in cabos}))
        return Resultado(NAO_CONFORME, t("Cable(s) with a PE conductor smaller than IEC 60204-1 Table 1."), nok + ok[:2], "alta",
                         encontrado=enc, exigido=t("{exi} (IEC 60204-1 Table 1)", exi=exi))
    if ok:
        return Resultado(CONFORME, t("PE cross-sections of multi-core cables meet Table 1."), ok[:5], "alta")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("No cable specification with an explicit PE cross-section (e.g. 3x16+1x16)."))


_CABO = re.compile(r"(?<![\d.a-z])(\d{1,2})\s*x\s*(\d{1,3}(?:[.,]\d{1,2})?)(?!\s*\d)(?!\s*v)")


@regra("secao_minima")
def _secao_min(ctx):
    finas, total = [], 0
    for p in ctx.doc.paginas:
        for l in p.linhas:
            for m in _CABO.finditer(l.norm):
                s = _f(m[2])
                if s not in SECOES:
                    continue
                total += 1
                if s < 0.5:
                    finas.append(Evidencia(p.numero, m.group(0), bbox_trecho(l, m.start(), m.end())))
    if not total:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Cable specifications (n x mm²) not found."))
    if finas:
        return Resultado(EVIDENCIA_INSUFICIENTE,
                         t("{n} cable(s) with cross-section < 0.5 mm². Only acceptable for electronic data/signal transmission (Table 5). Confirm their function.", n=len(finas)),
                         finas[:6], "baixa")
    return Resultado(CONFORME, t("{n} cable specifications ≥ 0.5 mm². Confirm ≥ 1.5 mm² for power circuits outside the panel.", n=total), [], "media")


@regra("identificacao_condutores")
def _ident(ctx):
    return _presenca(ctx, "identificacao_condutores",
                     t("Cable/terminal tables present (basis for wire markers). Physical marking: verify on site."),
                     t("No cable/terminal table or identifiable wire numbering."))


@regra("blindagem")
def _blind(ctx):
    return _presenca(ctx, "blindagem", t("Shielded cables/EMC measures mentioned."),
                     t("Servos/inverters present but no shielded cables indicated."), "baixa")


_TAG = re.compile(r"^(=[\w.]+)?(\+[\w.]+)?-[a-z]{1,4}\d{1,4}[a-z]?(:\S+)?$|^\d{1,4}[a-z]{1,3}\d{1,3}$")


@regra("tags_componentes")
def _tags(ctx):
    tags = {w.norm for p in ctx.doc.paginas for w in p.palavras if _TAG.match(w.norm)}
    if len(tags) >= 20:
        return Resultado(CONFORME, t("{n} reference designations following IEC 81346 (e.g. {ex}).", n=len(tags), ex=", ".join(sorted(tags)[:6])), [], "media")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Few reference designations following IEC 81346 ({n}).", n=len(tags)))


@regra("grau_ip")
def _ip(ctx):
    ev = ctx.buscar(re.compile(r"\bip ?([0-6])([0-9])\b"), limite=0)
    if not ev:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Enclosure IP rating not stated in the diagram."))
    m_ip = re.search(r"(\d)(\d)", str(PARAMETROS.get("P_IP_PAINEL", "IP54")))
    a, b = (int(m_ip[1]), int(m_ip[2])) if m_ip else (5, 4)
    ip_min = f"IP{a}{b}"
    baixos = [e for e in ev if (m := re.search(r"ip ?([0-6])([0-9])", e.trecho.lower())) and
              (int(m[1]) < a or int(m[2]) < b)]
    if baixos:
        ips = sorted({m[0].upper().replace(" ", "") for e in baixos if (m := re.search(r"ip ?[0-6][0-9]", e.trecho.lower()))})
        return Resultado(NAO_CONFORME, t("IP rating below {ip} stated.", ip=ip_min), baixos[:4], "media",
                         encontrado=", ".join(ips), exigido=t("{ip} or higher (customer criterion)", ip=ip_min))
    return Resultado(CONFORME, t("IP rating ≥ {ip} stated.", ip=ip_min), ev[:3], "alta")


# ------------------------------------------------------------------ cores
def _remover_pe(t: str) -> str:
    return LEX["cor_pe"].sub(" ", t)


@regra("cor_pe")
def _cor_pe(ctx):
    return _presenca(ctx, "cor_pe", t("Green-yellow PE conductor indicated."),
                     t("Green-yellow PE color not indicated in the diagram/legend."), "alta")


@regra("cor_neutro")
def _cor_n(ctx):
    return _presenca(ctx, re.compile(r"azul claro|light blue|浅蓝|\blbu\b|\bbu\b|\blb\b"),
                     t("(Light) blue color indicated; confirm it is used for the neutral."),
                     t("Neutral present, no light blue color indicated."), "baixa")


@regra("cor_preto")
def _cor_bk(ctx):
    return _presenca(ctx, "cor_preto", t("Black conductor color indicated; confirm it is used for power circuits."),
                     t("Power conductor colors not indicated."), "baixa")


@regra("cor_azul")
def _cor_bu(ctx):
    return _presenca(ctx, "cor_azul", t("Blue color indicated; confirm it is used for DC control circuits."),
                     t("DC control conductor colors not indicated."), "baixa")


# ------------------------------------------------------------------ botoeiras
COR_EN = {"vermelho": "red", "amarelo": "yellow", "verde": "green", "azul": "blue",
          "branco": "white", "preto": "black", "cinza": "grey"}
FUNC_EN = {"emergencia": "emergency stop", "rearme": "reset", "partida": "start", "parada": "stop"}
PERMITIDAS = {
    "emergencia": {"vermelho"},
    "rearme": {"azul"},
    "partida": {"verde", "branco", "cinza", "preto"},
    "parada": {"preto", "cinza", "branco", "vermelho"},
}


def _cores(v) -> set[str]:
    t = _remover_pe(v.norm)
    return {c for c in CORES if LEX_COR[c].search(t)}


def _cores_proximas(p: Pagina, w) -> set[str]:
    """Cor do botão: na própria palavra, ou na palavra colorida mais próxima na mesma
    linha (até 300 pt) ou na mesma coluna (|dx| <= 40 pt, até 90 pt acima/abaixo)."""
    proprias = _cores(w)
    if proprias:
        return proprias
    melhor, dmin = set(), 1e9
    for v in p.palavras:
        if v is w:
            continue
        dx, dy = abs(v.cx - w.cx), abs(v.cy - w.cy)
        if (dy <= 4 and dx <= 300) or (dx <= 40 and dy <= 90):
            c = _cores(v)
            if c and (dx * dx + dy * dy) < dmin:
                melhor, dmin = c, dx * dx + dy * dy
    return melhor


def _regra_cor_botao(ctx, funcao):
    rx = FUNCAO_BOTAO[funcao]
    permitidas = PERMITIDAS[funcao]
    func = t(FUNC_EN[funcao])
    nomes_f = {"func": func, "Func": func[:1].upper() + func[1:]}
    perm = "/".join(sorted(t(COR_EN[c]) for c in permitidas))
    ok, nok = [], []
    for p in ctx.paginas_com("botoeira") or []:
        for w in p.palavras:
            if not rx.search(w.norm):
                continue
            if funcao == "parada" and any(FUNCAO_BOTAO["emergencia"].search(v.norm) for v in p.palavras
                                          if abs(v.cy - w.cy) <= 4 and abs(v.cx - w.cx) <= 120):
                continue
            cores = _cores_proximas(p, w)
            if funcao == "emergencia":
                cores.discard("amarelo")  # fundo amarelo é exigido junto ao vermelho
            if not cores:
                continue
            linha = next((l.texto for l in p.linhas if w in l.palavras), w.texto)[:160]
            nomes = ", ".join(sorted(t(COR_EN[c]) for c in cores))
            ev = Evidencia(p.numero, t("{linha}  [colors: {cores}]", linha=linha, cores=nomes),
                           (w.x0, w.top, w.x1, w.bottom))
            ev.cores = nomes
            (ok if cores & permitidas and not (funcao == "partida" and "vermelho" in cores and len(cores) == 1)
             else nok).append(ev)
    if nok and not ok:
        achadas = sorted({e.cores for e in nok})
        return Resultado(NAO_CONFORME, t("{Func} button with a color outside the allowed set ({perm}).", **nomes_f, perm=perm),
                         nok[:5], "baixa",
                         encontrado=t("{Func} button color: {achadas}", **nomes_f, achadas="; ".join(achadas)),
                         exigido=t("{perm} (IEC 60204-1 Table 2)", perm=perm))
    if nok:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Inconsistent colors for {func} buttons; review.", **nomes_f), nok[:4] + ok[:2], "baixa")
    if ok:
        return Resultado(CONFORME, t("{Func} button(s) with the correct color.", **nomes_f), ok[:4], "media")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Color of the {func} buttons not identified in the diagram.", **nomes_f))


for _f_ in PERMITIDAS:
    REGRAS[f"cor_botao_{_f_}"] = (lambda f: (lambda ctx: _regra_cor_botao(ctx, f)))(_f_)


def _regra_torre(ctx, cor):
    pags = ctx.paginas_com("torre")
    if not pags:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Light tower/signal lamp not identified."))
    ev = [e for e in ctx.buscar(LEX_COR[cor], pags, limite=0) if LEX_COR[cor].search(_remover_pe(e.trecho.lower()))]
    if ev:
        return Resultado(CONFORME, t("Light tower with a {cor} signal.", cor=t(COR_EN[cor])), ev[:3], "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Light tower found, {cor} color not indicated.", cor=t(COR_EN[cor])),
                     ctx.buscar("torre")[:2])


for _c_ in ("vermelho", "amarelo", "verde"):
    REGRAS[f"torre_{_c_}"] = (lambda c: (lambda ctx: _regra_torre(ctx, c)))(_c_)


# ------------------------------------------------------------------ comando / segurança
@regra("emergencia")
def _emerg(ctx):
    ev = ctx.buscar("emergencia", limite=0)
    if ev:
        return Resultado(CONFORME, t("Emergency stop devices present ({n} pages).", n=len({e.pagina for e in ev})), ev[:5], "alta")
    return Resultado(NAO_CONFORME, t("No emergency stop device found."), [], "media",
                     encontrado=t("No emergency stop device in the diagram"), exigido=t("Emergency stop device(s) (NR-12 12.6)"),
                     por_ausencia=True)


@regra("circuito_seguranca")
def _seg(ctx):
    ev = ctx.buscar("rele_seguranca")
    if ev:
        return Resultado(CONFORME, t("Emergency stop handled by a safety relay/safety PLC."), ev[:4], "media")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Safety relay or safety PLC not identified; the emergency stop may rely only on the standard PLC."))


@regra("rearme")
def _rearme(ctx):
    return _presenca(ctx, "rearme", t("Reset command present."), t("Reset command not identified."))


@regra("rearme_espe")
def _rearme_espe(ctx):
    pags = ctx.paginas_com("cortina")
    ev = ctx.buscar("rearme", pags) or ctx.buscar("rearme")
    if ev:
        return Resultado(CONFORME, t("Light curtain/scanner present and reset identified. Confirm manual reset for the ESPE."),
                         ctx.buscar("cortina")[:2] + ev[:2], "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Light curtain/scanner present, manual reset not identified."), ctx.buscar("cortina")[:3])


@regra("sto")
def _sto(ctx):
    return _presenca(ctx, "sto", t("Drive STO function wired to the safety circuit."),
                     t("Servos/inverters present without an identified STO in the diagram."))


@regra("bimanual")
def _bim(ctx):
    seg = ctx.buscar("rele_seguranca")
    if seg:
        return Resultado(CONFORME, t("Two-hand control present with a safety relay/PLC. Confirm type IIIC."),
                         ctx.buscar("bimanual")[:2] + seg[:2], "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Two-hand control without identified safety monitoring."), ctx.buscar("bimanual")[:3])


@regra("seletor_modos")
def _modos(ctx):
    return _presenca(ctx, "seletor_modo", t("Operating mode selector present. Key/password lock: verify."),
                     t("Mode selector not identified."), "baixa")


@regra("habilitacao")
def _hab(ctx):
    return _presenca(ctx, "habilitacao", t("Enabling device/teach pendant present."),
                     t("3-position enabling device not mentioned (usually part of the robot teach pendant)."))


@regra("trava_porta")
def _trava(ctx):
    return _presenca(ctx, "trava_porta", t("Interlocked/locked doors identified. Confirm guard locking."),
                     t("Door interlocking not identified."))


@regra("pressostato")
def _press(ctx):
    return _presenca(ctx, "pressostato", t("Air pressure monitoring present."),
                     t("Pressure switch/pressure monitoring not identified."), "media")


@regra("processo_solda")
def _proc(ctx):
    arco, res = ctx.buscar("solda_arco"), ctx.buscar("solda_resistencia")
    if arco or res:
        tipos = [t(n) for n, e in (("arc", arco), ("resistance/spot", res)) if e]
        return Resultado(CONFORME, t("Welding process identified: {tipos}.", tipos=", ".join(tipos)), (arco[:2] + res[:2]), "media")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Welding process (arc/resistance) not identified in the diagram."))


# ------------------------------------------------------------------ documentação
_CJK = re.compile(r"[一-鿿]+")
_PAL = re.compile(r"[a-z]{2,}")


def medir_idioma(doc: Documento) -> dict[str, int]:
    pt = en = zh = 0
    for p in doc.paginas_pdf:
        for l in p.linhas:
            zh += len(_CJK.findall(l.norm))
            for t in _PAL.findall(l.norm):
                pt += t in PT_MARCADORES
                en += t in EN_MARCADORES
    return {"pt": pt, "en": en, "zh": zh}


@regra("idioma_portugues")
def _idioma(ctx):
    m = medir_idioma(ctx.doc)
    tot = sum(m.values()) or 1
    frac = m["pt"] / tot
    ev = [Evidencia(0, t("markers: PT {pt} · EN {en} · ZH {zh} → {frac:.0%} Portuguese", pt=m["pt"], en=m["en"], zh=m["zh"], frac=frac))]
    if frac >= 0.6:
        return Resultado(CONFORME, t("Diagram predominantly in Portuguese."), ev, "alta")
    if frac >= 0.3:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Diagram partially in Portuguese."), ev, "media")
    outros = t(" and ").join(t(n) for n, k in (("Chinese", "zh"), ("English", "en")) if m[k] > m["pt"]) or t("another language")
    return Resultado(NAO_CONFORME, t("Diagram is not in Portuguese (NR-12 12.5.17 / 12.13)."), ev, "alta",
                     encontrado=t("Text mostly in {outros} ({frac:.0%} of the language markers are Portuguese)", outros=outros, frac=frac),
                     exigido=t("Diagram in Portuguese (NR-12 12.5.17 / 12.13)"))


_DIAGRAMA_SEG = re.compile(r"(diagrama|circuito|esquema) de seguranca|safety (circuit|diagram)|安全回路|安全电路")


@regra("seguranca_portugues")
def _seg_pt(ctx):
    """SEG-03: o diagrama de segurança precisa existir E estar em português (antes bastava achar '安全回路')."""
    ev = ctx.buscar(_DIAGRAMA_SEG)
    if not ev:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Safety circuit diagram not identified."), [], "media")
    m = medir_idioma(ctx.doc)
    frac = m["pt"] / (sum(m.values()) or 1)
    if frac >= 0.6:
        return Resultado(CONFORME, t("Safety circuit diagram in Portuguese. Confirm the engineer's ART."), ev[:3], "baixa")
    if frac >= 0.3:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Safety circuit diagram only partially in Portuguese."), ev[:3], "media")
    return Resultado(NAO_CONFORME, t("Safety circuit diagram is not in Portuguese (NR-12 12.5.17)."), ev[:3], "alta",
                     encontrado=t("Safety circuit diagram with {frac:.0%} of the language markers in Portuguese", frac=frac),
                     exigido=t("Safety system diagram in Portuguese (NR-12 12.5.17)"))


@regra("documentacao_bom")
def _bom(ctx):
    if ctx.bom:
        return Resultado(CONFORME, t("Diagrams + parts list (BOM) available."),
                         [Evidencia(n, t("parts list")) for n in ctx.bom[:5]], "media")
    # sem lista de peças no PDF não prova que ela não exista: pedir ao fornecedor (não é não conformidade)
    return Resultado(EVIDENCIA_INSUFICIENTE, t("No parts list (manufacturer/part number) in the diagram PDF. Request the BOM from the supplier."),
                     [], "media")


# ------------------------------------------------------------------ base normativa NR-10/NR-12 (v1.4)
_V_ALIM = re.compile(r"(?<![\d.])(220|230|380|400|415|440|460|480|690)\s*v(?:ac|ca)?\b")
_HZ = re.compile(r"(?<!\d)(50|60)\s*hz")


def valores_junto_unidade(ctx, unidade: str, valores: str = r"\d+(?:[.,]\d+)?", dy: float = 14, dx: float = 120) -> list[tuple[Evidencia, str]]:
    """Valores escritos em outra célula da mesma linha da unidade (folhas de dados EPLAN: 'HZ ...... 50').

    Procura, na mesma altura (|Δy| ≤ dy pt), o número mais próximo à direita (≤ dx pt) ou à esquerda (≤ dx/2)
    de uma palavra que é exatamente a unidade (ex.: 'hz', 'kva')."""
    rx_u, rx_v = re.compile(rf"^{unidade}$", re.I), re.compile(rf"^{valores}$")
    out = []
    for p in ctx.doc.paginas:
        nums = [w for w in p.palavras if rx_v.match(w.texto)]
        for u in (w for w in p.palavras if rx_u.match(w.texto)):
            cand = [(abs(n.x0 - u.x1) if n.x0 >= u.x1 else (u.x0 - n.x1) * 2, n) for n in nums
                    if abs(n.cy - u.cy) <= dy and (0 <= n.x0 - u.x1 <= dx or 0 <= u.x0 - n.x1 <= dx / 2)]
            if cand:
                n = min(cand, key=lambda c: c[0])[1]
                bbox = (min(u.x0, n.x0), min(u.top, n.top), max(u.x1, n.x1), max(u.bottom, n.bottom))
                out.append((Evidencia(p.numero, f"{n.texto} {u.texto}", bbox), n.texto))
    return out


@regra("dados_alimentacao")
def _dados_alim(ctx):
    v, hz = ctx.buscar(_V_ALIM), ctx.buscar(_HZ, limite=0)
    freqs = {m[1] for e in hz for m in _HZ.finditer(normalizar(e.trecho))}
    tabela = valores_junto_unidade(ctx, "hz", r"50|60")  # 'HZ' e o valor em células separadas
    freqs |= {val for _, val in tabela}
    hz = hz + [e for e, _ in tabela]
    if freqs == {"50"}:
        return Resultado(NAO_CONFORME, t("The diagram states a 50 Hz supply; the Brazilian network is 60 Hz."), hz[:3], "media",
                         encontrado="50 Hz", exigido=t("{f} supply (IEC 60204-1 4.3.2)", f=PARAMETROS.get("P_FREQ", "60 Hz")))
    if v and "60" in freqs:
        return Resultado(CONFORME, t("Supply voltage and 60 Hz frequency stated. Confirm they match the plant network."),
                         v[:2] + [e for e in hz if "60" in normalizar(e.trecho)][:2], "media")
    falta = [x for x, ok in ((t("voltage"), v), (t("frequency"), "60" in freqs)) if not ok]
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Supply data not stated in the diagram: {f}.", f=", ".join(falta)), v[:2] + hz[:2])


_KA = re.compile(r"(\d+(?:[.,]\d+)?)\s*ka\b")
_SCCR = re.compile(r"sccr|\bicw\b|short[- ]circuit (current )?rating|corrente (suportavel )?de curto|短路电流|短时耐受")


def _valores_ka(evs) -> list[float]:
    return [float(m[1].replace(",", ".")) for e in evs for m in _KA.finditer(normalizar(e.trecho))]


@regra("sccr")
def _sccr(ctx):
    ev = [e for e in ctx.buscar(_SCCR, limite=0) if _KA.search(normalizar(e.trecho))]
    if not ev:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Short-circuit current rating (SCCR, kA) of the equipment not stated."))
    vals, icc = _valores_ka(ev), param_num("P_ICC_KA")
    if icc and vals and max(vals) < icc:
        return Resultado(NAO_CONFORME, t("Equipment SCCR below the prospective short-circuit current at the connection point."), ev[:3], "media",
                         encontrado=t("SCCR {v:g} kA", v=max(vals)), exigido=t("SCCR ≥ {i:g} kA (IEC 60204-1 7.10)", i=icc))
    nota = "" if icc else t(" Prospective short-circuit current not defined in the parameters: compare manually.")
    return Resultado(CONFORME, t("SCCR stated in the diagram.") + nota, ev[:3], "media" if icc else "baixa")


@regra("capacidade_interrupcao")
def _icu(ctx):
    ev = ctx.buscar(_KA, limite=0)
    vals = _valores_ka(ev)
    if not vals:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Breaking capacity (kA) of the protective devices not stated."),
                         ctx.buscar("protecao_ramal")[:2])
    icc = param_num("P_ICC_KA")
    if icc and max(vals) < icc:
        return Resultado(NAO_CONFORME, t("No protective device with breaking capacity equal to or above the prospective short-circuit current."),
                         ev[:4], "media", encontrado=t("Highest breaking capacity stated: {v:g} kA", v=max(vals)),
                         exigido=t("Main protective device with Icu ≥ {i:g} kA (IEC 60204-1 7.2)", i=icc))
    nota = t("Confirm the main breaker and the back-up coordination of the branches.") if icc else \
        t("Prospective short-circuit current not defined in the parameters: compare manually.")
    return Resultado(CONFORME, t("Breaking capacities stated (max. {v:g} kA). {n}", v=max(vals), n=nota), ev[:3], "baixa")


_VCA_ALTA = re.compile(r"(?<![\d.])(100|110|115|120|127|200|220|230|240)\s*v\s*(ac|ca|vca|~)|\b(ac|ca)\s*(110|115|120|127|220|230|240)\s*v")
_INTERFACE = re.compile(LEX["botoeira"].pattern + "|" + LEX["emergencia"].pattern + "|" + LEX["seletor_modo"].pattern
                        + r"|pedal|\bhmi\b|\bihm\b|chave de seguranca|safety switch|按钮|急停", re.I)


@regra("tensao_interface")
def _tensao_interface(ctx):
    ev = [e for e in ctx.buscar(_VCA_ALTA, ctx.paginas_com("botoeira") or None, limite=0)
          if _INTERFACE.search(normalizar(e.trecho))]
    if ev:
        return Resultado(NAO_CONFORME, t("Operator interface component supplied above extra-low voltage."), ev[:4], "media",
                         encontrado=t("AC voltage above 25 V on buttons/operator devices"),
                         exigido=t("Operator interface ≤ 25 VAC or ≤ 60 VDC (NR-12 12.4.13 b))"))
    f = ctx.buscar("fonte_24")
    if f:
        return Resultado(CONFORME, t("Control/operator interface supplied at 24 Vdc; no higher voltage found on operator devices."), f[:3], "media")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Operator interface voltage not identified."))


def _agregar(resultados: list[Resultado], ok_msg: str, parcial_msg: str, nada_msg: str) -> Resultado:
    ncs = [r for r in resultados if r.status == NAO_CONFORME]
    oks = [r for r in resultados if r.status == CONFORME]
    if ncs:
        return Resultado(NAO_CONFORME, " ".join(r.observacao for r in ncs), [e for r in ncs for e in r.evidencias][:6], "baixa",
                         encontrado="; ".join(r.encontrado for r in ncs if r.encontrado),
                         exigido="; ".join(r.exigido for r in ncs if r.exigido))
    evs = [e for r in oks for e in r.evidencias[:2]][:6]
    if oks and len(oks) == len(resultados):
        return Resultado(CONFORME, ok_msg, evs, "media")
    if oks:
        faltas = " ".join(r.observacao for r in resultados if r.status != CONFORME)
        return Resultado(EVIDENCIA_INSUFICIENTE, f"{parcial_msg} {faltas}", evs, "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, nada_msg, [e for r in resultados for e in r.evidencias[:1]][:4])


@regra("cores_botoes")
def _cores_botoes(ctx):
    return _agregar([REGRAS[f"cor_botao_{f}"](ctx) for f in ("emergencia", "partida", "rearme", "parada")],
                    t("Button colors consistent with IEC 60204-1 (emergency stop, start, reset, stop)."),
                    t("Only some button colors could be confirmed."), t("Button colors not identified in the diagram."))


@regra("torre_cores")
def _torre_cores(ctx):
    return _agregar([REGRAS[f"torre_{c}"](ctx) for c in ("vermelho", "amarelo", "verde")],
                    t("Light tower with red, yellow and green signals."),
                    t("Light tower found, but not every color is indicated."),
                    t("Light tower/signal lamp not identified."))


def avaliar_termos(ctx, item: dict) -> Resultado:
    """Verificação genérica pelos regex da planilha: todos os grupos precisam aparecer (PROIBICAO: nenhum)."""
    from .i18n import campo
    req = campo(item, "exigencia")
    grupos = [re.compile(p, re.I) for p in item.get("termos") or []]
    if not grupos:
        return Resultado(EVIDENCIA_INSUFICIENTE, t("No search terms defined for this item."), origem="classificacao")
    achados = [ctx.buscar(g) for g in grupos]
    if item.get("proibicao"):
        evs = [e for a in achados for e in a]
        if evs:
            return Resultado(NAO_CONFORME, t("Prohibited item found in the diagram."), evs[:5], "media",
                             encontrado=evs[0].trecho, exigido=t("Must not be present"))
        return Resultado(CONFORME, t("Prohibited item not found in the diagram."), [], "baixa")
    faltam = sum(1 for a in achados if not a)
    evs = [a[0] for a in achados if a] + [e for a in achados for e in a[1:3]]
    if not faltam:
        return Resultado(CONFORME, t("Indication found in the diagram text. Confirm it meets the requirement."), evs[:5], "baixa")
    if faltam < len(grupos):
        return Resultado(EVIDENCIA_INSUFICIENTE, t("Only part of the required information was found in the diagram ({k} of {n}): {req}.",
                                                   k=len(grupos) - faltam, n=len(grupos), req=req), evs[:4], "baixa")
    return Resultado(EVIDENCIA_INSUFICIENTE, t("Not found in the diagram text: {req}.", req=req), [], "media")
