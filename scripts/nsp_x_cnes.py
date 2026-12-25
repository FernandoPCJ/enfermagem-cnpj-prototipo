"""
Cruzamento NSP (Anvisa) x vínculos de enfermagem (CNES).

Responde uma pergunta só: que fatia dos vínculos de enfermagem do CNES está
em estabelecimento com Núcleo de Segurança do Paciente cadastrado na Anvisa.

    python scripts/nsp_x_cnes.py --nsp-cnes <nsp_cnes.txt> \\
        --competencia 2026-08 --saida publicado/anvisa_nsp

O denominador é SEMPRE vínculo do próprio CNES. A Anvisa entra só como uma
marca no estabelecimento: tem NSP cadastrado ou não. Nada da Anvisa é somado
ao numerador, e nenhuma contagem da Anvisa aparece na saída deste script —
senão o percentual misturaria dois universos.

O que o cruzamento NÃO diz:
  - se o núcleo funciona (a Anvisa registra cadastro, não funcionamento);
  - que o profissional participa do núcleo;
  - nada sobre estabelecimento que o CNES não conhece.

Precisa de pandas + pyarrow, porque lê os parquet do CNES. Os outros scripts
de coleta são só biblioteca padrão; este não tem como ser.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import cnes  # noqa: E402

# As três categorias de enfermagem, na ordem em que saem na tabela.
CLASSES = (cnes.CLASSE_ENFERMEIRO, cnes.CLASSE_TECNICO, cnes.CLASSE_AUXILIAR)

# Do cnes.py, que por sua vez lê o cbo_enfermagem.py: fonte única.
ROTULOS = dict(cnes.ROTULO_DA_CLASSE)

ARQUIVO_SAIDA = "nsp_x_cnes_vinculos.csv"
ARQUIVO_RESUMO = "nsp_x_cnes_resumo.txt"

AVISO = (
    "O denominador é o total de vínculos do próprio CNES. A Anvisa só marca "
    "o estabelecimento como tendo NSP cadastrado — não mede se o núcleo "
    "funciona, nem diz que o profissional participa dele."
)


def mil(valor: int) -> str:
    return f"{int(valor):,}".replace(",", ".")


def pct(parte: int, total: int) -> str:
    if not total:
        return "—"
    return f"{parte / total * 100:.1f}".replace(".", ",") + "%"


def normaliza_cnes(valor) -> str:
    """Código de estabelecimento com 7 dígitos.

    Aqui o zero à esquerda É completado, ao contrário do que o
    anvisa_nsp.py faz na leitura: lá, completar inventaria um código que o
    arquivo não trouxe; aqui, os dois lados são códigos do MESMO universo de
    7 dígitos e o padding é só normalização de junção. O CNES grava
    "0439924"; a exportação da Anvisa pode ter perdido o zero.
    """
    if valor is None:
        return ""
    texto = str(valor).strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    if not texto or not texto.isdigit():
        return ""
    return texto.zfill(7)


def le_grupos_do_nsp(caminho) -> dict[str, str]:
    """O nsp_cnes_grupo.csv, se existir. Sem ele, o diagnóstico sai sem grupo."""
    arquivo = Path(caminho)
    if not arquivo.is_file():
        return {}
    with arquivo.open(encoding="utf-8-sig", newline="") as fh:
        return {normaliza_cnes(l["cnes"]): l["grupo"]
                for l in csv.DictReader(fh, delimiter=";")
                if normaliza_cnes(l.get("cnes"))}


# Acima deste percentual de hospitais entre os não encontrados, o resumo
# avisa: hospital que o CNES não conhece é sinal de problema no código, não
# de órgão de gestão sem atendimento.
PISO_AVISO_HOSPITAL = 20.0
GRUPO_HOSPITAL = "Serviço de saúde – hospital"


def le_cnes_do_nsp(caminho) -> set[str]:
    """Os códigos do nsp_cnes.txt, um por linha."""
    arquivo = Path(caminho)
    if not arquivo.is_file():
        sys.exit(f"ERRO: não encontrei {arquivo}. Rode antes o "
                 f"scripts/anvisa_nsp.py para gerar o nsp_cnes.txt.")
    codigos = {normaliza_cnes(l) for l in
               arquivo.read_text(encoding="utf-8").splitlines()}
    codigos.discard("")
    if not codigos:
        sys.exit(f"ERRO: {arquivo} não tem nenhum código válido.")
    return codigos


def conta_quadro(quadro: pd.DataFrame, com_nsp: set[str],
                 origem: str = "") -> tuple[pd.DataFrame, set[str]]:
    """Vínculos por classe, e os estabelecimentos vistos.

    Não lê arquivo: recebe o DataFrame já lido. É aqui que mora toda a
    lógica do cruzamento, e por isso dá para testá-la sem parquet nenhum.
    """
    mapa = cnes.mapa_de_colunas(quadro)
    coluna_cbo = mapa.get("cbo")
    coluna_estab = mapa.get("estabelecimento")
    if not coluna_cbo or not coluna_estab:
        sys.exit(f"ERRO: {origem or 'o arquivo'} não tem coluna de CBO "
                 f"({coluna_cbo}) ou de estabelecimento ({coluna_estab}).")

    classes = quadro[coluna_cbo].map(cnes.classifica_cbo)
    estabelecimentos = quadro[coluna_estab].map(normaliza_cnes)
    tem_nsp = estabelecimentos.isin(com_nsp)

    linhas = []
    for classe in CLASSES:
        da_classe = classes == classe
        total = int(da_classe.sum())
        if not total:
            continue
        linhas.append({
            "classe": classe,
            "vinculos_total": total,
            "vinculos_em_estab_com_nsp": int((da_classe & tem_nsp).sum()),
        })
    # todas as classes do recorte, para a conciliação com a aba CNES
    conciliacao = Counter(
        {classe: int(quantos) for classe, quantos
         in classes.value_counts().items()})
    return (pd.DataFrame(linhas), set(estabelecimentos) - {""}, conciliacao)


def cruza(pasta_cnes, competencia, com_nsp: set[str], ler=None):
    """Percorre as 27 UFs e soma. Devolve a tabela e o que o resumo precisa.

    `ler` existe para o teste injetar DataFrames no lugar dos parquet; em
    produção é o `pd.read_parquet`. Cada arquivo é lido UMA vez.
    """
    ler = ler or pd.read_parquet
    por_uf = []
    ufs_lidas, ufs_faltando = [], []
    estabelecimentos_do_cnes = set()
    conciliacao = Counter()

    for uf in cnes.UFS:
        caminho = cnes.caminho_parquet_enfermagem(uf, competencia, pasta_cnes)
        if not caminho.is_file():
            ufs_faltando.append(uf)
            continue
        ufs_lidas.append(uf)
        print(f"lendo {caminho.name}...", file=sys.stderr)
        quadro = ler(caminho)
        tabela, estabelecimentos, classes = conta_quadro(
            quadro, com_nsp, caminho.name)
        estabelecimentos_do_cnes |= estabelecimentos
        conciliacao.update(classes)
        if tabela.empty:
            continue
        tabela.insert(0, "uf", uf)
        por_uf.append(tabela)

    if not por_uf:
        sys.exit("ERRO: nenhum parquet de enfermagem encontrado. Rode antes "
                 "o scripts/processar_cnes.py.")

    juntas = pd.concat(por_uf, ignore_index=True)
    juntas["pct"] = [
        round(n / t * 100, 2) if t else 0.0
        for n, t in zip(juntas["vinculos_em_estab_com_nsp"],
                        juntas["vinculos_total"])]
    juntas["classe_rotulo"] = juntas["classe"].map(ROTULOS)
    nao_encontrados = com_nsp - estabelecimentos_do_cnes
    estabelecimentos_do_cnes_recorte = estabelecimentos_do_cnes
    return juntas, {
        "ufs_lidas": ufs_lidas, "ufs_faltando": ufs_faltando,
        "nsp_no_cnes": len(com_nsp & estabelecimentos_do_cnes),
        "nsp_total": len(com_nsp),
        "estabelecimentos_do_cnes": len(estabelecimentos_do_cnes),
        "nao_encontrados": nao_encontrados,
        "estabelecimentos_do_recorte": estabelecimentos_do_cnes_recorte,
        "conciliacao": conciliacao,
    }


def exporta(tabela: pd.DataFrame, contexto: dict, saida) -> None:
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)

    with (saida / ARQUIVO_SAIDA).open("w", newline="",
                                     encoding="utf-8-sig") as fh:
        escritor = csv.writer(fh, delimiter=";")
        escritor.writerow(["uf", "categoria", "vinculos_total",
                           "vinculos_em_estab_com_nsp", "pct"])
        for _, linha in tabela.sort_values(["uf", "classe"]).iterrows():
            escritor.writerow([linha["uf"], linha["classe_rotulo"],
                               linha["vinculos_total"],
                               linha["vinculos_em_estab_com_nsp"],
                               linha["pct"]])
        # o Brasil entra como linha própria, por categoria
        nacional = tabela.groupby("classe", as_index=False)[
            ["vinculos_total", "vinculos_em_estab_com_nsp"]].sum()
        for _, linha in nacional.iterrows():
            total = int(linha["vinculos_total"])
            com = int(linha["vinculos_em_estab_com_nsp"])
            escritor.writerow(["BR", ROTULOS[linha["classe"]], total, com,
                               round(com / total * 100, 2) if total else 0.0])

    (saida / ARQUIVO_RESUMO).write_text(texto_do_resumo(tabela, contexto),
                                        encoding="utf-8")


def diagnostico_dos_nao_encontrados(contexto: dict) -> list[str]:
    """Por grupo da Anvisa, quem tem NSP e o CNES não conhece.

    Só contagens. O esperado é a maioria em "gestão e vigilância": secretaria
    e prefeitura não são estabelecimento de atendimento, então não têm
    registro no CNES. Hospital não encontrado é outra história — aí o
    problema é provavelmente o código, e o resumo avisa.
    """
    nao_encontrados = contexto.get("nao_encontrados") or set()
    if not nao_encontrados:
        return []
    grupos = contexto.get("grupos_do_nsp") or {}
    por_grupo = Counter(grupos.get(codigo, "(grupo desconhecido)")
                        for codigo in nao_encontrados)
    total = sum(por_grupo.values())

    linhas = ["Com NSP e fora do recorte do CNES", "-" * 62,
              f"  {mil(total)} estabelecimento(s), por grupo da Anvisa:"]
    for grupo, quantos in por_grupo.most_common():
        linhas.append(f"      {grupo:34s} {mil(quantos):>7s} "
                      f"{pct(quantos, total):>7s}")
    hospitais = por_grupo.get(GRUPO_HOSPITAL, 0)
    fatia = hospitais / total * 100 if total else 0.0
    linhas.append("")
    if fatia >= PISO_AVISO_HOSPITAL:
        linhas += [
            f"  ATENÇÃO: {pct(hospitais, total)} dos não encontrados são",
            "  hospitais. Secretaria e prefeitura não terem registro no CNES",
            "  é esperado; hospital, não. Suspeite do código — zero à",
            "  esquerda perdido, CNES desativado ou competência diferente.",
            ""]
    else:
        linhas += [
            "  Hospital é minoria entre os não encontrados, que é o",
            "  esperado: órgão de gestão não é estabelecimento de",
            "  atendimento e não tem registro no CNES.",
            ""]
    return linhas


def texto_da_conciliacao(contexto: dict) -> list[str]:
    """Por que este total difere do da aba CNES do app.

    A aba conta TODO o recorte de enfermagem; o cruzamento conta só as três
    categorias. A diferença é a classe "outra ocupação de enfermagem".

    Até 23/12/2026 essa diferença valia 123.750 vínculos, porque o
    `classifica_cbo` reconhecia só 322205 como técnico e 322230 como
    auxiliar, e técnico e auxiliar de especialidade caíam ali. Com a regra
    única do cbo_enfermagem.py sobrou só o que de fato não tem categoria
    (322240 e companhia): 65 vínculos em 2026-08, 0,004% do recorte. A
    conciliação continua impressa porque "quase zero" não é zero.
    """
    conciliacao = contexto.get("conciliacao") or Counter()
    if not conciliacao:
        return []
    das_tres = sum(conciliacao.get(c, 0) for c in CLASSES)
    outra = conciliacao.get(cnes.CLASSE_OUTRA_ENFERMAGEM, 0)
    recorte = das_tres + outra

    linhas = [
        "Conciliação com a aba CNES do app", "-" * 62,
        f"  recorte de enfermagem (aba CNES):  {mil(recorte)}",
        f"  três categorias (este cruzamento): {mil(das_tres)}",
        f"  diferença:                         {mil(outra)} "
        f"({pct(outra, recorte)})",
        "",
        "  A diferença é a classe “outra ocupação de enfermagem”: código",
        "  da família 3222 sem categoria definida, como o 322240.",
        "",
        "  Até 23/12/2026 essa diferença valia 123.750 vínculos, porque o",
        "  classifica_cbo reconhecia só 322205 como técnico e 322230 como",
        "  auxiliar; técnico e auxiliar de especialidade (do trabalho, de",
        "  terapia intensiva, psiquiátrica, da ESF) caíam nela. CNES, RAIS",
        "  e SINAN agora usam a mesma regra (cbo_enfermagem.py) e sobrou",
        "  só o resíduo de verdade.",
        "",
        "  Ainda assim os dois números medem recortes diferentes: não",
        "  devem ser apresentados lado a lado sem esta nota.",
        "",
    ]
    return linhas


def texto_do_resumo(tabela: pd.DataFrame, contexto: dict) -> str:
    total = int(tabela["vinculos_total"].sum())
    com_nsp = int(tabela["vinculos_em_estab_com_nsp"].sum())

    linhas = [
        "NSP (Anvisa) x vínculos de enfermagem (CNES)",
        "=" * 62, "",
        f"  {pct(com_nsp, total)} dos vínculos de enfermagem do CNES estão "
        f"em",
        "  estabelecimentos com NSP cadastrado na Anvisa",
        "",
        f"  vínculos de enfermagem (CNES):     {mil(total)}",
        f"  em estabelecimento com NSP:        {mil(com_nsp)}",
        "",
        "Por categoria",
        "-" * 62,
    ]
    nacional = tabela.groupby("classe", as_index=False)[
        ["vinculos_total", "vinculos_em_estab_com_nsp"]].sum()
    for classe in CLASSES:
        da_classe = nacional[nacional["classe"] == classe]
        if da_classe.empty:
            continue
        t = int(da_classe["vinculos_total"].iloc[0])
        c = int(da_classe["vinculos_em_estab_com_nsp"].iloc[0])
        linhas.append(f"  {ROTULOS[classe]:24s} {mil(c):>10s} de "
                      f"{mil(t):>10s}  {pct(c, t):>7s}")

    linhas += [
        "", "Cobertura do cruzamento", "-" * 62,
        f"  UFs lidas:                         "
        f"{len(contexto['ufs_lidas'])}",
    ]
    if contexto["ufs_faltando"]:
        linhas.append(f"  UFs sem parquet:                   "
                      f"{', '.join(contexto['ufs_faltando'])}")
    linhas += [
        f"  estabelecimentos com NSP (Anvisa): "
        f"{mil(contexto['nsp_total'])}",
        f"  destes, conhecidos pelo CNES:      "
        f"{mil(contexto['nsp_no_cnes'])} "
        f"({pct(contexto['nsp_no_cnes'], contexto['nsp_total'])})",
        f"  estabelecimentos no recorte CNES:  "
        f"{mil(contexto['estabelecimentos_do_cnes'])}",
        "",
        "  O NSP que o CNES não conhece fica de fora do numerador por",
        "  construção: não há vínculo para contar nele.",
        "",
    ]

    linhas += diagnostico_dos_nao_encontrados(contexto)
    linhas += texto_da_conciliacao(contexto)
    linhas += ["Leitura dos números", "-" * 62]
    for pedaco in AVISO.split(". "):
        linhas.append(f"  {pedaco if pedaco.endswith('.') else pedaco + '.'}")
    linhas.append("")
    return "\n".join(linhas)


# -------------------------------------------------------- diagnóstico --
#
# Por que um estabelecimento com NSP não aparece no recorte de enfermagem.
# Só contagens: nenhum código, nome, CNPJ ou município sai daqui.
#
# As quatro hipóteses da investigação de 24/12, e o que cada uma é de fato:
#
#   (a) código com menos de 7 dígitos — NÃO está entre os não encontrados:
#       o anvisa_nsp.py descarta esses códigos antes de gravar o
#       nsp_cnes.txt. É uma perda SEPARADA, medida no CSV bruto.
#   (b) existe no CNES da competência, sem nenhum vínculo de enfermagem.
#   (c) não existe em nenhum arquivo do CNES da competência.
#   (d) UF da Anvisa diferente da do CNES — NÃO causa não-encontrado: o
#       cruzamento junta por código, no país inteiro. É conferência de
#       qualidade entre os ENCONTRADOS.
#
# Ou seja: entre os não encontrados só existem (b) e (c). Separar as quatro
# como se fossem causas paralelas levaria a procurar numerador onde não há.

MOTIVO_SEM_ENFERMAGEM = "existe no CNES, sem vínculo de enfermagem"
MOTIVO_AUSENTE = "não existe no CNES desta competência"
MOTIVO_INDETERMINADO = "sem arquivo do CNES para decidir"


def classifica_nao_encontrados(nao_encontrados, no_cnes, grupos,
                               ufs_cobertas=None, uf_do_nsp=None) -> dict:
    """Motivo × grupo, só em contagens.

    `no_cnes` é o conjunto de códigos que existem no CNES da competência
    com QUALQUER ocupação — do ST ou do PF completo. `ufs_cobertas` diz de
    quais UFs esse conjunto fala: código de UF não coberta não dá para
    julgar, e vira MOTIVO_INDETERMINADO em vez de virar "não existe".
    Chutar ausência a partir de arquivo que não foi lido inventaria um
    diagnóstico.
    """
    quadro = defaultdict(Counter)
    for codigo in nao_encontrados:
        grupo = grupos.get(codigo, "(grupo desconhecido)")
        uf = (uf_do_nsp or {}).get(codigo)
        if ufs_cobertas is not None and uf not in ufs_cobertas:
            motivo = MOTIVO_INDETERMINADO
        elif codigo in no_cnes:
            motivo = MOTIVO_SEM_ENFERMAGEM
        else:
            motivo = MOTIVO_AUSENTE
        quadro[motivo][grupo] += 1
    return {motivo: dict(contagem) for motivo, contagem in quadro.items()}


def recuperaveis_por_zero_a_esquerda(curtos, no_recorte) -> dict:
    """Códigos de menos de 7 dígitos que, completados, existem no recorte.

    Completar com zero aqui é legítimo: a pergunta é justamente se o zero
    se perdeu na exportação da Anvisa. O que não se faz é completar na
    leitura e seguir como se o código tivesse vindo assim.
    """
    recuperados = {c for c in curtos if normaliza_cnes(c) in no_recorte}
    return {"curtos": len(curtos), "recuperados": len(recuperados)}


def vinculos_dos_codigos(pasta_cnes, competencia, codigos, ler=None) -> int:
    """Vínculos de enfermagem nos estabelecimentos dados.

    Passada extra, só no --diagnostico e só para os poucos códigos
    recuperados: é o número que responde "quanto do numerador falta".
    """
    if not codigos:
        return 0
    ler = ler or pd.read_parquet
    alvo = {normaliza_cnes(c) for c in codigos}
    total = 0
    for uf in cnes.UFS:
        caminho = cnes.caminho_parquet_enfermagem(uf, competencia, pasta_cnes)
        if not caminho.is_file():
            continue
        quadro = ler(caminho)
        if quadro.empty:
            continue
        coluna = cnes.mapa_de_colunas(quadro).get("estabelecimento")
        if not coluna:
            continue
        total += int(quadro[coluna].astype(str)
                     .map(normaliza_cnes).isin(alvo).sum())
    return total


def tabela_do_diagnostico(quadro: dict) -> list[str]:
    """Motivo × grupo, em texto."""
    grupos = sorted({g for contagem in quadro.values() for g in contagem})
    if not grupos:
        return []
    largura = max(len(g) for g in grupos) + 2
    linhas = ["Motivo × grupo da Anvisa", "-" * 62]
    for motivo in sorted(quadro):
        total = sum(quadro[motivo].values())
        linhas.append(f"  {motivo} — {mil(total)}")
        for grupo in grupos:
            quantos = quadro[motivo].get(grupo, 0)
            if quantos:
                linhas.append(f"      {grupo:<{largura}s} {mil(quantos):>7s}")
        linhas.append("")
    return linhas


def conclusao_do_diagnostico(quadro: dict, zeros: dict,
                             vinculos_recuperaveis: int) -> list[str]:
    """Quanto do numerador poderia estar faltando."""
    sem_enfermagem = sum(quadro.get(MOTIVO_SEM_ENFERMAGEM, {}).values())
    ausentes = sum(quadro.get(MOTIVO_AUSENTE, {}).values())
    indeterminados = sum(quadro.get(MOTIVO_INDETERMINADO, {}).values())

    linhas = ["Quanto do numerador pode estar faltando", "-" * 62]
    linhas.append(
        f"  {mil(sem_enfermagem)} existem no CNES e não têm NENHUM vínculo de")
    linhas.append(
        "  enfermagem declarado: não há vínculo para somar ao numerador.")
    linhas.append(
        f"  {mil(ausentes)} não existem no CNES da competência: idem.")
    if indeterminados:
        linhas.append(
            f"  {mil(indeterminados)} ficaram sem diagnóstico por falta de")
        linhas.append("  arquivo do CNES — ver a lista de UFs acima.")
    linhas.append("")
    linhas.append(
        f"  Recuperáveis por zero à esquerda: {mil(zeros['recuperados'])} de "
        f"{mil(zeros['curtos'])} códigos curtos,")
    linhas.append(
        f"  valendo {mil(vinculos_recuperaveis)} vínculo(s) de enfermagem.")
    linhas.append("")
    linhas.append(
        "  O numerador que falta é, portanto, o dos códigos recuperáveis —")
    linhas.append(
        "  e só ele. Hospital com NSP e sem enfermeiro declarado é falha de")
    linhas.append(
        "  preenchimento do CNES, não vínculo escondido que o cruzamento")
    linhas.append("  deixou de achar.")
    linhas.append("")
    return linhas


# Onde o ST mora no FTP do DATASUS, para a mensagem de falta.
CAMINHO_ST_NO_FTP = "/dissemin/publicos/CNES/200508_/Dados/ST/"


def estabelecimentos_do_cnes(pasta_st, pasta_pf, competencia, ler_dbc=None):
    """Códigos do CNES da competência com QUALQUER ocupação.

    Prefere o ST (um registro por estabelecimento, bem menor) e cai no PF
    completo quando o ST não está no disco. Devolve o conjunto e as UFs
    de que ele fala — sem isso não dá para distinguir "não existe" de
    "não foi lido".
    """
    codigos, cobertas, faltando = set(), set(), []
    aamm = competencia.replace("-", "")[2:]

    for uf in cnes.UFS:
        caminho = None
        if pasta_st:
            candidato = Path(pasta_st) / f"ST{uf}{aamm}.dbc"
            if candidato.is_file():
                caminho = candidato
        if caminho is None and pasta_pf:
            candidato = Path(pasta_pf) / f"PF{uf}{aamm}.dbc"
            if candidato.is_file():
                caminho = candidato
        if caminho is None:
            faltando.append(uf)
            continue

        quadro = (ler_dbc or _le_dbc)(caminho)
        coluna = "CNES" if "CNES" in quadro.columns else quadro.columns[0]
        codigos |= set(quadro[coluna].astype(str).map(normaliza_cnes))
        cobertas.add(uf)

    return codigos, cobertas, faltando


def _le_dbc(caminho):
    import tempfile

    import cnes_dbc

    resultado = cnes_dbc.para_dataframe(str(caminho), tempfile.mkdtemp())
    return resultado[0] if isinstance(resultado, tuple) else resultado


def texto_do_que_falta(faltando, competencia) -> list[str]:
    """O que baixar, e o comando. Não baixa nada."""
    if not faltando:
        return []
    aamm = competencia.replace("-", "")[2:]
    return [
        "Arquivos do CNES que faltam para fechar o diagnóstico",
        "-" * 62,
        f"  {len(faltando)} UF(s) sem ST nem PF completo no disco:",
        f"      {' '.join(faltando)}",
        "",
        "  O recorte publicado (pf_enfermagem_*.parquet) NÃO serve aqui: ele",
        "  já vem filtrado por enfermagem, então todo estabelecimento sem",
        "  enfermeiro parece inexistente. Por isso o diagnóstico precisa do",
        "  arquivo de todas as ocupações.",
        "",
        "  Prefira o ST (estabelecimentos): é um registro por",
        f"  estabelecimento, bem menor que o PF. No FTP do DATASUS em",
        f"  {CAMINHO_ST_NO_FTP}, como ST<UF>{aamm}.dbc.",
        "",
        "  Para baixar só o que falta:",
        "",
        f"      python scripts/baixar_cnes_pf.py --tipo ST "
        f"--competencia {competencia}",
        f"          --uf {' '.join(faltando)}",
        "",
        "  Depois rode este diagnóstico de novo com --st dados/cnes/brutos.",
        "",
    ]


def texto_do_diagnostico(contexto: dict, a) -> str:
    """O relatório do --diagnostico. Não grava nada, não baixa nada."""
    nao_encontrados = contexto.get("nao_encontrados") or set()
    grupos = contexto.get("grupos_do_nsp") or {}

    no_cnes, cobertas, faltando = estabelecimentos_do_cnes(
        a.st, a.pf_completo, a.competencia)

    uf_do_nsp, curtos = {}, []
    if a.nsp_entrada:
        uf_do_nsp, curtos = le_uf_e_curtos(a.nsp_entrada)

    quadro = classifica_nao_encontrados(
        nao_encontrados, no_cnes, grupos,
        ufs_cobertas=cobertas or None, uf_do_nsp=uf_do_nsp)
    no_recorte = contexto.get("estabelecimentos_do_recorte") or set()
    zeros = recuperaveis_por_zero_a_esquerda(curtos, no_recorte)
    recuperados = {normaliza_cnes(c) for c in curtos
                   if normaliza_cnes(c) in no_recorte}
    vinculos = vinculos_dos_codigos(a.cnes, a.competencia, recuperados)

    linhas = [
        "Diagnóstico dos NSP fora do recorte de enfermagem",
        "=" * 62, "",
        f"  não encontrados: {mil(len(nao_encontrados))}",
        f"  UFs com arquivo do CNES lido: {len(cobertas)} de {len(cnes.UFS)}",
        "",
    ]
    linhas += tabela_do_diagnostico(quadro)
    linhas += conclusao_do_diagnostico(quadro, zeros, vinculos)
    linhas += texto_do_que_falta(faltando, a.competencia)
    return "\n".join(linhas)


def le_uf_e_curtos(caminho):
    """UF por código e os códigos de menos de 7 dígitos, do CSV da Anvisa."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "anvisa_nsp", Path(__file__).resolve().parent / "anvisa_nsp.py")
    anvisa = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(anvisa)

    uf_do_nsp, curtos = {}, []
    for linha in anvisa.le_linhas(caminho):
        bruto = anvisa.limpa(linha.get(anvisa.COLUNA_CNES))
        if not bruto:
            continue
        codigo = anvisa.cnes_valido(bruto)
        if codigo:
            uf_do_nsp.setdefault(normaliza_cnes(codigo),
                                 anvisa.sigla_da_uf(linha.get(anvisa.COLUNA_UF)))
        elif bruto.isdigit() and len(bruto) < 7:
            curtos.append(bruto)
    return uf_do_nsp, curtos


