"""
O script que gera os agregados da RAIS (scripts/rais_enfermagem.py).

Os 13 CSVs de publicado/rais/2025 vieram dele, rodando sobre microdados que
não estão no repositório. Estes testes rodam o script sobre um arquivo
sintético pequeno, para fixar o contrato que importa: quem entra no recorte,
quem é excluído, o que só vale para ativos em 31/12, a supressão de recortes
pequenos e a ausência de coluna identificadora na saída.

Sobre o cabeçalho
-----------------
`CABECALHO` é a primeira linha real do `RAIS_VINC_PUB_NI.COMT` de 2025: as 62
colunas, na ordem do arquivo. Vale notar que o
`RAIS_vinculos_layout2023a2025.xlsx` documenta os nomes numa grafia diferente
("CBO Ocupação 2002" no dicionário, "CBO 2002 Ocupação - Código" no arquivo),
então é o cabeçalho que manda, não o dicionário.

Os valores seguem o formato do arquivo: decimal com ponto, códigos de
"ignorado" como 999, 9999 ou 999999, e aspas só em alguns campos.

O separador é detectado no cabeçalho (vírgula nos arquivos de 2025, ponto e
vírgula no que o layout documenta) — há teste para os dois.
"""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / "scripts" / "rais_enfermagem.py"


