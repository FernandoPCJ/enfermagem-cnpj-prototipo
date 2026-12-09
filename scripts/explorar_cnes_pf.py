"""
Exploração do PF do CNES: o arquivo responde às perguntas de vínculo, jornada
e local de trabalho?

    python scripts/explorar_cnes_pf.py --arquivo dados/cnes/processados/pf_CE_2608.parquet

Só imprime na tela. Não grava nada, não publica nada, não cria aba.

Nunca mostra valor de campo que identifique pessoa (nome, CPF, CNS): esses
aparecem só como % preenchido e número de distintos.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
import cnes_cnv  # noqa: E402

cnes.prepara_saida_utf8()

LARGURA = 78
PASTA_TABELAS = Path("dados/cnes/tabelas")
PARQUET_CNPJ = Path("dados/processados/estabelecimentos_enfermagem_2026-08.parquet")


def titulo(texto: str) -> None:
    print()
    print("=" * LARGURA)
    print(texto)
    print("=" * LARGURA)


def subtitulo(texto: str) -> None:
    print()
    print(texto)
    print("-" * min(len(texto), LARGURA))


def imprime(df: pd.DataFrame, limite: int | None = None) -> None:
    recorte = df if limite is None else df.head(limite)
    print(recorte.to_string(index=False))
    if limite is not None and len(df) > limite:
        print(f"... e {len(df) - limite} linha(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Explora um parquet de PF do CNES.")
    parser.add_argument("--arquivo", required=True, type=Path)
    parser.add_argument("--top-cbo", type=int, default=25,
                        help="quantos CBOs listar fora da enfermagem")
    parser.add_argument("--tabelas", type=Path, default=PASTA_TABELAS,
                        help=f"pasta com os .cnv do TAB_CNES (padrão: {PASTA_TABELAS})")
    parser.add_argument("--cnpj", type=Path, default=PARQUET_CNPJ,
                        help="parquet COMPLETO de CNPJ de enfermagem, para o "
                             f"cruzamento (padrão: {PARQUET_CNPJ})")
    parser.add_argument("--uf", default=None,
                        help="UF para recortar o lado da Receita no cruzamento "
                             "(padrão: deduz do nome do arquivo)")
    args = parser.parse_args(argv)

    if not args.arquivo.is_file():
        parser.error(f"arquivo não encontrado: {args.arquivo}")

    df = pd.read_parquet(args.arquivo)

    tabelas = cnes_cnv.carrega_tabelas(args.tabelas)
    faltando = [papel for papel, tabela in tabelas.items() if tabela is None]

    titulo(f"PF do CNES — {args.arquivo.name}")
    print(f"  linhas (vínculos): {len(df):,}")
    print(f"  colunas:           {len(df.columns)}")
    print("\n  Uma linha é um VÍNCULO: profissional + estabelecimento + CBO.")
    print("  O mesmo profissional aparece mais de uma vez se tiver mais de um.")

    print(f"\n  Tabelas de domínio em {args.tabelas}:")
    for papel, tabela in tabelas.items():
        if tabela is None:
            print(f"    {papel:<20} — AUSENTE —")
        else:
            aviso = (f"  ({len(tabela.nao_parseadas)} linha(s) não parseada(s))"
                     if tabela.nao_parseadas else "")
            print(f"    {papel:<20} {len(tabela):>6} códigos{aviso}")
    if faltando:
        print(f"\n  Sem tabela oficial para: {', '.join(faltando)}.")
        print("  Rode scripts/baixar_tabelas_cnes.py; sem ela os rótulos ficam")
        print("  marcados como palpite ou como '(sem rótulo na tabela)'.")

    # ---------------------------------------------------------------- colunas
    titulo("1. Colunas, tipos e preenchimento")
    imprime(cnes.perfil_das_colunas(df))
    print("\n  'sensivel = True' marca campo que identifica pessoa: o exemplo")
    print("  fica oculto de propósito.")

    mapa = cnes.mapa_de_colunas(df)
    subtitulo("Colunas que a investigação procura")
    achadas = pd.DataFrame(
        [{"papel": papel,
          "coluna_encontrada": coluna or "— AUSENTE —",
          "candidatos_testados": ", ".join(cnes.CANDIDATOS_DE_COLUNA[papel])}
         for papel, coluna in mapa.items()])
    imprime(achadas)

    coluna_cbo = mapa["cbo"]
    if coluna_cbo is None:
        print("\nSem coluna de CBO: não há como filtrar enfermagem.")
        print("Veja a lista de colunas acima e me diga os nomes reais.")
        return 1

    # ------------------------------------------------------------------- CBO
    titulo("2. CBO — quais ocupações de enfermagem existem neste arquivo")
    todos = cnes.contagem_por_cbo(df, coluna_cbo)
    da_enfermagem = todos[todos["classe"] != cnes.CLASSE_FORA]

    no_recorte = todos[~todos["classe"].isin(
        [cnes.CLASSE_FORA, cnes.CLASSE_EXCLUIDA])]
    excluidos = cnes.tabela_de_excluidos(todos, tabelas["cbo"])

    print(f"  CBOs distintos no arquivo:         {len(todos)}")
    print(f"  CBOs das famílias 2235 / 3222:     {len(da_enfermagem)}")
    print(f"  excluídos do recorte:              {len(excluidos)}")
    print(f"  CBOs no recorte de enfermagem:     {len(no_recorte)}")
    print(f"  vínculos no recorte:               "
          f"{int(no_recorte['vinculos'].sum()):,} de {len(df):,} "
          f"({no_recorte['vinculos'].sum() / len(df) * 100:.1f}%)")

    subtitulo("CBOs no recorte de enfermagem")
    imprime(no_recorte[["cbo", "rotulo", "classe", "vinculos", "pct"]])
    print("\n  O filtro é por FAMÍLIA (prefixo 2235 e 3222), não por lista de")
    print("  códigos — assim um CBO novo da família entra automaticamente.")
    print("  Depois da família, aplica-se a lista de exclusão abaixo.")

    subtitulo("Excluídos do recorte")
    if excluidos.empty:
        print("  Nenhum dos códigos excluídos aparece neste arquivo.")
        print(f"  (a lista tem {len(cnes.CBOS_EXCLUIDOS)}: "
              f"{', '.join(sorted(cnes.CBOS_EXCLUIDOS))})")
    else:
        imprime(excluidos)
        total_excluido = int(excluidos["vinculos"].sum())
        base = total_excluido + int(no_recorte["vinculos"].sum())
        print(f"\n  {total_excluido:,} vínculos ficaram FORA do recorte: "
              f"{total_excluido / base * 100:.1f}% do que a família")
        print("  2235/3222 pegaria. Estão nas famílias, mas o rótulo OFICIAL")
        print("  mostra que não são ocupação de enfermagem.")
    print()
    print("  >>> TODOS OS NÚMEROS DAS SEÇÕES SEGUINTES JÁ ESTÃO SEM ELES. <<<")
    print("      Para trazer algum de volta, tire o código de")
    print("      cnes.CBOS_EXCLUIDOS e rode de novo.")

    subtitulo("Por classe (já sem os excluídos)")
    por_classe = (no_recorte.groupby("classe", as_index=False)["vinculos"]
                  .sum().sort_values("vinculos", ascending=False))
    imprime(por_classe)

    subtitulo(f"Maiores CBOs FORA da enfermagem (para contexto)")
    imprime(todos[todos["classe"] == cnes.CLASSE_FORA][
        ["cbo", "vinculos", "pct"]], limite=args.top_cbo)

    subtitulo("Conferência do filtro contra a tabela oficial de CBO")
    avaliacao = cnes.avalia_filtro_cbo(todos, tabelas["cbo"])
    imprime(avaliacao)
    revisar = avaliacao[avaliacao["veredito"].str.startswith("REVISAR")]
    if not revisar.empty:
        print(f"\n  >>> {len(revisar)} código(s) NOVO(S) da família cujo rótulo oficial")
        print("      não menciona enfermagem, e que ainda não estão na lista de")
        print(f"      exclusão. Somam {int(revisar['vinculos'].sum()):,} vínculos. Decida se entram em")
        print("      cnes.CBOS_EXCLUIDOS — o critério é objetivo (o rótulo).")
    elif tabelas["cbo"] is not None:
        print("\n  Nenhum código fora da lista de exclusão tem rótulo oficial")
        print("  que desminta a família: o recorte está coerente.")

    enf = cnes.filtra_enfermagem(df, coluna_cbo)

    # --------------------------------------------------------------- vínculo
    titulo("3. Tipo de vínculo (só enfermagem)")
    coluna_vinculo = mapa["vinculo"]
    tabela_vinculo = tabelas["vinculo"]
    if coluna_vinculo:
        print(f"  Coluna usada: {coluna_vinculo}. O código tem 6 dígitos e é")
        print("  hierárquico: os dois primeiros são a família.")

        subtitulo("Por família (2 primeiros dígitos)")
        imprime(cnes.distribuicao_por_familia_de_vinculo(
            enf, coluna_vinculo, tabela_vinculo))

        subtitulo("Por código completo")
        distribuicao = cnes.distribuicao_de_vinculo(
            enf, coluna_vinculo, tabela_vinculo)
        imprime(distribuicao)
        if tabela_vinculo is None:
            print("\n  Sem a tabela oficial carregada: nenhum rótulo aqui é")
            print("  confiável. Rode scripts/baixar_tabelas_cnes.py.")
        else:
            print(f"\n  Fontes da tabela: {', '.join(tabela_vinculo.fontes)}.")
            print("  A coluna 'origem' diz de qual arquivo saiu cada rótulo.")

        subtitulo("Códigos sem rótulo oficial")
        sem_rotulo = cnes.tabela_sem_rotulo_oficial(distribuicao)
        if sem_rotulo.empty:
            print("  Nenhum: todos os códigos do arquivo estão no TAB_CNES.")
        else:
            imprime(sem_rotulo)
            total = int(sem_rotulo["vinculos"].sum())
            print(f"\n  {total:,} vínculos ({total / len(enf) * 100:.2f}% do recorte) "
                  "com código que o")
            print("  TAB_CNES não documenta. O rótulo desses é montado pela")
            print("  HIERARQUIA do próprio código (família e subtipo que a")
            print("  tabela documenta em códigos irmãos) e vem marcado com")
            print(f"  '{cnes.MARCA_NAO_DOCUMENTADO}'. Nenhum nome foi inventado.")
            inesperados = sem_rotulo[
                sem_rotulo["motivo"].str.startswith("NÃO ESPERADO")]
            if not inesperados.empty:
                print(f"\n  >>> {len(inesperados)} código(s) NOVO(S) sem rótulo, fora da")
                print("      lista de exceções conhecidas. Investigue e")
                print("      acrescente a cnes.VINCULOS_SEM_ROTULO_OFICIAL.")

        subtitulo("Conferência: família × flags do próprio arquivo")
        conferencia = cnes.confere_familias_contra_flags(enf, mapa)
        imprime(conferencia)
        if "confere" in conferencia.columns and conferencia["confere"].notna().any():
            if bool(conferencia["confere"].fillna(True).all()):
                print("\n  As famílias 01 e 02 coincidem exatamente com as flags")
                print("  VINCUL_C e VINCUL_A. A leitura das famílias está certa, e")
                print("  o resto (05 a 10) não tem NENHUMA flag ligada — nem")
                print("  contratado nem autônomo na contabilidade do próprio CNES.")
            else:
                print("\n  >>> A coincidência família/flag NÃO fechou nesta")
                print("      competência. Entenda isso antes de interpretar os")
                print("      números de vínculo.")
    else:
        print("  Nenhuma coluna de vínculo encontrada entre os candidatos.")

    for papel, descricao in (("vinculo_contratado", "contratado"),
                             ("vinculo_autonomo", "autônomo"),
                             ("vinculo_outro", "outro")):
        coluna = mapa[papel]
        if cnes.coluna_tem_dado(enf, coluna):
            subtitulo(f"{coluna} ({descricao})")
            contagem = (enf[coluna].astype("object").fillna("")
                        .astype(str).str.strip().value_counts())
            imprime(contagem.rename_axis("valor").reset_index(name="vinculos"))

    for papel, descricao in (("atende_sus", "atende pelo SUS"),
                             ("nao_atende_sus", "não atende pelo SUS"),
                             ("terceiro", "terceirizado")):
        coluna = mapa[papel]
        if cnes.coluna_tem_dado(enf, coluna):
            subtitulo(f"{coluna} ({descricao})")
            contagem = (enf[coluna].astype("object").fillna("")
                        .astype(str).str.strip().value_counts())
            imprime(contagem.rename_axis("valor").reset_index(name="vinculos"))

    # -------------------------------------------------------- carga horária
    titulo("4. Carga horária semanal (só enfermagem)")
    colunas_de_hora = [mapa[p] for p in cnes.COLUNAS_DE_HORAS if mapa[p]]
    if not colunas_de_hora:
        print("  Nenhuma coluna de carga horária encontrada.")
    else:
        print(f"  Colunas somadas: {', '.join(colunas_de_hora)}")
        total = cnes.carga_horaria_total(enf, mapa)
        imprime(cnes.faixas_de_carga(total))
        validos = total.dropna().astype(float)
        if not validos.empty:
            print(f"\n  mediana: {validos.median():.0f}h   "
                  f"média: {validos.mean():.1f}h   "
                  f"máximo: {validos.max():.0f}h")
            print("\n  ATENÇÃO AOS CORTES — a rodada anterior confundiu dois")
            print("  números por usar operadores diferentes sem dizer:")
            de_60_ou_mais = int((validos >= 60).sum())
            acima_de_60 = int((validos > 60).sum())
            print(f"    faixa '60h ou mais'  (>= 60):  {de_60_ou_mais:>7,} vínculos")
            print(f"    'acima de 60h'       (>  60):  {acima_de_60:>7,} vínculos")
            print(f"    exatamente 60h       (== 60):  "
                  f"{de_60_ou_mais - acima_de_60:>7,} vínculos")
            print("  A faixa inclui quem tem exatamente 60h; a outra linha não.")
            print("  Jornada muito alta num único vínculo costuma ser erro de")
            print("  cadastro; vale olhar antes de interpretar.")

    # ------------------------------------------- profissionais e vínculos
    titulo("5. Profissionais distintos e vínculos por profissional")
    coluna_id = mapa["identificador_profissional"]
    resumo = cnes.resumo_de_vinculos(enf, coluna_id)
    print(f"  vínculos de enfermagem: {resumo['vinculos']:,}")
    if resumo["profissionais_distintos"] is None:
        print(f"\n  {resumo['observacao']}")
    else:
        print(f"  profissionais distintos: {resumo['profissionais_distintos']:,}")
        print(f"  vínculos por profissional (média): "
              f"{resumo['vinculos_por_profissional']}")
        print(f"  mais vínculos num só profissional: "
              f"{resumo['max_vinculos_de_um_profissional']}")
        subtitulo("Quantos profissionais têm quantos vínculos")
        imprime(resumo["distribuicao"], limite=15)
        print(f"\n  {resumo['observacao']}")
        print("  O identificador NÃO é impresso em nenhum momento.")

        titulo("5b. Jornada por PROFISSIONAL (soma de todos os vínculos)")
        pessoas = cnes.jornada_por_profissional(enf, coluna_id, mapa)
        print("  Pergunta diferente da seção 4: lá cada VÍNCULO conta uma vez,")
        print("  aqui as horas de um mesmo profissional são somadas. Um técnico")
        print("  com três vínculos de 40h aparece três vezes em '40 a 44h' na")
        print("  seção 4 e uma vez em 'acima de 80h' aqui.")
        subtitulo("Faixas de jornada somada")
        imprime(cnes.faixas_de_jornada_por_profissional(pessoas))
        subtitulo("Jornada somada × número de vínculos")
        imprime(cnes.jornada_por_numero_de_vinculos(pessoas))
        horas = pd.to_numeric(pessoas["horas_semana"], errors="coerce").dropna()
        if not horas.empty:
            print(f"\n  mediana: {horas.median():.0f}h   "
                  f"média: {horas.mean():.1f}h   máximo: {horas.max():.0f}h")
            for corte in (60, 80, 120):
                quantos = int((horas > corte).sum())
                print(f"  acima de {corte}h somadas: {quantos:,} profissionais "
                      f"({quantos / len(horas) * 100:.2f}%)")
            print("  Acima de ~80h somadas a leitura mais provável é erro de")
            print("  cadastro ou vínculo encerrado que ficou no arquivo, não")
            print("  jornada real — vale conferir antes de citar.")

    # ------------------------------------------------- local de trabalho
    titulo("6. Local de trabalho")
    coluna_cnes = mapa["estabelecimento"]
    coluna_municipio = mapa["municipio"]
    if coluna_cnes:
        print(f"  estabelecimentos distintos com enfermagem: "
              f"{enf[coluna_cnes].nunique():,}")
    if coluna_municipio:
        print(f"  municípios distintos: {enf[coluna_municipio].nunique():,}")
        subtitulo("10 municípios com mais vínculos de enfermagem")
        imprime(cnes.top_municipios(enf, coluna_municipio,
                                    tabelas["municipio"], top=10))
        if tabelas["municipio"] is None:
            print("\n  Sem a tabela de municípios: só o código. Rode")
            print("  scripts/baixar_tabelas_cnes.py para ver os nomes.")
        print("\n  Atenção: aqui o município é código do IBGE (6 dígitos), não")
        print("  o código da Receita usado no resto do projeto. Cruzar as duas")
        print("  bases vai exigir uma tabela de correspondência.")
    if cnes.coluna_tem_dado(enf, mapa["tipo_unidade"]):
        subtitulo(f"Tipo de unidade ({mapa['tipo_unidade']}) - 15 maiores")
        imprime(cnes.contagem_com_rotulo(enf, mapa["tipo_unidade"],
                                         tabelas["tipo_unidade"], top=15))
        if tabelas["tipo_unidade"] is None:
            print("\n  Sem TP_ESTAB.CNV: só o código.")
    for papel, titulo_secao in (("esfera", "Esfera administrativa"),
                                ("gestao", "Tipo de gestão")):
        coluna = mapa.get(papel)
        if not cnes.coluna_tem_dado(enf, coluna):
            continue
        subtitulo(f"{titulo_secao} ({coluna})")
        designada = tabelas.get(papel)
        cobertura, fora = cnes.cobertura_da_tabela(enf, coluna, designada)
        usada, nome_usado = designada, (
            cnes.CANDIDATOS_DE_COLUNA and papel)

        if designada is not None and cobertura < 50:
            # a tabela apontada para o papel não serve para esta coluna
            alternativas = cnes.melhor_tabela_para_coluna(enf, coluna, tabelas)
            melhor = next((a for a in alternativas if a[0] != papel), None)
            print(f"  A tabela do papel '{papel}' decodifica só "
                  f"{cobertura:.0f}% dos valores desta coluna.")
            print(f"  Valores que ela não cobre: {', '.join(fora[:10])}")
            if melhor:
                usada, nome_usado = tabelas[melhor[0]], melhor[0]
                print(f"  A única tabela do pacote que cobre é a do papel "
                      f"'{melhor[0]}' ({melhor[1]:.0f}%).")
                print("  ATENÇÃO: coincidir o domínio não prova que significa a")
                print("  mesma coisa. Use como pista, não como decodificação")
                print("  confirmada — confira na documentação do CNES.")
            else:
                print("  Nenhuma tabela do pacote cobre estes valores.")
                print("  Os códigos vão crus abaixo, de propósito.")
                usada = None
        imprime(cnes.contagem_com_rotulo(enf, coluna, usada, top=10))
        if usada is not None and nome_usado != papel:
            print(f"\n  (rótulos vindos da tabela do papel '{nome_usado}')")

    # ------------------------------------------- natureza jurídica
    titulo("7. Natureza jurídica (correção da rodada anterior)")
    print("  O relatório anterior disse que o CNES não tem natureza jurídica")
    print("  nem CNPJ. Estava errado: NAT_JUR vem 100% preenchido, e há")
    print("  CPF_CNPJ com PF_PJ e CNPJ_MAN. Esta seção usa isso.")

    subtitulo("Vínculos de enfermagem por natureza jurídica")
    imprime(cnes.vinculo_por_natureza(enf, mapa, tabelas["natureza_juridica"]))
    if tabelas["natureza_juridica"] is None:
        print("\n  Sem a tabela oficial: só o código.")

    cruz = cnes.cruza_vinculo_e_natureza(enf, mapa)
    if not cruz.empty:
        subtitulo("Família de vínculo × natureza jurídica (vínculos)")
        print(cruz.to_string())
        print("\n  Lê-se por coluna: onde a família 08 se concentra diz em que")
        print("  tipo de empregador está aquele terço dos vínculos.")

    titulo("8. Ligacao CNES -> Receita (pelos 14 digitos do CNPJ)")
    pj = cnes.estabelecimentos_pj(enf, mapa)
    if pj.empty:
        print("  Sem coluna de CNPJ de estabelecimento: cruzamento impossível.")
    elif not args.cnpj.is_file():
        print(f"  Parquet de CNPJ não encontrado: {args.cnpj}")
        print("  Rode a preparação do CNPJ, ou passe --cnpj <caminho>.")
        print(f"\n  Do lado do CNES haveria {len(pj):,} estabelecimentos PJ com")
        print(f"  CNPJ de 14 dígitos e {int(pj['vinculos'].sum()):,} vínculos de enfermagem.")
    else:
        uf = args.uf or (cnes.partes_do_nome(
            args.arquivo.name.replace("pf_", "PF").replace("_", "")) or (None,))[0]
        if not uf:
            partes = args.arquivo.stem.split("_")
            uf = partes[1].upper() if len(partes) > 2 else None

        receita = pd.read_parquet(args.cnpj, columns=[
            "cnpj_completo", "natureza_juridica", "natureza_juridica_descricao",
            "situacao_cadastral_descricao", "uf", "municipio_descricao"])
        print(f"  parquet de CNPJ: {len(receita):,} estabelecimentos de enfermagem "
              "(Brasil)")
        if uf:
            receita = receita[receita["uf"] == uf]
            print(f"  recorte da UF {uf}: {len(receita):,}")

        ligado = cnes.liga_com_receita(pj, receita)
        resumo_ligacao = cnes.resumo_da_ligacao(ligado)
        print()
        print(f"  estabelecimentos PJ no CNES (enfermagem):  "
              f"{resumo_ligacao['cnes_pj']:>7,}")
        print(f"  estabelecimentos na Receita (CNAE 8650-0/01):"
              f"{resumo_ligacao['receita']:>8,}")
        print(f"  casaram pelo CNPJ de 14 dígitos:           "
              f"{resumo_ligacao['casados']:>7,}"
              f"   ({resumo_ligacao['pct_cnes_casado']}% do CNES, "
              f"{resumo_ligacao['pct_receita_casado']}% da Receita)")
        print(f"  só no CNES (sem CNAE de enfermagem):       "
              f"{resumo_ligacao['so_no_cnes']:>7,}")
        print(f"  só na Receita (sem vínculo no CNES):       "
              f"{resumo_ligacao['so_na_receita']:>7,}")
        print(f"  vínculos de enfermagem nos que casaram:    "
              f"{resumo_ligacao['vinculos_casados']:>7,}")

        subtitulo("Natureza jurídica (na Receita) dos que casaram")
        natureza = cnes.natureza_dos_casados(ligado)
        imprime(natureza)
        scp = natureza[natureza["e_scp"]] if not natureza.empty else natureza
        if not scp.empty:
            print(f"\n  >>> SCP (código 2127): "
                  f"{int(scp['estabelecimentos'].sum()):,} estabelecimento(s) com "
                  f"{int(scp['vinculos'].sum()):,} vínculo(s) de enfermagem.")
            print("      Ou seja: há SCP com profissional de enfermagem")
            print("      efetivamente cadastrado no CNES. Isso torna a hipótese")
            print("      de contratação via PJ verificável — mas ainda não")
            print("      verificada: continua faltando o dado de contrato.")
        else:
            print("\n  Nenhuma SCP entre os que casaram neste recorte.")

        if "situacao_cadastral_descricao" in ligado.columns:
            subtitulo("Só na Receita, por situação cadastral")
            so_receita = ligado[ligado["_merge"] == "right_only"]
            if not so_receita.empty:
                contagem = so_receita["situacao_cadastral_descricao"].value_counts()
                imprime(contagem.rename_axis("situacao").reset_index(name="estabelecimentos"))
                ativos_fora = int((so_receita["situacao_cadastral_descricao"]
                                   == "ATIVA").sum())
                plural = "s" if ativos_fora != 1 else ""
                print(f"\n  >>> {ativos_fora:,} estabelecimento{plural} ATIVO{plural} "
                      "com CNAE de")
                print("      enfermagem na Receita NÃO têm nenhum vínculo de")
                print("      enfermagem no CNES. Pode ser empresa sem atividade")
                print("      assistencial, consultoria, ou CNPJ que existe sem")
                print("      serviço de saúde registrado — é a pergunta mais")
                print("      interessante que este cruzamento abre.")

        print("\n  Nenhum CNPJ individual foi impresso em nenhuma linha acima.")

    titulo("O que isto responde — e o que não responde")
    print("  Responde: quantos vínculos cada profissional tem, qual a jornada")
    print("  declarada, em que estabelecimento e município, e se o vínculo é")
    print("  direto, autônomo ou intermediado.")
    print()
    print("  Responde também, ao contrário do que eu disse antes: a natureza")
    print("  jurídica do estabelecimento (NAT_JUR) e o CNPJ dele (CPF_CNPJ com")
    print("  PF_PJ), o que permite ligar CNES e Receita direto.")
    print()
    print("  Não responde: o CONTRATO. Saber que um profissional tem vínculo")
    print("  numa SCP não diz se ele é sócio, prestador ou empregado. A família")
    print("  de VINCULAC chega perto, mas é autodeclaração do estabelecimento.")
    print("  Para fechar a pergunta da pejotização falta RAIS, CAGED ou eSocial.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
