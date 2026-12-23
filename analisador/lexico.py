"""Léxico multilíngue (PT/EN/ZH) usado pelas regras.

Todos os padrões são aplicados sobre texto NORMALIZADO: minúsculo, sem acentos,
'×'/'*' -> 'x'. Escreva os padrões assim (ex.: 'emergencia', não 'emergência').
Ajuste aqui quando um fornecedor usar outra nomenclatura.
"""
import re

_P = {
    # --- alimentação / seccionamento
    "entrada_alimentacao": r"alimentacao (de entrada|principal)|user power supply|用户电源|电源进线|进线|incoming|main supply|station power supply|power supply input|alimentacao da fabrica",
    "seccionador": r"main switch|main disconnect|main breaker|disjuntor principal|chave geral|seccionador(a)?( geral)?|chave seccionadora|interruptor principal|总开关|主开关|总断路器|主断路器|隔离开关|hauptschalter",
    "chave_faca": r"chave (tipo )?faca|knife switch|刀开关|闸刀",
    "unifilar": r"diagrama unifilar|esquema unifilar|single[- ]line|one[- ]line|单线图|user power supply|用户电源|电源进线|distribuicao de energia|power distribution|station power supply|cabinet power|配电|主回路|主电路",
    # --- proteção
    "protecao_motor": r"disjuntor[- ]motor|motor protect|motor circuit breaker|rele termico|thermal (overload )?relay|热继电器|电动机保护|马达保护|gv2|gv3|3rv\d|pkzm|ms1(16|32)",
    "sequencia_fase": r"sequencia de fase|falta de fase|phase (sequence|failure|loss|monitor)|相序|断相|缺相|3ug\d|cm-pfs|cm-mps|rm17t|rm22t|rm35t|xj3",
    "dps": r"\bdps\b|\bspd\b|surge protect|protetor de surto|(protet\w*|protecao) contra (surto|transiente)|\btvss\b|dehn(guard|ventil|bloc|shield)|浪涌|电涌|过电压保护器|防雷|避雷|iprd|ovr ?t\d|val-ms|flashtrab|valvetrab",
    "tomada": r"tomada|socket|outlet|插座",
    "dr": r"\bidr\b|\bdr\b|\brcd\b|rcbo|rccb|\belcb\b|\bgfci\b|(interruptor|disjuntor) diferencial|漏电(?!流)|漏电流(动作)?(保护|断路)|漏保|剩余电流|30 ?ma\b|residual current|diferencial residual|vigi|nxble|dz47le|dpnn? ?vigi|iδ|i∆|(?<![a-z])\d{0,3}fi\d",
    "fonte_24": r"24 ?v ?dc|24 ?vdc|24 ?vcc|dc ?24 ?v|\+24 ?v|sitop|ndr-\d|edr-\d|sdr-\d|quint|fonte (de alimentacao|chaveada)|开关电源|直流电源",
    "protecao_ramal": r"fusivel|\bfuse|保险|熔断|(?<![a-z0-9])-?\d{0,3}(fu|qf|fa|f)\d{1,2}(?![a-z0-9])|disjuntor|circuit breaker|断路器|\bmcb\b|cbm|esx10|selectivity|modulo de protecao",
    "tensao_residual": r"tensao residual|residual voltage|tempo de descarga|discharge time|放电|残余电压|残压|stored energy",
    # --- aterramento / cabos
    "aterramento": r"aterramento|grounding|earthing|接地|equipotencial|bonding",
    "terra_funcional": r"\bfe\b|functional earth|terra funcional|屏蔽|shield|blindag",
    "blindagem": r"blindad|blindagem|shield|屏蔽|\bscreen|\bemc\b",
    "identificacao_condutores": r"tabela de cabos|cable (list|table|overview|plan)|visao geral de cabos|diagrama de terminais|tabela de terminais|terminal (diagram|strip|plan)|端子|电缆表|电缆清单|线号|wire number|plano de bornes",
    # --- cores (IEC 60757 + PT/EN/ZH)
    "cor_pe": r"gnye|gn/ye|gn-ye|gryl|grye|yegn|ye/gn|ylgn|green ?/ ?yellow|yellow ?/ ?green|verde ?[-/]? ?amarel|黄绿|绿黄",
    "cor_vermelho": r"vermelh|\bred\b|红|\brd\b",
    "cor_amarelo": r"amarel|yellow|黄|\bye\b",
    "cor_verde": r"verde|green|绿|\bgn\b",
    "cor_azul": r"azul|blue|蓝|\bbu\b|\blbu\b|\bdbu\b",
    "cor_branco": r"branc|white|白|\bwh\b",
    "cor_preto": r"pret|black|黑|\bbk\b",
    "cor_cinza": r"cinza|grey|gray|灰|\bgy\b",
    "cores": r"gnye|\bbk\b|\bbu\b|\brd\b|\bog\b|preto|vermelh|azul|laranja|black|red\b|blue|orange|颜色|黑|红|蓝|橙",
    # --- comando / segurança
    "emergencia": r"e-?stop|\be stop\b|emergenc|急停|紧急停|emergency|not-?halt",
    "rele_seguranca": r"rele de seguranca|safety relay|安全继电器|安全模块|pnoz|psr-|\bxps|g9s|3sk\d|msr\d|safety plc|clp de seguranca|安全plc|f-cpu|f-di|f-dq|151[1-8]f|failsafe|fail-safe|safety controller|samos|flexi ?soft|pss ?4000",
    "rearme": r"reset|rearme|复位|故障清除|安全确认|acknowledg|quittier",
    "sto": r"\bsto\b|safe torque off|安全(转矩|扭矩)关断|torque seguro",
    "bimanual": r"bimanual|two[- ]hand|双手|duas maos",
    "seletor_modo": r"seletor de modo|mode selector|selector switch|chave seletora|modo (auto|manual)|auto ?/ ?manual|manual ?/ ?auto|手动|手自动|自动/手动|手动/自动|自动模式|手动模式|模式选择|operation mode|modo de operacao",
    "habilitacao": r"habilitac|enabling|enable switch|使能|三位置|3[- ]position|deadman|teach pendant|示教器",
    "rf": r"wireless|sem fio(?! terra)|无线|radio ?frequenc|bluetooth|wi-?fi",
    "trava_porta": r"guard lock|door lock|trava|fechadura|门锁|安全门|solenoid lock|\bazm\d|\bmgb\b|psensgate|porta de manutencao|maintenance door|interlock|intertravamento|door switch|chave de seguranca|safety switch",
    "cortina": r"cortina de luz|light curtain|light barrier|光栅|光幕|grade fotossensivel|safety light|scanner de area|laser scanner|安全扫描|\bespe\b|area scanner",
    "mesa_giratoria": r"mesa giratoria|turntable|rotary table|转台|变位机|positioner|posicionador",
    "pressostato": r"pressostato|pressure switch|压力开关|压力检测|air detection|deteccao de ar\b|气压|pressure sensor|sensor de pressao|vacuostato",
    "torre": r"torre (luminosa|de luz)|sinaleiro|tower light|stack light|signal tower|三色灯|四色灯|塔灯|indicator tower|luz de alerta",
    "botoeira": r"botao|botoes|botoeira|button|按钮|push ?button|painel de operacao|operation panel|caixa de botoes|操作盒|操作面板",
    "layout": r"layout|arranjo|布局|mounting plate|cabinet size|placa de montagem|vista frontal|front view",
    # --- características do equipamento (aplicabilidade)
    "motor": r"(?<![a-z])motor(?!ista)|电机|电动机|motorredutor|gear ?motor",
    "servo_ou_inversor": r"servo|伺服|inversor|inverter|变频|\bvfd\b|frequency converter|conversor de frequencia|sinamics|altivar|\batv\d",
    "solda_arco": r"arc weld|弧焊|\bmig\b|\bmag\b|\btig\b|tocha|\btorch|焊枪|wire feeder|alimentador de arame|送丝|焊丝|\barames?\b|solda a arco",
    "solda_resistencia": r"solda a ponto|spot weld|点焊|resistance weld|solda por resistencia|焊钳|weld(ing)? gun|pinca de solda|servo gun|medium frequency|media frequencia|中频",
    "robo": r"robot|robo|机器人|kuka|fanuc|yaskawa|motoman|panasonic",
    "solda": r"arc weld|弧焊|\bmig\b|\bmag\b|\btig\b|tocha|\btorch|焊枪|wire feeder|送丝|solda|weld|焊接|点焊|焊钳",
    "pneumatica": r"pneumat|气动|电磁阀|气缸|solenoid valve|valvula solenoide|cilindro pneumatico|pneumatic cylinder|ar comprimido|compressed air|grampo|\bclamp",
    "circuito_excecao": r"antes d[oa] (seccionador|chave geral|disjuntor geral)|upstream of (the )?main|before (the )?main switch|excepted circuit|circuito de excecao|nao desligad[oa] pel[oa]|remains? energi[sz]ed|总开关前|不受总开关控制",
    "inercia": r"robot|robo|机器人|mesa giratoria|turntable|rotary table|转台|变位机|positioner|posicionador|inercia|inertia",
    "movimento_cabos": r"esteira porta|drag ?chain|cable carrier|拖链|robot|robo|机器人",
    # --- documentação
    "sumario": r"table of contents|sumario|目录|inhaltsverzeichnis",
    "bom_titulo": r"lista de materia|bill of material|\bbom\b|parts list|lista de pecas|元件清单|材料清单|物料清单|明细表|device list|lista de componentes",
}

