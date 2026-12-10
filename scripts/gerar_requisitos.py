"""Converte 'Relação de exigências normativas.xlsx' em dados/requisitos.json.

A planilha continua sendo a fonte da verdade do texto normativo. Este script
acrescenta, por linha, COMO cada exigência pode ser verificada:

  regra      -> verificável no diagrama por regra determinística (id em `regra`)
  ia         -> está no diagrama, mas exige interpretação (VLM local / revisão humana)
  documento  -> exige outro documento (memorial, ART, manual, relatório, datasheet)
  campo      -> exige inspeção física / ensaio (FAT/SAT)

`aplicavel_se` = característica que precisa ser detectada no diagrama para o item
valer (ex.: 'tomada'); se não for detectada o item sai como NÃO APLICÁVEL.
`alvo` = chave do léxico usada para escolher as páginas enviadas à IA.

Uso: python scripts/gerar_requisitos.py "docs/Relação de exigências normativas.xlsx"
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import openpyxl

ABA = "EN - Key Requirements"

# linha_excel: (verificacao, regra, aplicavel_se, alvo)
R, I, D, C = "regra", "ia", "documento", "campo"
CLASSIFICACAO = {
    3: (D, None, None, None),
    4: (R, "entrada_alimentacao", None, None),
    5: (R, "pe_na_entrada", None, None),
    6: (R, "seccionador_geral", None, None),
    7: (I, None, None, "seccionador"),
    8: (I, None, None, "seccionador"),
    9: (R, "chave_faca", None, None),
    10: (I, None, None, "seccionador"),
    11: (C, None, None, None),
    12: (I, None, None, "unifilar"),
    13: (R, "protecao_motor", "motor", None),
    14: (I, None, None, "rearme"),
    15: (R, "sequencia_fase", None, None),
    16: (D, None, None, None),
    17: (D, None, None, None),
    18: (R, "dps", None, None),
    19: (R, "dr_tomadas", "tomada", None),
    20: (D, None, None, None),
    21: (R, "fonte_comando", None, None),
    22: (C, None, None, None),
    23: (R, "tensao_residual", "servo_ou_inversor", None),
    24: (D, None, None, None),
    25: (I, None, None, "fonte_24"),
    26: (I, None, None, "botoeira"),
    27: (R, "equipotencializacao", None, None),
    28: (C, None, None, None),
    29: (D, None, None, None),
    30: (R, "equipotencializacao", None, None),
    31: (R, "secao_pe", None, None),
    32: (D, None, None, None),
    33: (I, None, None, "terra_funcional"),
    34: (I, None, "solda_arco", "solda_arco"),
    35: (R, "processo_solda", None, None),
    36: (D, None, None, None),
    37: (R, "cor_pe", None, None),
    38: (R, "cor_neutro", "neutro", None),
    39: (R, "cor_preto", None, None),
    40: (I, None, None, "cores"),
    41: (R, "cor_azul", None, None),
    42: (I, None, None, "cores"),
    43: (D, None, None, None),
    44: (D, None, None, None),
    45: (R, "secao_minima", None, None),
    46: (D, None, None, None),
    47: (D, None, None, None),
    48: (D, None, None, None),
    49: (D, None, None, None),
    50: (C, None, None, None),
    51: (D, None, "solda_arco", None),
    52: (C, None, None, None),
    53: (R, "identificacao_condutores", None, None),
    54: (C, None, None, None),
    55: (R, "blindagem", "servo_ou_inversor", None),
    56: (C, None, None, None),
    57: (C, None, None, None),
    58: (R, "tags_componentes", None, None),
    59: (I, None, None, "layout"),
    60: (R, "grau_ip", None, None),
    61: (C, None, None, None),
    62: (D, None, None, None),
    63: (C, None, None, None),
    64: (C, None, None, None),
    65: (D, None, None, None),
    66: (R, "cor_botao_emergencia", None, None),
    67: (I, None, None, "botoeira"),
    68: (R, "cor_botao_partida", None, None),
    69: (R, "cor_botao_rearme", None, None),
    70: (I, None, None, "botoeira"),
    71: (I, None, None, "botoeira"),
    72: (R, "cor_botao_parada", None, None),
    73: (R, "torre_vermelho", None, None),
    74: (R, "torre_amarelo", None, None),
    75: (I, None, None, "torre"),
    76: (R, "torre_verde", None, None),
    77: (I, None, None, "torre"),
    78: (R, "emergencia", None, None),
    79: (I, None, None, "layout"),
    80: (R, "circuito_seguranca", None, None),
    81: (I, None, None, "emergencia"),
    82: (I, None, None, "emergencia"),
    83: (R, "rearme", None, None),
    84: (I, None, None, "emergencia"),
    85: (I, None, None, "emergencia"),
    86: (I, None, None, "rearme"),
    87: (R, "sto", "servo_ou_inversor", None),
    88: (D, None, None, None),
    89: (D, None, None, None),
    90: (C, None, None, None),
    91: (I, None, None, "rearme"),
    92: (R, "bimanual", "bimanual", None),
    93: (R, "seletor_modos", None, None),
    94: (I, None, None, "seletor_modo"),
    95: (D, None, None, None),
    96: (R, "habilitacao", "robo", None),
    97: (I, None, "rf", "rf"),
    98: (C, None, None, None),
    99: (C, None, None, None),
    100: (R, "trava_porta", None, None),
    101: (I, None, None, "trava_porta"),
    102: (I, None, None, "trava_porta"),
    103: (C, None, None, None),
    104: (I, None, None, "trava_porta"),
    105: (D, None, None, None),
    106: (D, None, "cortina", None),
    107: (C, None, "cortina", None),
    108: (I, None, "cortina", "cortina"),
    109: (I, None, None, "cortina"),
    110: (C, None, None, None),
    111: (R, "rearme_espe", "cortina", None),
    112: (I, None, "mesa_giratoria", "mesa_giratoria"),
    113: (D, None, None, None),
    114: (C, None, None, None),
    115: (R, "idioma_portugues", None, None),
    116: (D, None, None, None),
    117: (D, None, "robo", None),
    118: (D, None, "robo", None),
    119: (D, None, "robo", None),
    120: (D, None, None, None),
    121: (I, None, None, "emergencia"),
    122: (I, None, None, "emergencia"),
    123: (D, None, "robo", None),
    124: (D, None, "solda_arco", None),
    125: (C, None, "solda_arco", None),
    126: (D, None, None, None),
    127: (D, None, "solda_resistencia", None),
    128: (C, None, None, None),
    129: (D, None, None, None),
    130: (C, None, None, None),
    131: (C, None, None, None),
    132: (C, None, None, None),
    133: (C, None, None, None),
    134: (C, None, None, None),
    135: (R, "pressostato", None, None),
    136: (C, None, None, None),
    137: (C, None, None, None),
    138: (D, None, None, None),
    139: (D, None, None, None),
    140: (C, None, None, None),
    141: (C, None, None, None),
    142: (C, None, None, None),
    143: (C, None, None, None),
    144: (D, None, None, None),
    145: (C, None, None, None),
    146: (C, None, None, None),
    147: (C, None, None, None),
    148: (C, None, None, None),
    149: (D, None, None, None),
    150: (D, None, None, None),
    151: (C, None, None, None),
    152: (C, None, None, None),
    153: (C, None, None, None),
    154: (C, None, None, None),
    155: (D, None, None, None),
    156: (D, None, None, None),
    157: (D, None, None, None),
    158: (C, None, None, None),
    159: (D, None, None, None),
    160: (C, None, None, None),
    161: (D, None, None, None),
    162: (I, None, None, "seccionador"),
    163: (D, None, None, None),
    164: (D, None, None, None),
    165: (D, None, None, None),
    166: (D, None, None, None),
    167: (I, None, "rf", "rf"),
    168: (I, None, None, "blindagem"),
    169: (D, None, None, None),
    170: (D, None, None, None),
    171: (D, None, None, None),
    172: (R, "documentacao_bom", None, None),
    173: (R, "unifilar", None, None),
    174: (D, None, None, None),
    175: (D, None, None, None),
    176: (D, None, None, None),
    177: (C, None, None, None),
    178: (C, None, None, None),
    179: (C, None, None, None),
    180: (C, None, None, None),
    181: (C, None, None, None),
    182: (C, None, None, None),
    183: (D, None, None, None),
    184: (D, None, None, None),
}

# Significado das linhas de cor (a planilha só traz a cor na coluna C)
COMPLEMENTO = {
    37: "Protective earth conductor (PE)",
    38: "Neutral conductor (N)",
    39: "AC/DC power circuits",
    40: "AC control circuits",
    41: "DC control circuits",
    42: "Interlock circuits supplied from an external source",
    43: "Customer convention",
    66: "Emergency stop button color",
    67: "Button color for intervention in an abnormal condition",
    68: "Start / ON button color",
    69: "Reset button color",
    70: "Start / ON button color (alternative)",
    71: "Start / stop button color (alternative)",
    72: "Stop / OFF button color",
    73: "Light tower color for emergency",
    74: "Light tower color for abnormal condition",
    75: "Indicator color for required operator action",
    76: "Light tower color for normal operation",
    77: "Indicator color for other conditions",
}

# Células da aba EN que ficaram sem tradução ou desalinhadas: (exigência, especificação)
CORRECOES_EN = {
    5: ("Terminal for the external protective conductor next to the phase terminals, identified as PE.",
        "PE busbar with a cross-section compatible with Table 1 of the standard."),
    43: ("Blue with a white stripe / white (suggestion)", None),
    70: (None, "ON (preferred); hold"),  # a aba EN trazia "BUY" (tradução errada de "LIGA")
    86: (None, "Sequence: release emergency stop → reset → start."),
    87: ("Stop by immediate removal of power to the actuators (uncontrolled stop).", None),
    92: ("Two-hand control: synchronous operation (≤ 0.5 s), monitored, signal stops when either button is released, "
         "safe distance (ISO 13851 / NBR 14152).",
         "Only if applicable (e.g. closing clamps with the operator at the station); type IIIC according to ISO 13851."),
    118: ("Robot requirements: reduced speed in manual mode (≤ 250 mm/s at the TCP), 3-position enabling device on the "
          "pendant, emergency and protective stop, space limiting.",
          "Robot with certified safety functions (e.g. safe zones, axis limiting by safety software)."),
    125: ("Installation and use: return circuit, workpiece grounding, cables, shock and stray current hazards.",
          "Installation and periodic inspection according to the standard, with records."),
    164: ("The equipment must not generate disturbances above the environment level and must have adequate immunity.",
          "Compliance with IEC 61000-6-2 (immunity) and IEC 61000-6-4 (emission) in an industrial environment."),
}

# Referências que ficaram em português na aba EN
REFERENCIAS_EN = {
    "Seletividade (boa prática)": "Selectivity (good practice)",
    "Circuitos de comando (IEC 60204-1 cl. 9.1)": "Control circuits (IEC 60204-1 cl. 9.1)",
    "IEC 60974-9 (solda a arco)": "IEC 60974-9 (arc welding)",
    "IEC 62135-1 (solda por resistência)": "IEC 62135-1 (resistance welding)",
    "Cabos de solda": "Welding cables",
    "Térmica (boa prática)": "Thermal (good practice)",
    "Categoria 0": "Category 0", "Categoria 1": "Category 1", "Categoria 2": "Category 2",
    "ISO 10218-2 (mesa giratória)": "ISO 10218-2 (turntable)",
    "Pictogramas ISO 7010 (exemplos)": "ISO 7010 pictograms (examples)",
    "Boas práticas de instalação": "Installation good practice",
    "Critério de aceitação": "Acceptance criterion",
    "Customer convention (document in the diagram caption )": "Customer convention (document in the diagram legend)",
}


def _ref_en(ref: str) -> str:
    ref = REFERENCIAS_EN.get(ref, ref)
    for pt, en in ((" e ", " and "), ("Tabela", "Table"), ("Anexo", "Annex")):
        ref = ref.replace(pt, en)
    return re.sub(r"([\d)]) a ([\w-])", r"\1 to \2", ref)


CATEGORIAS_CRITICAS = {
    "Power Supply and Main Disconnector",
    "Protection Against Electric Shock",
    "Grounding, equipotential bonding, and welding current",
    "Emergency stop",
    "Physical guards and interlocks",
    "Light curtains, scanner, and reset",
    "Safety Control Systems - PL and Category",
}
CATEGORIAS_EN = {"Button Panels: Colors and Functionsfunções": "Button Panels: Colors and Functions",
                 "Traffic signal, HMI, and light tower": "Signal lamps, HMI, and light tower",
                 "Pneumatics, Hydraulics, and Waste Energy": "Pneumatics, Hydraulics, and Residual Energy"}


def _txt(v):
    return " ".join(str(v).split()) if v is not None else ""


def main(xlsx: str, saida: str):
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    ws = wb[ABA]
    itens, categoria, ref_anterior = [], "", ""
    for linha in range(3, ws.max_row + 1):
        a, b, c, d, e = (ws.cell(linha, col).value for col in range(1, 6))
        if not any([a, b, c, d, e]):
            continue
        if a:
            categoria = CATEGORIAS_EN.get(_txt(a).strip(), _txt(a).strip())
        ref = _ref_en(_txt(b)) or ref_anterior  # células mescladas na coluna B
        ref_anterior = ref
        verif, regra, aplic, alvo = CLASSIFICACAO.get(linha, (D, None, None, None))
        cor_c, cor_d = CORRECOES_EN.get(linha, (None, None))
        exig = cor_c or _txt(c)
        d = cor_d or d
        if linha in COMPLEMENTO:
            exig = f"{COMPLEMENTO[linha]}: {exig}"
        itens.append({
            "id": f"L{linha:03d}",
            "linha_excel": linha,
            "categoria": categoria,
            "referencia": ref,
            "exigencia": exig,
            "especificacao": _txt(d),
            "observacoes": _txt(e),
            "verificacao": verif,
            "regra": regra,
            "aplicavel_se": aplic,
            "alvo": alvo,
            "critico": categoria in CATEGORIAS_CRITICAS,
        })
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    Path(saida).write_text(json.dumps({"fonte": Path(xlsx).name, "aba": ABA,
                                       "gerado_em": dt.date.today().isoformat(), "itens": itens},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print(len(itens), "itens ->", saida, dict(Counter(i["verificacao"] for i in itens)))


if __name__ == "__main__":
    raiz = Path(__file__).resolve().parent.parent
    xlsx = sys.argv[1] if len(sys.argv) > 1 else str(raiz / "docs" / "Relação de exigências normativas.xlsx")
    main(xlsx, str(raiz / "dados" / "requisitos.json"))