def main(argumentos=None) -> int:
    ap = argparse.ArgumentParser(
        description="Cruza o NSP da Anvisa com os vínculos do CNES")
    ap.add_argument("--nsp-cnes", required=True,
                    help="o nsp_cnes.txt gerado pelo anvisa_nsp.py")
    ap.add_argument("--competencia", required=True,
                    help="competência do CNES, AAAA-MM (ex.: 2026-08)")
    ap.add_argument("--cnes", default=None,
                    help="pasta dos parquet (padrão: dados/cnes/processados)")
    ap.add_argument("--saida", default=str(Path("publicado") / "anvisa_nsp"),
                    help="pasta de saída (padrão: publicado/anvisa_nsp)")
    ap.add_argument("--diagnostico", action="store_true",
                    help="investiga os NSP fora do recorte; não grava nada")
    ap.add_argument("--st", default=None,
                    help="pasta com os ST<UF><AAMM>.dbc (só --diagnostico)")
    ap.add_argument("--pf-completo", default=None,
                    help="pasta com os PF<UF><AAMM>.dbc de todas as ocupações")
    ap.add_argument("--nsp-entrada", default=None,
                    help="CSV bruto da Anvisa, para os códigos curtos")
    a = ap.parse_args(argumentos)

    com_nsp = le_cnes_do_nsp(a.nsp_cnes)
    tabela, contexto = cruza(a.cnes, a.competencia, com_nsp)
    # o mapa de grupos mora ao lado do nsp_cnes.txt
    contexto["grupos_do_nsp"] = le_grupos_do_nsp(
        Path(a.nsp_cnes).with_name("nsp_cnes_grupo.csv"))

    if a.diagnostico:
        print(texto_do_diagnostico(contexto, a))
        return 0

    exporta(tabela, contexto, a.saida)
    print(texto_do_resumo(tabela, contexto))
    print(f"Tabelas gravadas em: {a.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