LEX = {k: re.compile(v, re.I) for k, v in _P.items()}

CORES = ["vermelho", "amarelo", "verde", "azul", "branco", "preto", "cinza"]
LEX_COR = {c: LEX[f"cor_{c}"] for c in CORES}

# Funções de botão (para regra de cores de botoeiras)
FUNCAO_BOTAO = {
    "emergencia": re.compile(r"emerg|急停|紧急停|e-?stop|\be stop\b", re.I),
    "rearme": re.compile(r"reset|rearme|复位|故障清除|安全确认", re.I),
    "partida": re.compile(r"\bstart|partida|iniciar|启动|\bligar\b|inicio de ciclo", re.I),
    "parada": re.compile(r"\bstop\b|\bparada\b|\bparar\b|停止|desligar", re.I),
}

# Palavras-marcadoras para medir o idioma do texto descritivo
PT_MARCADORES = set("""de da do das dos para com nao em ao na no por entrada saida alimentacao ligado desligado
porta disjuntor armario botao emergencia rele seguranca tensao cabo cabos diagrama conexao fonte controle parada
caixa estacao painel sinal valvula sensor protecao aterramento distribuicao energia luz tabela pagina""".split())
EN_MARCADORES = set("""the of and to for with in on power supply cabinet switch button emergency relay safety voltage
cable diagram connection control stop input output door light station panel signal valve sensor protection
grounding distribution energy table page box""".split())