@pytest.fixture(scope="module")
def rais():
    """Carrega o script como módulo, sem executar o main()."""
    if not SCRIPT.is_file():
        pytest.skip("scripts/rais_enfermagem.py não está no repositório")
    spec = importlib.util.spec_from_file_location("rais_enfermagem", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


# --------------------------------------------------------------------------
# Cabeçalho sintético
# --------------------------------------------------------------------------

# 62 colunas: as 19 que o script procura, no meio de preenchimento que imita
# o arquivo real (remuneração mês a mês, faixas, CNAE...).
CABECALHO = [
    "Bairros SP - Código",
    "Bairros Fortaleza - Código",
    "Bairros RJ - Código",
    "Causa Afastamento 1 - Código",
    "Causa Afastamento 2 - Código",
    "Causa Afastamento 3 - Código",
    "Motivo Desligamento - Código",
    "CBO 2002 Ocupação - Código",
    "CNAE 2.0 Classe - Código",
    "CNAE 95 Classe - Código",
    "Distritos SP - Código",
    "Ind Vínculo Ativo 31/12 - Código",
    "Faixa Etária - Código",
    "Faixa Rem Média (SM) - Código",
    "Faixa Hora Contrat - Código",
    "Faixa Rem Dez (SM) - Código",
    "Faixa Tempo Emprego - Código",
    "Escolaridade Após 2005 - Código",
    "Qtd Hora Contr",
    "Idade",
    "Ind CEI Vinculado - Código",
    "Ind Estabelecimento Participante SIMPLES - Código",
    "Mês Admissão - Código",
    "Mês Desligamento - Código",
    "Município Trab - Código",
    "Município - Código",
    "Nacionalidade - Código",
    "Natureza Jurídica - Código",
    "Ind Portador Defic - Código",
    "Qtd Dias Afastamento",
    "Raça Cor - Código",
    "Região Adm DF - Código",
    "Vl Rem Dezembro Nom",
    "Vl Rem Dezembro (SM)",
    "Vl Rem Média Nom",
    "Vl Rem Média (SM)",
    "CNAE 2.0 Subclasse - Codigo",
    "Sexo - Código",
    "Tamanho Estabelecimento - Código",
    "Tempo Emprego",
    "Tipo Admissão Trabalhador - Código",
    "Tipo Estabelecimento - Código",
    "Tipo Estabelecimento - Nome",
    "Tipo Deficiência - Código",
    "Tipo Vínculo - Código",
    "IBGE Subsetor - Código",
    "Vl Rem Janeiro SC",
    "Vl Rem Fevereiro SC",
    "Vl Rem Março SC",
    "Vl Rem Abril SC",
    "Vl Rem Maio SC",
    "Vl Rem Junho SC",
    "Vl Rem Julho SC",
    "Vl Rem Agosto SC",
    "Vl Rem Setembro SC",
    "Vl Rem Outubro SC",
    "Vl Rem Novembro SC",
    "Ano Chegada Brasil",
    "Ind Trabalho Intermitente - Código",
    "Ind Trabalho Parcial - Código",
    "Ind Vínculo Abandonado - Código",
    "Categoria Trabalhador - Código",
]

IX = {nome: i for i, nome in enumerate(CABECALHO)}

# Nome da coluna real para cada papel que o script procura.
COLUNA = {
    "cbo": "CBO 2002 Ocupação - Código",
    "ativo": "Ind Vínculo Ativo 31/12 - Código",
    "abandonado": "Ind Vínculo Abandonado - Código",
    "idade": "Idade",
    "sexo": "Sexo - Código",
    "raca": "Raça Cor - Código",
    "horas": "Qtd Hora Contr",
    "rem_dez": "Vl Rem Dezembro Nom",
    "rem_media": "Vl Rem Média Nom",
    "tipo_vinc": "Tipo Vínculo - Código",
    "nat_jur": "Natureza Jurídica - Código",
    "causa1": "Causa Afastamento 1 - Código",
    "dias_afast": "Qtd Dias Afastamento",
    "mun_trab": "Município Trab - Código",
    "mun": "Município - Código",
    "mes_deslig": "Mês Desligamento - Código",
    "intermitente": "Ind Trabalho Intermitente - Código",
    "parcial": "Ind Trabalho Parcial - Código",
}

# Preenchimento das colunas que o script não lê, nos códigos de "ignorado"
# que o arquivo real usa.
IGNORADO = {
    "Bairros SP - Código": "999997", "Bairros Fortaleza - Código": "999997",
    "Bairros RJ - Código": "999997", "Causa Afastamento 2 - Código": "999",
    "Causa Afastamento 3 - Código": "999", "Distritos SP - Código": "999997",
    "Região Adm DF - Código": "999997", "Nacionalidade - Código": "10",
    "Tipo Estabelecimento - Nome": "CAEPF",
}


def linha(cbo, *, ativo="1", abandonado="0", idade="35", sexo="2", raca="2",
          horas="40", rem_dez="5000.00", tipo_vinc="10", nat_jur="2011",
          causa1="99", dias="0", municipio="230440", mes_deslig="0",
          intermitente="0", parcial="0"):
    """Uma linha do arquivo, no formato real: decimal com ponto.

    Só o que o script lê é preenchido com valor significativo; o resto vai
    com o código de ignorado ou vazio, como no arquivo do MTE.
    """
    campos = ["0"] * len(CABECALHO)
    for coluna, valor in IGNORADO.items():
        campos[IX[coluna]] = valor
    valores = {
        "cbo": cbo, "ativo": ativo, "abandonado": abandonado, "idade": idade,
        "sexo": sexo, "raca": raca, "horas": horas, "rem_dez": rem_dez,
        "rem_media": rem_dez, "tipo_vinc": tipo_vinc, "nat_jur": nat_jur,
        "causa1": causa1, "dias_afast": dias, "mun_trab": municipio,
        "mun": municipio, "mes_deslig": mes_deslig,
        "intermitente": intermitente, "parcial": parcial,
    }
    for papel, valor in valores.items():
        campos[IX[COLUNA[papel]]] = valor
    return campos


def escreve_comt(pasta: Path, linhas, nome="RAIS_VINC_PUB_TESTE.COMT",
                 sep=",") -> Path:
    """Grava o arquivo como o script espera lê-lo: aspas e cp1252."""
    caminho = pasta / nome
    with caminho.open("w", newline="", encoding="cp1252") as fh:
        escritor = csv.writer(fh, delimiter=sep, quoting=csv.QUOTE_ALL)
        escritor.writerow(CABECALHO)
        escritor.writerows(linhas)
    return caminho


def roda(rais, pasta_saida: Path, linhas, sep=",") -> dict[str, list[dict]]:
    """Roda o script de ponta a ponta e devolve os CSVs lidos."""
    bruto = escreve_comt(pasta_saida, linhas, sep=sep)
    cont, soma, rem, idades, controle = rais.processar([str(bruto)], "7z-nao-usado")
    saida = pasta_saida / "agregados"
    rais.exportar(cont, soma, rem, idades, controle, str(saida))
    tabelas = {}
    for csv_gerado in sorted(saida.glob("*.csv")):
        with csv_gerado.open(encoding="utf-8-sig", newline="") as fh:
            tabelas[csv_gerado.name] = list(csv.DictReader(fh, delimiter=";"))
    return tabelas


# --------------------------------------------------------------------------
# O cabeçalho é encontrado
# --------------------------------------------------------------------------


class TestMapeamentoDeColunas:
    def test_o_script_acha_todas_as_colunas_que_declara(self, rais):
        indices = rais.mapear_colunas(CABECALHO)
        assert set(indices) == set(rais.COLUNAS), (
            "coluna declarada em COLUNAS que o mapeamento não resolveu")

    def test_cada_coluna_cai_no_indice_certo(self, rais):
        """Com o cabeçalho real: cada papel na coluna certa, sem colisão."""
        indices = rais.mapear_colunas(CABECALHO)
        for papel, coluna in COLUNA.items():
            assert indices[papel] == IX[coluna], (
                f"{papel} caiu em {CABECALHO[indices[papel]]!r}, "
                f"esperado {coluna!r}")

    def test_municipio_trab_nao_rouba_municipio(self, rais):
        """Os dois começam com "municipio"; os trechos têm de separá-los."""
        indices = rais.mapear_colunas(CABECALHO)
        assert indices["mun_trab"] != indices["mun"]
        assert CABECALHO[indices["mun_trab"]] == "Município Trab - Código"
        assert CABECALHO[indices["mun"]] == "Município - Código"

    def test_rem_nom_nao_casa_com_a_versao_em_salarios_minimos(self, rais):
        """"Vl Rem Dezembro Nom" x "Vl Rem Dezembro (SM)" — valores diferentes."""
        indices = rais.mapear_colunas(CABECALHO)
        assert CABECALHO[indices["rem_dez"]] == "Vl Rem Dezembro Nom"
        assert CABECALHO[indices["rem_media"]] == "Vl Rem Média Nom"

    def test_idade_nao_casa_com_faixa_etaria(self, rais):
        """`idade` é casada por igualdade justamente por causa deste vizinho."""
        indices = rais.mapear_colunas(CABECALHO)
        assert CABECALHO[indices["idade"]] == "Idade"

    def test_sao_62_colunas(self):
        assert len(CABECALHO) == 62


# --------------------------------------------------------------------------
# Filtro por CBO
# --------------------------------------------------------------------------


class TestFiltroPorCbo:
    ENFERMEIROS = ["223505", "223510", "223515", "223520", "223525", "223530",
                   "223535", "223540", "223545", "223550", "223555", "223560",
                   "223565"]

    @pytest.mark.parametrize("cbo", ENFERMEIROS)
    def test_enfermeiros(self, rais, cbo):
        assert rais.categoria(cbo) == "Enfermeiro"

    @pytest.mark.parametrize("cbo", ["322205", "322210", "322215", "322220",
                                     "322245"])
    def test_tecnicos(self, rais, cbo):
        assert rais.categoria(cbo) == "Tecnico de enfermagem"

    @pytest.mark.parametrize("cbo", ["322230", "322235", "322250"])
    def test_auxiliares(self, rais, cbo):
        assert rais.categoria(cbo) == "Auxiliar de enfermagem"

    @pytest.mark.parametrize("cbo", ["322240", "322260", "322299"])
    def test_outros_3222(self, rais, cbo):
        """Na família, sem categoria definida. Ficam fora dos gráficos."""
        assert rais.categoria(cbo) == "Outros 3222 (instrumentador etc.)"

    @pytest.mark.parametrize("cbo", ["322225", "322255"])
    def test_instrumentador_e_acs_sairam_de_outros_3222(self, rais, cbo):
        """Desde 23/12 são EXCLUÍDOS, não "Outros 3222".

        A regra única do cbo_enfermagem.py exclui os três que o cnes.py já
        excluía. Para a RAIS não muda número publicado: "Outros 3222" já
        ficava fora dos gráficos e do total da aba.
        """
        assert rais.categoria(cbo) is None

    @pytest.mark.parametrize("cbo", ["225125", "515105", "223605", "", "322"])
    def test_fora_do_recorte(self, rais, cbo):
        assert rais.categoria(cbo) is None

    def test_a_classificacao_pressupoe_cbo_de_6_digitos(self, rais):
        """`categoria` é por prefixo, então um código truncado vira categoria.

        Não é defeito: o CBO do arquivo tem sempre 6 dígitos. Fica registrado
        para ninguém reusar a função com código cortado.
        """
        assert rais.categoria("2235") == "Enfermeiro"
        assert rais.categoria("3222") == "Outros 3222 (instrumentador etc.)"

    def test_o_perfusionista_fica_fora_do_recorte(self, rais):
        """223570 = Perfusionista: fora, como no cnes.py.

        Até 21/12/2026 o script o contava como Enfermeiro, porque filtra pelo
        prefixo 2235, enquanto o cnes.py já o excluía. A regra agora é uma só
        nos dois lados: formação distinta da enfermagem.
        """
        assert rais.categoria("223570") is None

    def test_o_perfusionista_nao_vira_outros_3222(self, rais):
        """A exclusão vem antes de tudo: ele não cai na vala comum."""
        assert rais.categoria("223570") != "Outros 3222 (instrumentador etc.)"

    def test_a_justificativa_e_a_mesma_do_cnes(self, rais):
        """Mesma regra e mesma razão nos dois módulos."""
        motivo = rais.CBOS_EXCLUIDOS["223570"].lower()
        assert "perfusionista" in motivo
        assert "distinta da enfermagem" in motivo

    def test_o_perfusionista_nao_entra_em_nenhuma_tabela(self, rais, tmp_path):
        """De ponta a ponta: 223570 não aparece nem no controle."""
        tabelas = roda(rais, tmp_path, [
            linha("223505"),
            linha("223570"),
            linha("223570"),
        ])
        controle = {l["item"]: l["valor"] for l in tabelas["00_controle.csv"]}
        assert controle["ativos_31_12 - Enfermeiro"] == "1"
        uf = tabelas["01_vinculos_por_uf.csv"]
        assert len(uf) == 1 and uf[0]["vinculos_no_ano"] == "1"

    def test_so_a_familia_2235_inteira_e_enfermeiro(self, rais):
        """O prefixo é inclusivo de propósito: CBO novo da família entra."""
        assert rais.categoria("223599") == "Enfermeiro"


# --------------------------------------------------------------------------
# Exclusões e recortes
# --------------------------------------------------------------------------


class TestExclusaoDeAbandonado:
    def test_abandonado_nao_entra_em_nenhuma_tabela(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [
            linha("223505"),
            linha("223505", abandonado="1"),
            linha("223505", abandonado="1"),
        ])
        controle = {l["item"]: l["valor"] for l in tabelas["00_controle.csv"]}
        assert controle["ativos_31_12 - Enfermeiro"] == "1"
        assert controle["abandonados_excluidos - Enfermeiro"] == "2"

    def test_abandonado_nao_conta_como_vinculo_do_ano(self, rais, tmp_path):
        """A exclusão vem antes de `vinculos_ano`: ele sai de tudo."""
        tabelas = roda(rais, tmp_path, [
            linha("223505"),
            linha("223505", abandonado="1"),
        ])
        uf = tabelas["01_vinculos_por_uf.csv"][0]
        assert uf["vinculos_no_ano"] == "1"
        assert uf["ativos_31_12"] == "1"


class TestSoAtivosNasDistribuicoes:
    def test_inativo_fica_fora_das_distribuicoes(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [
            linha("223505", sexo="2"),
            linha("223505", sexo="1", ativo="0", mes_deslig="6"),
        ])
        sexos = {l["sexo"]: int(l["ativos_31_12"]) for l in tabelas["03_sexo.csv"]}
        assert sexos == {"Feminino": 1}, sexos
        assert "Masculino" not in sexos

    def test_inativo_conta_no_ano_e_como_desligado(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [
            linha("223505"),
            linha("223505", ativo="0", mes_deslig="6"),
        ])
        uf = tabelas["01_vinculos_por_uf.csv"][0]
        assert uf["vinculos_no_ano"] == "2"
        assert uf["ativos_31_12"] == "1"
        assert uf["desligados_no_ano"] == "1"

    def test_inativo_sem_mes_de_desligamento_nao_e_desligado(self, rais, tmp_path):
        """Inativo e sem mês de desligamento conta no ano, mas não como saída.

        Vai junto com um ativo porque as tabelas são montadas a partir das
        categorias que têm ativo: sem nenhum, a categoria some da saída
        inteira (ver o teste abaixo).
        """
        tabelas = roda(rais, tmp_path, [
            linha("223505"),
            linha("223505", ativo="0", mes_deslig="0"),
        ])
        uf = tabelas["01_vinculos_por_uf.csv"][0]
        assert uf["vinculos_no_ano"] == "2"
        assert uf["ativos_31_12"] == "1"
        assert uf["desligados_no_ano"] == "0"

    def test_categoria_sem_nenhum_ativo_some_da_saida(self, rais, tmp_path):
        """`cats` sai de quem tem ativo: categoria só com inativo não aparece.

        Importa para quem for rodar o script sobre um recorte pequeno e
        estranhar a categoria faltando — não é perda de dado, é a lista de
        categorias vindo dos ativos.
        """
        tabelas = roda(rais, tmp_path, [
            linha("223505", ativo="0", mes_deslig="6"),
        ])
        assert tabelas["01_vinculos_por_uf.csv"] == []
        assert tabelas["03_sexo.csv"] == []

    @pytest.mark.parametrize("arquivo", ["02_faixa_etaria.csv", "03_sexo.csv",
                                         "04_raca_cor.csv",
                                         "05_horas_contratadas.csv",
                                         "06_natureza_juridica.csv",
                                         "07_tipo_vinculo.csv",
                                         "08_afastamentos.csv"])
    def test_as_distribuicoes_so_somam_ativos(self, rais, tmp_path, arquivo):
        tabelas = roda(rais, tmp_path,
                       [linha("223505") for _ in range(3)]
                       + [linha("223505", ativo="0", mes_deslig="6")
                          for _ in range(7)])
        coluna = "vinculos" if arquivo == "08_afastamentos.csv" else "ativos_31_12"
        total = sum(int(l[coluna]) for l in tabelas[arquivo])
        assert total == 3, f"{arquivo}: somou {total}, esperado 3 ativos"


class TestSupressaoNaRemuneracao:
    def test_recorte_com_menos_de_30_nao_aparece(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [linha("223505") for _ in range(20)])
        assert tabelas["09_remuneracao_dezembro.csv"] == [], (
            "20 vínculos não deveriam publicar nenhum recorte")

    def test_com_30_o_recorte_aparece(self, rais, tmp_path):
        """O limite é `len(vals) < 30`, então 30 publica."""
        tabelas = roda(rais, tmp_path, [linha("223505") for _ in range(30)])
        recortes = {l["recorte"] for l in tabelas["09_remuneracao_dezembro.csv"]}
        assert "total" in recortes, recortes

    def test_com_29_o_recorte_nao_aparece(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [linha("223505") for _ in range(29)])
        assert tabelas["09_remuneracao_dezembro.csv"] == []

    def test_o_recorte_pequeno_some_e_o_grande_fica(self, rais, tmp_path):
        """Mesmo arquivo: 30 mulheres publicam, 5 homens não."""
        tabelas = roda(rais, tmp_path,
                       [linha("223505", sexo="2") for _ in range(30)]
                       + [linha("223505", sexo="1") for _ in range(5)])
        linhas = tabelas["09_remuneracao_dezembro.csv"]
        por_sexo = {l["grupo"] for l in linhas if l["recorte"] == "sexo"}
        assert "Feminino" in por_sexo
        assert "Masculino" not in por_sexo, por_sexo

    def test_remuneracao_zero_nao_entra(self, rais, tmp_path):
        """`if v and v > 0` — sem remuneração declarada não vira mediana."""
        tabelas = roda(rais, tmp_path,
                       [linha("223505", rem_dez="0,00") for _ in range(40)])
        assert tabelas["09_remuneracao_dezembro.csv"] == []


# --------------------------------------------------------------------------
# Nada de identificador na saída
# --------------------------------------------------------------------------


class TestSaidaSemDadoPessoal:
    PROIBIDAS = ("cpf", "pis", "nome", "cnpj", "cei", "nit", "ctps",
                 "identificacao", "radic", "municipio - codigo")

    def test_nenhum_csv_tem_coluna_identificadora(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [linha("223505") for _ in range(40)])
        assert tabelas, "o script não gerou CSV nenhum"
        for nome, linhas in tabelas.items():
            colunas = list(linhas[0]) if linhas else []
            for coluna in colunas:
                for proibida in self.PROIBIDAS:
                    assert proibida not in coluna.lower(), (
                        f"{nome}: coluna {coluna!r}")

    def test_os_treze_csvs_sao_gerados(self, rais, tmp_path):
        tabelas = roda(rais, tmp_path, [linha("223505") for _ in range(40)])
        assert len(tabelas) == 13, sorted(tabelas)

    def test_nenhum_valor_parece_identificador(self, rais, tmp_path):
        """11, 14 ou 15 dígitos seguidos = CPF, CNPJ ou PIS vazando."""
        import re

        padrao = re.compile(r"\b\d{11}\b|\b\d{14}\b|\b\d{15}\b")
        tabelas = roda(rais, tmp_path, [linha("223505") for _ in range(40)])
        for nome, linhas in tabelas.items():
            for registro in linhas:
                for chave, valor in registro.items():
                    assert not padrao.search(str(valor)), (
                        f"{nome}: {chave} parece identificador")

    def test_a_entrada_publica_nao_tem_identificador_direto(self):
        """O RAIS_VINC_PUB já vem sem nome, CPF e PIS.

        Não há o que vazar da entrada: o mais próximo de identificador no
        cabeçalho é o município e o tamanho do estabelecimento. A proteção
        que importa é a da saída, nos testes acima.
        """
        for proibida in ("nome trabalhador", "cpf", "pis", "nit", "ctps"):
            assert not any(proibida in c.lower() for c in CABECALHO), proibida


# --------------------------------------------------------------------------
# Separador
# --------------------------------------------------------------------------


class TestSeparador:
    """O layout do MTE diz ";"; os arquivos de 2025 vêm com ",".

    Em vez de fixar um, o script detecta na linha de cabeçalho — ela tem 61
    separadores e nenhum valor livre, então a contagem não engana.
    """

    def test_detecta_virgula(self, rais):
        assert rais.separador(",".join(CABECALHO)) == ","

    def test_detecta_ponto_e_virgula(self, rais):
        assert rais.separador(";".join(CABECALHO)) == ";"

    def test_detecta_no_cabecalho_real_com_aspas(self, rais):
        linha_cab = ",".join(f'"{c}"' for c in CABECALHO)
        assert rais.separador(linha_cab) == ","

    def test_nome_de_coluna_com_virgula_nao_confunde(self, rais):
        """Com ";" de separador, as vírgulas dentro dos nomes não ganham.

        "CNAE 2.0 Classe" e afins não têm vírgula, mas o teste protege contra
        um ano em que tenham.
        """
        colunas = ["Qtd Hora Contr", "Vl Rem Dezembro, Nom", "Idade"]
        assert rais.separador(";".join(colunas)) == ";"

    @pytest.mark.parametrize("sep", [",", ";"])
    def test_o_script_roda_com_os_dois(self, rais, tmp_path, sep):
        """O que importa: mesmo resultado com qualquer um dos dois."""
        tabelas = roda(rais, tmp_path, [
            linha("223505"),
            linha("223505"),
            linha("322205"),
        ], sep=sep)
        controle = {l["item"]: l["valor"] for l in tabelas["00_controle.csv"]}
        assert controle["ativos_31_12 - Enfermeiro"] == "2"
        assert controle["ativos_31_12 - Tecnico de enfermagem"] == "1"

    @pytest.mark.parametrize("sep", [",", ";"])
    def test_o_filtro_rapido_nao_descarta_enfermagem(self, rais, tmp_path, sep):
        """O filtro rápido usa o separador do arquivo.

        Com o separador errado ele descartaria TODA linha de enfermagem e o
        script sairia com zero, sem erro nenhum — a falha mais silenciosa
        possível.
        """
        tabelas = roda(rais, tmp_path,
                       [linha("223505") for _ in range(5)], sep=sep)
        controle = {l["item"]: l["valor"] for l in tabelas["00_controle.csv"]}
        assert controle["ativos_31_12 - Enfermeiro"] == "5", (
            f"separador {sep!r}: o filtro rápido comeu as linhas")

    @pytest.mark.parametrize("sep", [",", ";"])
    def test_os_dois_separadores_dao_os_mesmos_csvs(self, rais, tmp_path, sep):
        linhas = [linha("223505", sexo="2") for _ in range(30)]
        tabelas = roda(rais, tmp_path, linhas, sep=sep)
        assert len(tabelas) == 13
        sexos = {l["sexo"]: l["ativos_31_12"] for l in tabelas["03_sexo.csv"]}
        assert sexos == {"Feminino": "30"}

    def test_sem_aspas_tambem_funciona(self, rais, tmp_path):
        """O filtro rápido cobre campo citado e não citado."""
        caminho = tmp_path / "RAIS_SEM_ASPAS.COMT"
        with caminho.open("w", newline="", encoding="cp1252") as fh:
            escritor = csv.writer(fh, delimiter=",", quoting=csv.QUOTE_MINIMAL)
            escritor.writerow(CABECALHO)
            escritor.writerows([linha("223505") for _ in range(3)])
        cont, _, _, _, controle = rais.processar([str(caminho)], "7z-nao-usado")
        assert cont["ativos", "Enfermeiro", "CE"] == 3
