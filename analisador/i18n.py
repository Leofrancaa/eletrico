"""Idiomas da ferramenta: inglês (en, padrão), português (pt) e chinês (zh).

- t("texto em inglês", **valores): devolve o texto no idioma atual (o inglês é a chave do catálogo;
  sem tradução, cai no inglês). Os valores são aplicados com str.format.
- campo(item, "exigencia"): texto do requisito no idioma atual (dados/requisitos_i18n.json).
- O idioma vale para a análise inteira (definido antes de analisar); o relatório sai no mesmo idioma.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

IDIOMAS = ("en", "pt", "zh")
NOMES = {"en": "English", "pt": "Português", "zh": "中文"}
_atual = "en"


def definir(idioma: str) -> str:
    global _atual
    _atual = idioma if idioma in IDIOMAS else "en"
    return _atual


def atual() -> str:
    return _atual


def t(texto: str, **kw) -> str:
    modelo = CATALOGO.get(texto, {}).get(_atual, texto) if _atual != "en" else texto
    if isinstance(modelo, tuple):  # (singular, plural) escolhido por n
        modelo = modelo[0] if kw.get("n") == 1 else modelo[1]
    return modelo.format(**kw) if kw else modelo


# ------------------------------------------------------------------ requisitos
def _arquivo_i18n() -> Path:
    if getattr(sys, "frozen", False):
        externo = Path(sys.executable).parent / "dados" / "requisitos_i18n.json"
        return externo if externo.exists() else Path(sys._MEIPASS) / "dados" / "requisitos_i18n.json"
    return Path(__file__).resolve().parent.parent / "dados" / "requisitos_i18n.json"


_REQ: dict | None = None


def _req() -> dict:
    global _REQ
    if _REQ is None:
        try:
            _REQ = json.loads(_arquivo_i18n().read_text(encoding="utf-8"))
        except Exception:  # sem o arquivo, os requisitos ficam em inglês
            _REQ = {}
    return _REQ


def campo(item: dict, nome: str) -> str:
    """categoria | referencia | exigencia | especificacao no idioma atual (fallback: inglês)."""
    from .parametros import substituir
    if _atual != "en":
        v = _req().get(_atual, {}).get(item.get("id"), {}).get(nome)
        if v is not None:
            return substituir(v, _atual)
    return substituir(item.get(nome) or "", _atual)


def clausulas_traduzidas() -> list[dict]:
    """Cláusulas gerais do TA no idioma atual (vazio no inglês: vêm de requisitos.json)."""
    return _req().get(_atual, {}).get("_clausulas", []) if _atual != "en" else []


def nome_parametro(codigo: str) -> str:
    """Descrição do parâmetro do cliente no idioma atual."""
    from .parametros import _INFO
    info = _INFO.get(codigo, {})
    return info.get(_atual) or info.get("en") or codigo


def categoria(nome_en: str) -> str:
    """Nome de categoria (inglês) traduzido, a partir de qualquer item dessa categoria."""
    if _atual == "en":
        return nome_en
    if not hasattr(categoria, "_mapa"):
        categoria._mapa = {}
    mapa = categoria._mapa.setdefault(_atual, {})
    if not mapa:
        try:
            base = json.loads((_arquivo_i18n().parent / "requisitos.json").read_text(encoding="utf-8"))["itens"]
            trad = _req().get(_atual, {})
            for it in base:
                if it["id"] in trad:
                    mapa.setdefault(it["categoria"], trad[it["id"]]["categoria"])
        except Exception:
            pass
    return mapa.get(nome_en, nome_en)


# ------------------------------------------------------------------ catálogo (en -> pt, zh)
def _c(*linhas):
    return {en: {"pt": pt, "zh": zh} for en, pt, zh in linhas}


CATALOGO = _c(
    # ---------------- nomes curtos
    ("red", "vermelho", "红色"), ("yellow", "amarelo", "黄色"), ("green", "verde", "绿色"), ("blue", "azul", "蓝色"),
    ("white", "branco", "白色"), ("black", "preto", "黑色"), ("grey", "cinza", "灰色"),
    ("emergency stop", "emergência", "急停"), ("reset", "rearme", "复位"), ("start", "partida", "启动"),
    ("stop", "parada", "停止"),
    ("socket outlets", "tomadas", "插座"), ("motors", "motores", "电机"),
    ("servo/inverter drives", "servos/inversores", "伺服/变频器"), ("arc welding", "solda a arco", "电弧焊"),
    ("resistance welding", "solda por resistência", "电阻焊"), ("light curtain/scanner", "cortina de luz/scanner", "光幕/扫描仪"),
    ("turntable/positioner", "mesa giratória/posicionador", "转台/变位机"), ("two-hand control", "comando bimanual", "双手控制"),
    ("wireless control", "comando sem fio", "无线控制"), ("robot", "robô", "机器人"), ("light tower", "torre luminosa", "三色灯塔"),
    ("neutral conductor", "condutor neutro", "中性导体"),
    ("arc", "arco", "电弧焊"), ("resistance/spot", "resistência/ponto", "电阻焊/点焊"),
    ("Chinese", "chinês", "中文"), ("English", "inglês", "英文"), ("another language", "outro idioma", "其他语言"),
    (" and ", " e ", "和"), ("parts list", "lista de peças", "零件清单"),
    ("Compliant", "Conforme", "符合"), ("Non-compliant", "Não conforme", "不符合"),
    ("Not identified", "Não identificado", "未识别"), ("Human review", "Revisão humana", "人工审核"),
    ("Document required", "Requer documento", "需要文件"), ("Inspection required", "Requer inspeção", "需要现场检查"),
    ("Not applicable", "Não aplicável", "不适用"),
    ("Send to the ART team", "Enviar para a equipe de ART", "发送给 ART 团队"),
    ("Send to the ART team for verification", "Enviar ao time de ART para verificação", "提交 ART 团队核实"),
    ("high", "alta", "高"), ("medium", "média", "中"), ("low", "baixa", "低"),
    ("rule", "regra", "规则"), ("AI", "IA", "AI"), ("classification", "classificação", "分类"),
    ("AI / human", "IA / humana", "AI / 人工"), ("document", "documento", "文件"), ("on site", "em campo", "现场"),
    ("where to look", "onde olhar", "查看位置"), ("possible issue", "possível problema", "可能的问题"),
    ("nothing conclusive", "nada conclusivo", "无明确结论"),
    ("yes", "sim", "是"),

    # ---------------- regras: alimentação
    ("Incoming power supply point identified. Confirm it is the only one.",
     "Ponto de entrada de alimentação identificado. Confirme que é o único.", "已识别电源进线点。请确认其为唯一进线点。"),
    ("Incoming power supply point (L1/L2/L3/PE terminals) not identified.",
     "Ponto de entrada de alimentação (bornes L1/L2/L3/PE) não identificado.", "未识别电源进线点（L1/L2/L3/PE 端子）。"),
    ("PE terminal present on the incoming supply page.", "Borne PE presente na página de entrada de alimentação.",
     "电源进线页上有 PE 端子。"),
    ("PE terminal not found next to the incoming supply.", "Borne PE não encontrado junto à entrada de alimentação.",
     "电源进线处未找到 PE 端子。"),
    ("Main disconnect switch/breaker identified. Lockability in the O position and handle height: verify on site.",
     "Seccionador/disjuntor geral identificado. Bloqueio na posição O e altura da manopla: verificar em campo.",
     "已识别总隔离开关/断路器。O 位置上锁功能和手柄高度：须现场核实。"),
    ("Main disconnect switch not identified in the diagram.", "Seccionador geral não identificado no diagrama.",
     "图纸中未识别总隔离开关。"),
    ("Knife-type switch shown in the diagram.", "Chave tipo faca no diagrama.", "图纸中有刀闸开关。"),
    ("Knife-type switch used as disconnecting device", "Chave tipo faca usada como dispositivo de seccionamento",
     "使用刀闸开关作为隔离装置"),
    ("Switch-disconnector or circuit breaker (no knife-type switch)", "Seccionador ou disjuntor (sem chave tipo faca)",
     "隔离开关或断路器（不得使用刀闸开关）"),
    ("No knife-type switch; the disconnecting device is a breaker/switch-disconnector.",
     "Sem chave tipo faca; o seccionamento é feito por disjuntor/seccionador.", "无刀闸开关；隔离装置为断路器/隔离开关。"),
    ("Disconnecting device not identified.", "Dispositivo de seccionamento não identificado.", "未识别隔离装置。"),
    ("Power distribution diagram present.", "Diagrama de distribuição de potência presente.", "有配电图。"),
    ("Single-line/power distribution diagram not identified.", "Diagrama unifilar/de distribuição de potência não identificado.",
     "未识别单线图/配电图。"),

    # ---------------- proteção
    ("Motor protection (motor circuit breaker/thermal relay) identified.",
     "Proteção de motor (disjuntor-motor/relé térmico) identificada.", "已识别电机保护（电机保护断路器/热继电器）。"),
    ("Servo/inverter drives (built-in protection). Confirm that every motor > 0.5 kW is fed through them.",
     "Servos/inversores (proteção embutida). Confirme que todo motor > 0,5 kW é alimentado por eles.",
     "伺服/变频器（内置保护）。请确认所有 > 0.5 kW 的电机均经其供电。"),
    ("Motors detected, no overload protection identified.", "Motores detectados, sem proteção de sobrecarga identificada.",
     "检测到电机，但未识别过载保护。"),
    ("Phase failure/sequence relay identified.", "Relé de falta/sequência de fase identificado.", "已识别缺相/相序继电器。"),
    ("Phase sequence/failure relay not found. Required if phase reversal creates a hazard (direct-on-line AC motors).",
     "Relé de sequência/falta de fase não encontrado. Exigido se a inversão de fase gerar risco (motores CA de partida direta).",
     "未找到相序/缺相继电器。若相序反转会造成危险（直接启动的交流电机），则必须设置。"),
    ("Surge protective device (SPD) identified.", "Dispositivo de proteção contra surtos (DPS) identificado.",
     "已识别浪涌保护器（SPD）。"),
    ("No surge protective device (SPD) found in the diagram; the TA requires a class II SPD in the main panel.",
     "Nenhum dispositivo de proteção contra surtos (DPS) no diagrama; o TA exige DPS classe II no painel principal.",
     "图纸中未找到浪涌保护器（SPD）；技术协议要求主电柜安装 II 级 SPD。"),
    ("No SPD anywhere in the diagram", "Nenhum DPS em todo o diagrama", "整套图纸中没有 SPD"),
    ("Class II SPD in the main panel (NBR 5419-4)", "DPS classe II no painel principal (NBR 5419-4)",
     "主电柜安装 II 级 SPD（NBR 5419-4）"),
    ("Socket outlet(s) with RCD protection identified.", "Tomada(s) com proteção DR identificada(s).", "已识别带 RCD 保护的插座。"),
    ("Socket outlet(s) in the diagram without an identified 30 mA RCD.",
     "Tomada(s) no diagrama sem DR de 30 mA identificado.", "图纸中的插座未识别 30 mA RCD。"),
    ("Socket outlet(s) without RCD protection", "Tomada(s) sem proteção DR", "插座无 RCD 保护"),
    ("30 mA RCD protecting the socket outlets", "DR de 30 mA protegendo as tomadas", "插座由 30 mA RCD 保护"),
    ("24 Vdc control power supply not identified.", "Fonte de comando 24 Vcc não identificada.", "未识别 24 Vdc 控制电源。"),
    ("24 Vdc power supply with branch protection identified.", "Fonte 24 Vcc com proteção dos ramais identificada.",
     "已识别带分路保护的 24 Vdc 电源。"),
    ("24 Vdc power supply identified, branch protection not found.",
     "Fonte 24 Vcc identificada, proteção dos ramais não encontrada.", "已识别 24 Vdc 电源，但未找到分路保护。"),
    ("Residual voltage/discharge time warning present in the diagram. Confirm the label on the panel.",
     "Aviso de tensão residual/tempo de descarga no diagrama. Confirme a etiqueta no painel.",
     "图纸中有残余电压/放电时间警告。请确认电柜上的标签。"),
    ("Servos/inverters present but no residual voltage/discharge time warning.",
     "Há servos/inversores, mas sem aviso de tensão residual/tempo de descarga.", "有伺服/变频器，但没有残余电压/放电时间警告。"),

    # ---------------- aterramento / cabos
    ("Grounding/PE documented ({n} pages with a PE conductor).",
     ("Aterramento/PE documentado ({n} página com condutor PE).", "Aterramento/PE documentado ({n} páginas com condutor PE)."), "接地/PE 已在图纸中体现（{n} 页有 PE 导体）。"),
    ("Grounding/equipotential bonding diagram not identified.", "Diagrama de aterramento/equipotencialização não identificado.",
     "未识别接地/等电位联结图。"),
    ("{cabo} → phase {s1:g} mm², PE {pe:g} mm² (min. {minimo:g} mm²)",
     "{cabo} → fase {s1:g} mm², PE {pe:g} mm² (mín. {minimo:g} mm²)", "{cabo} → 相线 {s1:g} mm²，PE {pe:g} mm²（最小 {minimo:g} mm²）"),
    ("{cabo} → PE {pe:g} mm² for {s1:g} mm² phases (p. {pags})",
     "{cabo} → PE {pe:g} mm² para fases de {s1:g} mm² (p. {pags})", "{cabo} → 相线 {s1:g} mm² 配 PE {pe:g} mm²（第 {pags} 页）"),
    ("PE ≥ {minimo:g} mm² for {s1:g} mm² phases", "PE ≥ {minimo:g} mm² para fases de {s1:g} mm²",
     "相线 {s1:g} mm² 时 PE ≥ {minimo:g} mm²"),
    ("{exi} (IEC 60204-1 Table 1)", "{exi} (IEC 60204-1 Tabela 1)", "{exi}（IEC 60204-1 表 1）"),
    ("Cable(s) with a PE conductor smaller than IEC 60204-1 Table 1.",
     "Cabo(s) com condutor PE menor que a Tabela 1 da IEC 60204-1.", "电缆的 PE 导体截面小于 IEC 60204-1 表 1 的要求。"),
    ("PE cross-sections of multi-core cables meet Table 1.", "Seções de PE dos cabos multipolares atendem à Tabela 1.",
     "多芯电缆的 PE 截面符合表 1。"),
    ("No cable specification with an explicit PE cross-section (e.g. 3x16+1x16).",
     "Nenhuma especificação de cabo com seção de PE explícita (ex.: 3x16+1x16).", "没有明确标注 PE 截面的电缆规格（如 3x16+1x16）。"),
    ("Cable specifications (n x mm²) not found.", "Especificações de cabo (n x mm²) não encontradas.", "未找到电缆规格（n x mm²）。"),
    ("{n} cable(s) with cross-section < 0.5 mm². Only acceptable for electronic data/signal transmission (Table 5). Confirm their function.",
     "{n} cabo(s) com seção < 0,5 mm². Só é aceitável para transmissão de dados/sinais eletrônicos (Tabela 5). Confirme a função.",
     "{n} 根电缆截面 < 0.5 mm²。仅可用于电子数据/信号传输（表 5）。请确认其用途。"),
    ("{n} cable specifications ≥ 0.5 mm². Confirm ≥ 1.5 mm² for power circuits outside the panel.",
     "{n} especificações de cabo ≥ 0,5 mm². Confirme ≥ 1,5 mm² para circuitos de potência fora do painel.",
     "{n} 处电缆规格 ≥ 0.5 mm²。请确认柜外动力回路 ≥ 1.5 mm²。"),
    ("Cable/terminal tables present (basis for wire markers). Physical marking: verify on site.",
     "Tabelas de cabos/bornes presentes (base para as anilhas). Marcação física: verificar em campo.",
     "有电缆/端子表（线号依据）。实物标识：须现场核实。"),
    ("No cable/terminal table or identifiable wire numbering.", "Sem tabela de cabos/bornes ou numeração de fios identificável.",
     "没有电缆/端子表或可识别的线号。"),
    ("Shielded cables/EMC measures mentioned.", "Cabos blindados/medidas de EMC mencionados.", "提及屏蔽电缆/EMC 措施。"),
    ("Servos/inverters present but no shielded cables indicated.", "Há servos/inversores, mas sem cabos blindados indicados.",
     "有伺服/变频器，但未标明屏蔽电缆。"),
    ("{n} reference designations following IEC 81346 (e.g. {ex}).", "{n} designações de referência conforme IEC 81346 (ex.: {ex}).",
     "{n} 个符合 IEC 81346 的参照代号（如 {ex}）。"),
    ("Few reference designations following IEC 81346 ({n}).", "Poucas designações de referência conforme IEC 81346 ({n}).",
     "符合 IEC 81346 的参照代号很少（{n} 个）。"),
    ("Enclosure IP rating not stated in the diagram.", "Grau IP dos invólucros não informado no diagrama.", "图纸中未注明外壳 IP 等级。"),
    ("IP rating below IP54 stated.", "Grau IP abaixo de IP54 informado.", "标注的 IP 等级低于 IP54。"),
    ("IP54 or higher (IP65 near the welding process)", "IP54 ou superior (IP65 próximo ao processo de solda)",
     "IP54 或更高（焊接工艺附近 IP65）"),
    ("IP rating ≥ IP54 stated.", "Grau IP ≥ IP54 informado.", "标注的 IP 等级 ≥ IP54。"),

    # ---------------- cores
    ("Green-yellow PE conductor indicated.", "Condutor PE verde-amarelo indicado.", "已标明黄绿色 PE 导体。"),
    ("Green-yellow PE color not indicated in the diagram/legend.", "Cor verde-amarela do PE não indicada no diagrama/legenda.",
     "图纸/图例中未标明 PE 的黄绿色。"),
    ("(Light) blue color indicated; confirm it is used for the neutral.",
     "Cor azul (claro) indicada; confirme que é usada no neutro.", "已标明（浅）蓝色；请确认用于中性线。"),
    ("Neutral present, no light blue color indicated.", "Neutro presente, sem cor azul-claro indicada.",
     "有中性线，但未标明浅蓝色。"),
    ("Black conductor color indicated; confirm it is used for power circuits.",
     "Cor preta de condutor indicada; confirme que é usada nos circuitos de potência.", "已标明黑色导线；请确认用于动力回路。"),
    ("Power conductor colors not indicated.", "Cores dos condutores de potência não indicadas.", "未标明动力导线颜色。"),
    ("Blue color indicated; confirm it is used for DC control circuits.",
     "Cor azul indicada; confirme que é usada nos circuitos de comando CC.", "已标明蓝色；请确认用于直流控制回路。"),
    ("DC control conductor colors not indicated.", "Cores dos condutores de comando CC não indicadas.", "未标明直流控制导线颜色。"),
    ("{linha}  [colors: {cores}]", "{linha}  [cores: {cores}]", "{linha}  [颜色：{cores}]"),
    ("{Func} button with a color outside the allowed set ({perm}).",
     "Botão de {func} com cor fora do conjunto permitido ({perm}).", "{func}按钮颜色不在允许范围内（{perm}）。"),
    ("{Func} button color: {achadas}", "Cor do botão de {func}: {achadas}", "{func}按钮颜色：{achadas}"),
    ("{perm} (IEC 60204-1 Table 2)", "{perm} (IEC 60204-1 Tabela 2)", "{perm}（IEC 60204-1 表 2）"),
    ("Inconsistent colors for {func} buttons; review.", "Cores inconsistentes nos botões de {func}; revisar.",
     "{func}按钮颜色不一致；请复核。"),
    ("{Func} button(s) with the correct color.", "Botão(ões) de {func} com a cor correta.", "{func}按钮颜色正确。"),
    ("Color of the {func} buttons not identified in the diagram.", "Cor dos botões de {func} não identificada no diagrama.",
     "图纸中未识别{func}按钮的颜色。"),
    ("Light tower/signal lamp not identified.", "Torre luminosa/sinaleiro não identificado.", "未识别三色灯塔/信号灯。"),
    ("Light tower with a {cor} signal.", "Torre luminosa com sinal {cor}.", "三色灯塔有{cor}信号。"),
    ("Light tower found, {cor} color not indicated.", "Torre luminosa encontrada, cor {cor} não indicada.",
     "已找到三色灯塔，但未标明{cor}。"),

    # ---------------- comando / segurança
    ("Emergency stop devices present ({n} pages).", ("Dispositivos de parada de emergência presentes ({n} página).", "Dispositivos de parada de emergência presentes ({n} páginas)."),
     "有急停装置（{n} 页）。"),
    ("No emergency stop device found.", "Nenhum dispositivo de parada de emergência encontrado.", "未找到急停装置。"),
    ("No emergency stop device in the diagram", "Nenhum dispositivo de parada de emergência no diagrama", "图纸中没有急停装置"),
    ("Emergency stop device(s) (NR-12 12.6)", "Dispositivo(s) de parada de emergência (NR-12 12.6)", "急停装置（NR-12 12.6）"),
    ("Emergency stop handled by a safety relay/safety PLC.", "Emergência tratada por relé de segurança/CLP de segurança.",
     "急停由安全继电器/安全 PLC 处理。"),
    ("Safety relay or safety PLC not identified; the emergency stop may rely only on the standard PLC.",
     "Relé ou CLP de segurança não identificado; a emergência pode depender só do CLP comum.",
     "未识别安全继电器或安全 PLC；急停可能仅依赖普通 PLC。"),
    ("Reset command present.", "Comando de rearme presente.", "有复位指令。"),
    ("Reset command not identified.", "Comando de rearme não identificado.", "未识别复位指令。"),
    ("Light curtain/scanner present and reset identified. Confirm manual reset for the ESPE.",
     "Cortina de luz/scanner presente e rearme identificado. Confirme o rearme manual da ESPE.",
     "有光幕/扫描仪并已识别复位。请确认 ESPE 为手动复位。"),
    ("Light curtain/scanner present, manual reset not identified.", "Cortina de luz/scanner presente, rearme manual não identificado.",
     "有光幕/扫描仪，但未识别手动复位。"),
    ("Drive STO function wired to the safety circuit.", "Função STO dos acionamentos ligada ao circuito de segurança.",
     "驱动器 STO 功能已接入安全回路。"),
    ("Servos/inverters present without an identified STO in the diagram.",
     "Há servos/inversores sem STO identificado no diagrama.", "有伺服/变频器，但图纸中未识别 STO。"),
    ("Two-hand control present with a safety relay/PLC. Confirm type IIIC.",
     "Comando bimanual com relé/CLP de segurança. Confirme o tipo IIIC.", "双手控制带安全继电器/PLC。请确认为 IIIC 型。"),
    ("Two-hand control without identified safety monitoring.", "Comando bimanual sem monitoramento de segurança identificado.",
     "双手控制未识别安全监控。"),
    ("Operating mode selector present. Key/password lock: verify.",
     "Seletor de modo de operação presente. Bloqueio por chave/senha: verificar.", "有运行模式选择器。钥匙/密码锁定：须核实。"),
    ("Mode selector not identified.", "Seletor de modo não identificado.", "未识别模式选择器。"),
    ("Enabling device/teach pendant present.", "Dispositivo de habilitação/teach pendant presente.", "有使能装置/示教器。"),
    ("3-position enabling device not mentioned (usually part of the robot teach pendant).",
     "Dispositivo de habilitação de 3 posições não mencionado (normalmente faz parte do teach pendant do robô).",
     "未提及三位使能装置（通常为机器人示教器的一部分）。"),
    ("Interlocked/locked doors identified. Confirm guard locking.",
     "Portas intertravadas/com bloqueio identificadas. Confirme o travamento da proteção.", "已识别联锁/锁定门。请确认防护锁定。"),
    ("Door interlocking not identified.", "Intertravamento das portas não identificado.", "未识别门联锁。"),
    ("Air pressure monitoring present.", "Monitoramento da pressão de ar presente.", "有气压监控。"),
    ("Pressure switch/pressure monitoring not identified.", "Pressostato/monitoramento de pressão não identificado.",
     "未识别压力开关/压力监控。"),
    ("Welding process identified: {tipos}.", "Processo de solda identificado: {tipos}.", "已识别焊接工艺：{tipos}。"),
    ("Welding process (arc/resistance) not identified in the diagram.",
     "Processo de solda (arco/resistência) não identificado no diagrama.", "图纸中未识别焊接工艺（电弧焊/电阻焊）。"),

    # ---------------- documentação
    ("markers: PT {pt} · EN {en} · ZH {zh} → {frac:.0%} Portuguese",
     "marcadores: PT {pt} · EN {en} · ZH {zh} → {frac:.0%} português", "语言标记：PT {pt} · EN {en} · ZH {zh} → 葡萄牙语占 {frac:.0%}"),
    ("Diagram predominantly in Portuguese.", "Diagrama predominantemente em português.", "图纸以葡萄牙语为主。"),
    ("Diagram partially in Portuguese.", "Diagrama parcialmente em português.", "图纸部分为葡萄牙语。"),
    ("Diagram is not in Portuguese (NR-12 12.5.17 / 12.13).", "Diagrama não está em português (NR-12 12.5.17 / 12.13).",
     "图纸不是葡萄牙语（NR-12 12.5.17 / 12.13）。"),
    ("Text mostly in {outros} ({frac:.0%} of the language markers are Portuguese)",
     "Texto majoritariamente em {outros} ({frac:.0%} dos marcadores de idioma são português)",
     "文字主要为{outros}（葡萄牙语标记仅占 {frac:.0%}）"),
    ("Diagram in Portuguese (NR-12 12.5.17 / 12.13)", "Diagrama em português (NR-12 12.5.17 / 12.13)",
     "图纸使用葡萄牙语（NR-12 12.5.17 / 12.13）"),
    ("Diagrams + parts list (BOM) available.", "Diagramas + lista de peças (BOM) disponíveis.", "有图纸 + 零件清单（BOM）。"),
    ("No parts list (manufacturer/part number) in the diagram PDF. Request the BOM from the supplier.",
     "Sem lista de peças (fabricante/código) no PDF do diagrama. Solicite o BOM ao fornecedor.",
     "图纸 PDF 中没有零件清单（制造商/订货号）。请提交 ART 团队 BOM。"),

    # ---------------- avaliação
    ("'{feat}' not detected in the diagram.", "'{feat}' não detectado no diagrama.", "图纸中未检测到“{feat}”。"),
    ("Requires interpreting the drawing: human review (or run with local AI).",
     "Exige interpretar o desenho: revisão humana (ou rode com a IA local).", "需要解读图纸：人工审核（或使用本地 AI）。"),
    ("Not verifiable from the diagram: requires a document (design calculation, ART, manual, report, datasheet).",
     "Não verificável pelo diagrama: exige documento (memorial de cálculo, ART, manual, laudo, datasheet).",
     "无法通过图纸核实：需要文件（设计计算书、ART、手册、报告、数据表）。"),
    ("Not verifiable from the diagram: requires on-site inspection/testing.",
     "Não verificável pelo diagrama: exige inspeção/ensaio em campo.", "无法通过图纸核实：需要现场检查/测试。"),

    # ---------------- IA local
    ("Ollama is not installed or not running on this computer.", "O Ollama não está instalado ou não está rodando neste computador.",
     "此电脑未安装或未运行 Ollama。"),
    ("Ollama is running, but the model {m} is not downloaded (ollama pull {m}).",
     "O Ollama está rodando, mas o modelo {m} não foi baixado (ollama pull {m}).", "Ollama 正在运行，但未下载模型 {m}（ollama pull {m}）。"),
    ("stopped after {n} consecutive failures ({e})", "interrompida após {n} falhas seguidas ({e})", "连续 {n} 次失败后已停止（{e}）"),
    ("AI {motivo}; human review.", "IA {motivo}; revisão humana.", "AI {motivo}；需人工审核。"),
    ("Requires interpreting the drawing (local AI not available): human review.",
     "Exige interpretar o desenho (IA local indisponível): revisão humana.", "需要解读图纸（本地 AI 不可用）：人工审核。"),
    ("[AI] No related page found in the diagram; human review.",
     "[IA] Nenhuma página relacionada encontrada no diagrama; revisão humana.", "[AI] 图纸中未找到相关页面；需人工审核。"),
    ("AI could not evaluate this item ({e}); human review.", "A IA não conseguiu avaliar este item ({e}); revisão humana.",
     "AI 无法评估此项（{e}）；需人工审核。"),
    ("AI returned an invalid answer; human review.", "A IA devolveu uma resposta inválida; revisão humana.",
     "AI 返回无效答案；需人工审核。"),
    ("Related content on page {p}. Check it to confirm the requirement.",
     "Conteúdo relacionado na página {p}. Verifique-a para confirmar a exigência.", "第 {p} 页有相关内容。请查看以确认是否满足要求。"),
    ("Nothing conclusive found on page {p}.", "Nada conclusivo na página {p}.", "第 {p} 页未发现明确结论。"),
    ("page analyzed by the AI", "página analisada pela IA", "AI 分析的页面"),
    ("Local AI: searching for the items not identified, part {k} of {n}",
     "IA local: procurando os itens não identificados, parte {k} de {n}", "本地 AI：正在查找未识别的项目，第 {k}/{n} 部分"),
    ("Local AI: checking finding {k} of {n}", "IA local: conferindo achado {k} de {n}", "本地 AI：正在核对第 {k}/{n} 个结果"),
    ("The local AI found a possible match. Check it:", "A IA local achou um possível indício. Conferir:", "本地 AI 发现可能的匹配，请核对："),
    ("In {n} of them the local AI found a possible match: it comes first, with the page to check.",
     "Em {n} delas a IA local achou um possível indício: vem primeiro, com a página a conferir.",
     "其中 {n} 项本地 AI 发现可能的匹配：排在最前，并注明需核对的页码。"),
    ("In {n} of them the local AI found a possible match: they come first, with the page to check.",
     "Em {n} delas a IA local achou um possível indício: vêm primeiro, com a página a conferir.",
     "其中 {n} 项本地 AI 发现可能的匹配：排在最前，并注明需核对的页码。"),
    ("Possible match (local AI, check)", "Possível indício (IA local, conferir)", "可能的匹配（本地 AI，需核对）"),
    ("[AI suggestion: {rot}] {nota}", "[Sugestão da IA: {rot}] {nota}", "[AI 建议：{rot}] {nota}"),

    # ---------------- extração / progresso / interface
    ("Pages without readable text ({motivo}): {pags}", "Páginas sem texto legível ({motivo}): {pags}", "无可读文字的页面（{motivo}）：{pags}"),
    ("OCR used: {nome}", "OCR usado: {nome}", "已使用 OCR：{nome}"),
    ("no OCR engine installed", "nenhum OCR instalado", "未安装 OCR 引擎"),
    ("Reading scanned page (OCR) {i} of {n}", "Lendo página escaneada (OCR) {i} de {n}", "正在读取扫描页（OCR）第 {i}/{n} 页"),
    ("Reading page {i} of {n}", "Lendo página {i} de {n}", "正在读取第 {i}/{n} 页"),
    ("Local AI: item {k} of {n}", "IA local: item {k} de {n}", "本地 AI：第 {k}/{n} 项"),
    ("Checking the requirements", "Verificando as exigências", "正在核对要求"),
    ("Writing the report", "Gerando o relatório", "正在生成报告"),
    ("Done", "Concluído", "完成"),
    ("{nome}: {pct} compliance ({n} items identified) · {nc} non-compliant ({crit} critical) · {ei} not identified (ART team)",
     "{nome}: {pct} de conformidade ({n} itens identificados) · não conformes: {nc} (críticas: {crit}) · não identificados: {ei} (time de ART)",
     "{nome}：符合率 {pct}（已识别 {n} 项）· {nc} 项不符合（{crit} 项严重）· {ei} 项未能识别（ART 团队）"),
    ("Analysis done without the local AI. {r}", "Análise feita sem a IA local. {r}", "本次分析未使用本地 AI。{r}"),
    ("report not found: {c}", "relatório não encontrado: {c}", "未找到报告：{c}"),
    ("{erro}. Details in {caminho}", "{erro}. Detalhes em {caminho}", "{erro}。详情见 {caminho}"),
    ("Could not start the analysis", "Não foi possível iniciar a análise", "无法开始分析"),
    ("PDF diagrams (*.pdf)", "Diagramas PDF (*.pdf)", "PDF 图纸 (*.pdf)"),
    ("Diagrams (*.pdf;*.dwg;*.dxf)", "Diagramas (*.pdf;*.dwg;*.dxf)", "图纸 (*.pdf;*.dwg;*.dxf)"),
    ("AutoCAD drawings (*.dwg;*.dxf)", "Desenhos AutoCAD (*.dwg;*.dxf)", "AutoCAD 图纸 (*.dwg;*.dxf)"),
    ("Converting the DWG", "Convertendo o DWG", "正在转换 DWG"),
    ("Reading the drawing", "Lendo o desenho", "正在读取图纸"),
    ("Safety circuit diagram not identified.", "Diagrama do circuito de segurança não identificado.", "未识别到安全回路图。"),
    ("Safety circuit diagram in Portuguese. Confirm the engineer's ART.",
     "Diagrama do circuito de segurança em português. Confirme a ART do engenheiro responsável.", "安全回路图为葡萄牙语。请确认工程师的 ART。"),
    ("Safety circuit diagram only partially in Portuguese.", "Diagrama do circuito de segurança só parcialmente em português.",
     "安全回路图仅部分为葡萄牙语。"),
    ("Safety circuit diagram is not in Portuguese (NR-12 12.5.17).", "Diagrama do circuito de segurança não está em português (NR-12 12.5.17).",
     "安全回路图不是葡萄牙语（NR-12 12.5.17）。"),
    ("Safety circuit diagram with {frac:.0%} of the language markers in Portuguese",
     "Diagrama do circuito de segurança com {frac:.0%} dos marcadores de idioma em português", "安全回路图中葡萄牙语标记占 {frac:.0%}"),
    ("Safety system diagram in Portuguese (NR-12 12.5.17)", "Diagrama do sistema de segurança em português (NR-12 12.5.17)",
     "安全系统图为葡萄牙语（NR-12 12.5.17）"),
    ("Reading sheet {i} of {n}", "Lendo a folha {i} de {n}", "正在读取第 {i} 张，共 {n} 张"),
    ("sheets", "folhas", "张图纸"),
    ("{f}: could not be converted; left out of the analysis.", "{f}: não foi possível converter; ficou fora da análise.",
     "{f}：无法转换，未纳入分析。"),
    ("DWG files need the ODA File Converter (free, works offline). Install it, or put it in the "
     "'oda' folder next to the analyzer, or save the drawing as DXF in AutoCAD.",
     "Arquivos DWG precisam do ODA File Converter (gratuito, funciona offline). Instale-o, coloque-o na "
     "pasta 'oda' ao lado do analisador, ou salve o desenho como DXF no AutoCAD.",
     "DWG 文件需要 ODA File Converter（免费，可离线使用）。请安装它，或将其放在分析器旁的 'oda' 文件夹中，或在 AutoCAD 中将图纸另存为 DXF。"),
    ("ODA File Converter could not convert the DWG{d}.", "O ODA File Converter não conseguiu converter o DWG{d}.",
     "ODA File Converter 无法转换该 DWG{d}。"),
    ("Invalid or damaged DXF file.", "Arquivo DXF inválido ou corrompido.", "DXF 文件无效或已损坏。"),
    ("The drawing had {n} structural error(s); it was read in recovery mode.",
     "O desenho tinha {n} erro(s) de estrutura; foi lido em modo de recuperação.", "图纸有 {n} 个结构错误，已以恢复模式读取。"),
    ("No text found in the drawing (it may contain only geometry or exploded text).",
     "Nenhum texto encontrado no desenho (pode conter só geometria ou texto explodido).",
     "图纸中未找到文字（可能只有几何图形或已分解的文字）。"),
    ("{n} from the {tipo} file: {folhas}", "{n} do arquivo {tipo}: {folhas}", "{n}（来自 {tipo} 文件：{folhas}）"),
    ("All files (*.*)", "Todos os arquivos (*.*)", "所有文件 (*.*)"),
    ("This computer does not have Microsoft Edge WebView2, which is required to open the interface.\n\n"
     "Offline fix: copy the 'webview2' folder from the distribution package next to "
     "ElectricalDiagramAnalyzer.exe, or ask IT to install the 'WebView2 Runtime' (offline installer).",
     "Este computador não tem o Microsoft Edge WebView2, necessário para abrir a interface.\n\n"
     "Solução offline: copie a pasta 'webview2' do pacote de distribuição para junto do "
     "ElectricalDiagramAnalyzer.exe, ou peça à TI para instalar o 'WebView2 Runtime' (instalador offline).",
     "此电脑没有打开界面所需的 Microsoft Edge WebView2。\n\n"
     "离线解决方法：将分发包中的“webview2”文件夹复制到 ElectricalDiagramAnalyzer.exe 旁边，"
     "或请 IT 安装“WebView2 Runtime”（离线安装包）。"),
    ("The analyzer could not be opened.\nDetails in: {caminho}", "Não foi possível abrir o analisador.\nDetalhes em: {caminho}",
     "无法打开分析工具。\n详情见：{caminho}"),
)

# ------------------------------------------------------------------ relatório (HTML + Excel)
CATALOGO.update(_c(
    (" ({n} critical)", (" ({n} crítica)", " ({n} críticas)"), "（{n} 项严重）"),
    ("{a}. {b}.", "{a}. {b}.", "{a}。{b}。"),
    ("{a} {b}", "{a} {b}", "{a}{b}"),
    ("= {n} verifiable requirements", "= {n} exigências verificáveis", "= {n} 项可核查要求"),
    ("A critical non-compliance prevents acceptance under NR-12, regardless of the percentage.",
     "Uma não conformidade crítica impede o aceite pela NR-12, independentemente do percentual.",
     "无论符合率多少，存在严重不符合项即不能按 NR-12 验收。"),
    ("AI review aid", "Apoio da IA à revisão", "AI 辅助审核"),
    ("ART team", "Equipe de ART", "ART 团队"),
    ("Action", "Ação", "措施"),
    ("Action: send to the ART team for verification", "Ação: enviar ao time de ART para verificação", "措施：提交 ART 团队核实"),
    ("Action: send to the ART team", "Ação: enviar para a equipe de ART", "措施：发送给 ART 团队"),
    ("Analysis details", "Detalhes da análise", "分析详情"),
    ("Analyzed on", "Analisado em", "分析时间"),
    ("Analyzer", "Analisador", "分析工具"),
    ("Categories with no item verifiable from a diagram (documents, on-site inspection or human review): {cats}.",
     "Categorias sem item verificável pelo diagrama (documentos, inspeção em campo ou revisão humana): {cats}.",
     "没有可通过图纸核查项目的类别（文件、现场检查或人工审核）：{cats}。"),
    ("Category", "Categoria", "类别"),
    ("Checked across the whole diagram", "Verificado no diagrama inteiro", "已在整套图纸中核查"),
    ("Checklist", "Checklist", "检查表"),
    ("Checklist: {c}", "Checklist: {c}", "检查表：{c}"),
    ("Compliance (verifiable items)", "Conformidade (itens verificáveis)", "符合率（可核查项目）"),
    ("Compliance – {nome}", "Conformidade – {nome}", "符合性 – {nome}"),
    ("Conceived by {a} · Developed by {b}", "Idealizado por {a} · Desenvolvido por {b}", "构想：{a} · 开发：{b}"),
    ("Confidence", "Confiança", "置信度"),
    ("Copied", "Copiado", "已复制"),
    ("Copy and paste into an email or message.", "Copie e cole em um e-mail ou mensagem.", "复制并粘贴到邮件或消息中。"),
    ("Copy text", "Copiar texto", "复制文本"),
    ("Credits", "Créditos", "致谢"),
    ("Critical", "Crítico", "严重"),
    ("Critical non-compliances", "Não conformidades críticas", "严重不符合项"),
    ("Date", "Data", "日期"),
    ("Design calculations, ART, manual, reports (SISTEMA, risk assessment), datasheets.",
     "Memoriais de cálculo, ART, manual, laudos (SISTEMA, apreciação de riscos), datasheets.",
     "设计计算书、ART、手册、报告（SISTEMA、风险评估）、数据表。"),
    ("Detected equipment features", "Características detectadas no equipamento", "检测到的设备特征"),
    ("Diagram", "Diagrama", "图纸"),
    ("Diagram excerpt, page {p}", "Trecho do diagrama, página {p}", "图纸片段，第 {p} 页"),
    ("Electrical diagram compliance report", "Relatório de conformidade do diagrama elétrico", "电气图纸符合性报告"),
    ("Electrical diagram: {nome}", "Diagrama elétrico: {nome}", "电气图纸：{nome}"),
    ("Evidence", "Evidência", "证据"),
    ("Excel row", "Linha no Excel", "Excel 行号"),
    ("Feature not detected in the diagram. If the equipment has it, the item applies again.",
     "Característica não detectada no diagrama. Se o equipamento a tiver, o item volta a valer.",
     "图纸中未检测到该特征。如设备具备该特征，则此项仍然适用。"),
    ("File", "Arquivo", "文件"),
    ("Finding", "Constatação", "发现"),
    ("Finding and evidence", "Constatação e evidência", "发现与证据"),
    ("For reference. These are not part of the percentage, except the compliant ones.",
     "Para referência. Não entram no percentual, exceto os conformes.", "供参考。除符合项外，均不计入符合率。"),
    ("For the ART team ({n})", "Para a equipe de ART ({n})", "发送给 ART 团队（{n}）"),
    ("For the items that need the drawing to be interpreted, the local AI points to where to look: {p} possible issue(s), "
     "{l} page(s) with related content, {i} with nothing conclusive. The AI does not decide compliance: these items still "
     "need human review and are not part of the percentage.",
     "Para os itens que exigem interpretar o desenho, a IA local indica onde olhar: {p} possível(is) problema(s), "
     "{l} página(s) com conteúdo relacionado, {i} sem nada conclusivo. A IA não decide a conformidade: esses itens continuam "
     "precisando de revisão humana e não entram no percentual.",
     "对于需要解读图纸的项目，本地 AI 会指出查看位置：{p} 项可能有问题，{l} 页有相关内容，{i} 项无明确结论。"
     "AI 不判定符合性：这些项目仍需人工审核，且不计入符合率。"),
    ("Found", "Encontrado", "实际"),
    ("Found: {v}", "Encontrado: {v}", "实际：{v}"),
    ("In the diagram, but requires interpreting the drawing (wiring, position, logic).",
     "Está no diagrama, mas exige interpretar o desenho (ligação, posição, lógica).", "在图纸中，但需要解读图纸（接线、位置、逻辑）。"),
    ("Item", "Item", "项目"),
    ("Items", "Itens", "项目"),
    ("Items verifiable from the diagram", "Itens verificáveis pelo diagrama", "可通过图纸核查的项目"),
    ("Language markers", "Marcadores de idioma", "语言标记"),
    ("Main issues", "Principais problemas", "主要问题"),
    ("Not identified in the diagram", "Não identificado no diagrama", "图纸中未识别"),
    ("Needs a document from the supplier", "Exige documento do fornecedor", "需要供应商提供文件"),
    ("Needs human review", "Exige revisão humana", "需要人工审核"),
    ("Needs on-site inspection / testing", "Exige inspeção / ensaio em campo", "需要现场检查/测试"),
    ("No issues found in the {n} items the diagram can verify.", "Nenhum problema nos {n} itens que o diagrama permite verificar.",
     "在图纸可核查的 {n} 个项目中未发现问题。"),
    ("No non-compliance detected by the rules.", "Nenhuma não conformidade detectada pelas regras.", "规则未检测到不符合项。"),
    ("No non-compliance found in the diagram.", "Nenhuma não conformidade encontrada no diagrama.", "图纸中未发现不符合项。"),
    ("No non-compliance found, but {n} item could not be identified.", "Nenhuma não conformidade, mas {n} item não identificado.",
     "未发现不符合项，但有 {n} 项未能识别。"),
    ("No non-compliance found, but {n} items could not be identified.", "Nenhuma não conformidade, mas {n} itens não identificados.",
     "未发现不符合项，但有 {n} 项未能识别。"),
    ("Non-compliances found by the automatic analysis ({data}):", "Não conformidades encontradas pela análise automática ({data}):",
     "自动分析发现的不符合项（{data}）："),
    ("Non-compliances found in the diagram, critical first. The highlighted area shows where each one was found.",
     "Não conformidades encontradas no diagrama, críticas primeiro. A área destacada mostra onde cada uma foi encontrada.",
     "图纸中发现的不符合项，严重项在前。高亮区域显示发现位置。"),
    ("Nothing left to identify.", "Nada a identificar.", "无未识别项。"),
    ("Nothing to request: every verifiable requirement was confirmed in the diagram.",
     "Nada a solicitar: todas as exigências verificáveis foram confirmadas no diagrama.", "无需索取：所有可核查要求均已在图纸中确认。"),
    ("Only categories with requirements that can be verified from the diagram. Categories with issues first.",
     "Só categorias com exigências verificáveis pelo diagrama. Categorias com problemas primeiro.",
     "仅列出有可通过图纸核查要求的类别。有问题的类别在前。"),
    ("Other items", "Demais itens", "其他项目"),
    ("Page {p}", "Página {p}", "第 {p} 页"),
    ("Pages", "Páginas", "页数"),
    ("Pages {p}", "Páginas {p}", "第 {p} 页"),
    ("Pages: {v}", "Páginas: {v}", "页码：{v}"),
    ("Parts list pages", "Páginas da lista de peças", "零件清单页"),
    ("Please provide the information below. It could not be confirmed from the diagram; indicate it in a revised diagram "
     "or send the supporting document.",
     "Favor enviar as informações abaixo. Não foi possível confirmá-las pelo diagrama; indique-as em uma revisão do "
     "diagrama ou envie o documento comprobatório.",
     "请提供以下信息。这些内容无法通过图纸确认；请在修订版图纸中标明，或发送相关证明文件。"),
    ("Portuguese {pt}, English {en}, Chinese {zh}", "português {pt}, inglês {en}, chinês {zh}", "葡萄牙语 {pt}，英语 {en}，中文 {zh}"),
    ("Print / Save as PDF", "Imprimir / Salvar como PDF", "打印 / 另存为 PDF"),
    ("Ready to send", "Pronto para enviar", "可直接发送"),
    ("Reference", "Referência", "依据"),
    ("Report generated automatically from the diagram. It does not replace the NR-12 compliance report with ART.",
     "Relatório gerado automaticamente a partir do diagrama. Não substitui o laudo de conformidade NR-12 com ART.",
     "本报告根据图纸自动生成，不能替代附 ART 的 NR-12 符合性报告。"),
    ("Request to the supplier ({n})", "Verificação pelo time de ART ({n})", "ART 团队核实（{n}）"),
    ("Send to the ART team for verification.", "Enviar ao time de ART para verificação.", "提交 ART 团队核实。"),
    ("Required", "Exigido", "应为"),
    ("Required: {v}", "Exigido: {v}", "应为：{v}"),
    ("Requirement", "Exigência", "要求"),
    ("Requirement text", "Texto da exigência", "要求原文"),
    ("Requirement text and evidence ({n})", "Texto da exigência e evidências ({n})", "要求原文与证据（{n}）"),
    ("Source", "Origem", "来源"),
    ("Specification", "Especificação", "规格"),
    ("Status", "Status", "状态"),
    ("Summary", "Resumo", "摘要"),
    ("Summary by category", "Resumo por categoria", "按类别汇总"),
    ("Supplier (from the title block)", "Fornecedor (do carimbo)", "供应商（取自标题栏）"),
    ("ART team verification", "Verificação pelo time de ART", "ART 团队核实"),
    ("It was not possible to identify these requirements in the diagram. Send them to the ART team for verification.",
     "Não foi possível identificar estas exigências no diagrama. Envie ao time de ART para verificação.",
     "无法在图纸中识别以下要求。请提交 ART 团队核实。"),
    ("The other {total} requirements of the checklist are not part of the percentage: {nao} cannot be verified from a diagram "
     "(documents, on-site inspection or human review) and {na} do not apply to this equipment. They are listed at the end of the report.",
     "As outras {total} exigências do checklist não entram no percentual: {nao} não podem ser verificadas por um diagrama "
     "(documentos, inspeção em campo ou revisão humana) e {na} não se aplicam a este equipamento. Elas estão no final do relatório.",
     "检查表中其余 {total} 项要求不计入符合率：{nao} 项无法通过图纸核查（文件、现场检查或人工审核），"
     "{na} 项不适用于本设备。详见报告末尾。"),
    ("Verification", "Verificação", "核查方式"),
    ("Warnings", "Avisos", "警告"),
    ("What could not be identified", "O que não foi identificado", "未能识别的内容"),
    ("Where to look", "Onde olhar", "查看位置"),
    ("[CRITICAL] ", "[CRÍTICO] ", "[严重] "),
    ("compliance: {ok} of the {n} requirements that can be verified from the diagram",
     "conformidade: {ok} das {n} exigências que o diagrama permite verificar", "符合率：图纸可核查的 {n} 项要求中 {ok} 项符合"),
    ("confidence: {c} · {o}", "confiança: {c} · {o}", "置信度：{c} · {o}"),
    ("not identified", "não identificado", "未识别"),
    ("item {id}", "item {id}", "项目 {id}"),
    ("non-compliant", "não conformes", "不符合"),
    ("none", "nenhum", "无"),
    ("not found", "não encontrada", "未找到"),
    ("not identified", "não identificado", "未识别"),
    ("p.{n}", "p.{n}", "第{n}页"),
    ("version {v}", "versão {v}", "版本 {v}"),
    ("{fonte} ({aba}), {n} items, {data}", "{fonte} ({aba}), {n} itens, {data}", "{fonte}（{aba}），{n} 项，{data}"),
    ("{n} ({v} vector, {o} OCR, {s} without readable text)", "{n} ({v} vetoriais, {o} OCR, {s} sem texto legível)",
     "{n}（矢量 {v}，OCR {o}，无可读文字 {s}）"),
    ("{n} items", "{n} itens", "{n} 项"),
    ("{n} more item could not be identified — send to the ART team for verification.",
     "Mais {n} item não identificado — envie ao time de ART para verificação.", "另有 {n} 项未能识别——请提交 ART 团队核实。"),
    ("{n} more items could not be identified — send to the ART team for verification.",
     "Mais {n} itens não identificados — envie ao time de ART para verificação.", "另有 {n} 项未能识别——请提交 ART 团队核实。"),
    ("{n} non-compliance found", "{n} não conformidade encontrada", "发现 {n} 项不符合"),
    ("{n} non-compliances found", "{n} não conformidades encontradas", "发现 {n} 项不符合"),
))

# ---------------- base normativa NR-10/NR-12 (v1.4)
CATALOGO.update(_c(
    ("High", "Alta", "高"), ("Medium", "Média", "中"), ("Low", "Baixa", "低"),
    ("Severity", "Severidade", "严重度"), ("Compliance report", "Laudo", "合规报告"),
    ("text search", "busca de termos", "文本检索"), ("voltage", "tensão", "电压"), ("frequency", "frequência", "频率"),
    ("welding", "solda", "焊接"), ("pneumatics", "pneumática", "气动"),
    ("circuits not switched off by the main disconnector", "circuitos não desligados pelo seccionador geral", "不受总隔离开关控制的回路"),
    ("movements with run-down (robot/turntable/positioner)", "movimentos com inércia (robô/mesa giratória/posicionador)", "有惯性运动（机器人/转台/变位机）"),
    ("cables in motion (robot/cable carrier)", "cabos em movimento (robô/esteira porta-cabos)", "运动电缆（机器人/拖链）"),
    ("Compliance (items identified in the diagram, weighted)", "Conformidade (itens identificados no diagrama, ponderada)",
     "符合率（图纸中已识别项，加权）"),
    ("Items identified in the diagram", "Itens identificados no diagrama", "图纸中已识别项"),
    ("Items not identified (ART team)", "Itens não identificados (time de ART)", "未识别项（ART 团队）"),
    ("Critical items not identified", "Itens críticos não identificados", "未识别的关键项"),
    ("Technical Agreement", "Technical Agreement", "技术协议"),
    ("Technical Agreement actions", "Ações para o Technical Agreement", "技术协议条款数"),
    ("Technical Agreement text", "Texto para o Technical Agreement", "技术协议文本"),
    ("Technical Agreement — electrical requirements (diagram: {nome})",
     "Technical Agreement — requisitos elétricos (diagrama: {nome})", "技术协议——电气要求（图纸：{nome}）"),
    ("General clauses", "Cláusulas gerais", "一般条款"),
    ("Specific clauses — items not demonstrated in the diagram ({n})",
     "Cláusulas específicas — itens não demonstrados no diagrama ({n})", "具体条款——图纸中未证明的项目（{n}）"),
    ("General clauses plus the technical text of every item not demonstrated in the diagram (non-compliant, not identified, document or inspection required). Insert it in the Technical Agreement with the supplier.",
     "Cláusulas gerais e o texto técnico de cada item não demonstrado no diagrama (não conforme, não identificado, requer documento ou inspeção). Insira no Technical Agreement com o fornecedor.",
     "一般条款及图纸中未证明的每个项目（不符合、未识别、需要文件或检查）的技术文本。请将其纳入与供应商的技术协议。"),
    ("weighted compliance (severity weights): {ok} of the {n} requirements identified in the diagram are compliant. "
     "The {ei} not identified are not counted: they go to the ART team.",
     "conformidade ponderada (peso por severidade): {ok} dos {n} requisitos identificados no diagrama estão conformes. "
     "Os {ei} não identificados não entram na conta: vão para o time de ART.",
     "加权符合率（按严重度加权）：图纸中已识别的 {n} 项中有 {ok} 项符合。未识别的 {ei} 项不计入，交由 ART 团队核实。"),
    ("{n} critical item(s) without evidence in the diagram: the NR-10/NR-12 compliance report cannot be issued until they are demonstrated.",
     "{n} item(ns) crítico(s) não identificado(s) no diagrama: o laudo NR-10/NR-12 não pode ser emitido até que sejam demonstrados.",
     "图纸中有 {n} 个关键项缺少证据：在证明之前无法出具 NR-10/NR-12 合规报告。"),
    ("IP rating below {ip} stated.", "Grau de proteção abaixo de {ip} indicado.", "标注的防护等级低于 {ip}。"),
    ("IP rating ≥ {ip} stated.", "Grau de proteção ≥ {ip} indicado.", "标注的防护等级 ≥ {ip}。"),
    ("{ip} or higher (customer criterion)", "{ip} ou superior (critério do cliente)", "{ip} 或更高（客户标准）"),
    ("The diagram states a 50 Hz supply; the Brazilian network is 60 Hz.",
     "O diagrama indica alimentação em 50 Hz; a rede brasileira é 60 Hz.", "图纸标注 50 Hz 电源；巴西电网为 60 Hz。"),
    ("{f} supply (IEC 60204-1 4.3.2)", "Alimentação em {f} (IEC 60204-1 4.3.2)", "{f} 电源（IEC 60204-1 4.3.2）"),
    ("Supply voltage and 60 Hz frequency stated. Confirm they match the plant network.",
     "Tensão de alimentação e frequência de 60 Hz indicadas. Confirme que correspondem à rede da planta.",
     "已标注电源电压和 60 Hz 频率。请确认与工厂电网一致。"),
    ("Supply data not stated in the diagram: {f}.", "Dados de alimentação não indicados no diagrama: {f}.", "图纸未标注电源数据：{f}。"),
    ("Short-circuit current rating (SCCR, kA) of the equipment not stated.",
     "Corrente suportável de curto-circuito (SCCR, kA) do equipamento não indicada.", "未标注设备的短路电流额定值（SCCR，kA）。"),
    ("Equipment SCCR below the prospective short-circuit current at the connection point.",
     "SCCR do equipamento abaixo da corrente de curto-circuito presumida no ponto de conexão.", "设备 SCCR 低于连接点的预期短路电流。"),
    ("SCCR {v:g} kA", "SCCR {v:g} kA", "SCCR {v:g} kA"),
    ("SCCR ≥ {i:g} kA (IEC 60204-1 7.10)", "SCCR ≥ {i:g} kA (IEC 60204-1 7.10)", "SCCR ≥ {i:g} kA（IEC 60204-1 7.10）"),
    ("SCCR stated in the diagram.", "SCCR indicado no diagrama.", "图纸已标注 SCCR。"),
    (" Prospective short-circuit current not defined in the parameters: compare manually.",
     " Corrente de curto presumida não definida nos parâmetros: compare manualmente.", " 参数中未定义预期短路电流：请人工比较。"),
    ("Prospective short-circuit current not defined in the parameters: compare manually.",
     "Corrente de curto presumida não definida nos parâmetros: compare manualmente.", "参数中未定义预期短路电流：请人工比较。"),
    ("Breaking capacity (kA) of the protective devices not stated.",
     "Capacidade de interrupção (kA) dos dispositivos de proteção não indicada.", "未标注保护器件的分断能力（kA）。"),
    ("No protective device with breaking capacity equal to or above the prospective short-circuit current.",
     "Nenhum dispositivo de proteção com capacidade de interrupção igual ou superior à corrente de curto presumida.",
     "没有分断能力大于或等于预期短路电流的保护器件。"),
    ("Highest breaking capacity stated: {v:g} kA", "Maior capacidade de interrupção indicada: {v:g} kA", "标注的最大分断能力：{v:g} kA"),
    ("Main protective device with Icu ≥ {i:g} kA (IEC 60204-1 7.2)",
     "Proteção geral com Icu ≥ {i:g} kA (IEC 60204-1 7.2)", "总保护器件 Icu ≥ {i:g} kA（IEC 60204-1 7.2）"),
    ("Confirm the main breaker and the back-up coordination of the branches.",
     "Confirme o disjuntor geral e a coordenação back-up dos ramais.", "请确认总断路器及支路的后备保护配合。"),
    ("Breaking capacities stated (max. {v:g} kA). {n}", "Capacidades de interrupção indicadas (máx. {v:g} kA). {n}", "已标注分断能力（最大 {v:g} kA）。{n}"),
    ("Operator interface component supplied above extra-low voltage.",
     "Componente da interface de operação alimentado acima da extrabaixa tensão.", "操作界面元件的供电电压高于特低电压。"),
    ("AC voltage above 25 V on buttons/operator devices", "Tensão CA acima de 25 V em botões/dispositivos de operação", "按钮/操作装置上的交流电压高于 25 V"),
    ("Operator interface ≤ 25 VAC or ≤ 60 VDC (NR-12 12.4.13 b))",
     "Interface de operação ≤ 25 VCA ou ≤ 60 VCC (NR-12 12.4.13 b))", "操作界面 ≤ 25 VAC 或 ≤ 60 VDC（NR-12 12.4.13 b)）"),
    ("Control/operator interface supplied at 24 Vdc; no higher voltage found on operator devices.",
     "Comando/interface de operação em 24 Vcc; nenhuma tensão maior encontrada nos dispositivos de operação.",
     "控制/操作界面为 24 Vdc；操作装置上未发现更高电压。"),
    ("Operator interface voltage not identified.", "Tensão da interface de operação não identificada.", "未识别操作界面电压。"),
    ("Button colors consistent with IEC 60204-1 (emergency stop, start, reset, stop).",
     "Cores dos botões de acordo com a IEC 60204-1 (emergência, partida, rearme, parada).", "按钮颜色符合 IEC 60204-1（急停、启动、复位、停止）。"),
    ("Only some button colors could be confirmed.", "Apenas parte das cores dos botões pôde ser confirmada.", "仅能确认部分按钮颜色。"),
    ("Button colors not identified in the diagram.", "Cores dos botões não identificadas no diagrama.", "图纸中未识别按钮颜色。"),
    ("Light tower with red, yellow and green signals.", "Torre luminosa com sinais vermelho, amarelo e verde.", "灯塔具有红、黄、绿信号。"),
    ("Light tower found, but not every color is indicated.", "Torre luminosa encontrada, mas nem todas as cores estão indicadas.", "找到灯塔，但未标注全部颜色。"),
    ("No search terms defined for this item.", "Nenhum termo de busca definido para este item.", "此项未定义检索词。"),
    ("Prohibited item found in the diagram.", "Item proibido encontrado no diagrama.", "图纸中发现禁止项。"),
    ("Must not be present", "Não pode estar presente", "不得存在"),
    ("Prohibited item not found in the diagram.", "Item proibido não encontrado no diagrama.", "图纸中未发现禁止项。"),
    ("Indication found in the diagram text. Confirm it meets the requirement.",
     "Indicação encontrada no texto do diagrama. Confirme que atende ao requisito.", "在图纸文字中找到相关标注。请确认其满足要求。"),
    ("Only part of the required information was found in the diagram ({k} of {n}).",
     "Apenas parte da informação exigida foi encontrada no diagrama ({k} de {n}).", "图纸中仅找到部分所需信息（{n} 项中的 {k} 项）。"),
    ("Not found in the diagram text.", "Não encontrado no texto do diagrama.", "图纸文字中未找到。"),
))

CATALOGO.update(_c(
    ("Customer parameters used", "Parâmetros do cliente usados", "所用客户参数"),
    ("Customer parameters not defined: {lista}. The Technical Agreement text shows ____ in their place; define them in Options › Customer parameters.",
     "Parâmetros do cliente não definidos: {lista}. O texto do Technical Agreement mostra ____ no lugar deles; defina-os em Opções › Parâmetros do cliente.",
     "未定义的客户参数：{lista}。技术协议文本中以 ____ 代替；请在 选项 › 客户参数 中设置。"),
))
CATALOGO.update(_c(
    ("Only part of the required information was found in the diagram ({k} of {n}): {req}.",
     "Apenas parte da informação exigida foi encontrada no diagrama ({k} de {n}): {req}.", "图纸中仅找到部分所需信息（{n} 项中的 {k} 项）：{req}。"),
    ("Not found in the diagram text: {req}.", "Não encontrado no texto do diagrama: {req}.", "图纸文字中未找到：{req}。"),
))
