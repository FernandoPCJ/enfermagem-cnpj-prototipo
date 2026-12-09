"""Testes da leitura do COFEN, da normalização de nomes e do casamento."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import cofen


# --------------------------------------------------------------------------
# Normalização
# --------------------------------------------------------------------------


class TestNormalizaNome:
    @pytest.mark.parametrize("entrada,esperado", [
        ("Fortaleza", "FORTALEZA"),
        ("SÃO PAULO", "SAO PAULO"),
        ("Belém", "BELEM"),
        ("Açu", "ACU"),
        ("Muquém do São Francisco", "MUQUEM DO SAO FRANCISCO"),
        ("Brazópolis", "BRAZOPOLIS"),
        ("Atílio Vivácqua", "ATILIO VIVACQUA"),
    ])
    def test_acentos_e_maiusculas(self, entrada, esperado):
        assert cofen.normaliza_nome_municipio(entrada) == esperado

    def test_hifen_vira_espaco(self):
        """"BIRITIBA-MIRIM" e "BIRITIBA MIRIM" têm de casar."""
        assert cofen.normaliza_nome_municipio("Biritiba-Mirim") == "BIRITIBA MIRIM"
        assert cofen.normaliza_nome_municipio("Biritiba Mirim") == "BIRITIBA MIRIM"
        assert cofen.normaliza_nome_municipio("Pindaré-Mirim") == \
            cofen.normaliza_nome_municipio("Pindare Mirim")

    def test_apostrofo_e_removido_nao_vira_espaco(self):
        """A Receita escreve "SANT'ANA DO LIVRAMENTO" como "SANTANA...".

        Se o apóstrofo virasse espaço, daria "SANT ANA" e o município não
        casaria. Este é o caso que motivou a regra.
        """
        assert cofen.normaliza_nome_municipio("Sant'Ana do Livramento") == \
            "SANTANA DO LIVRAMENTO"
        assert cofen.normaliza_nome_municipio("SANT'ANA DO LIVRAMENTO") == \
            cofen.normaliza_nome_municipio("SANTANA DO LIVRAMENTO")

    def test_apostrofo_tipografico_tambem(self):
        assert cofen.normaliza_nome_municipio("Sant’Ana") == "SANTANA"

    def test_olho_d_agua(self):
        """Hífen vira espaço e apóstrofo desaparece, nesta ordem.

        "OLHO-D'ÁGUA" chega a "OLHO DAGUA". O importante é que os dois lados
        convirjam: conferido nos dados reais, o COFEN escreve "OLHO D'ÁGUA
        DAS FLORES" e a Receita "OLHO D'AGUA DAS FLORES", e ambos chegam a
        "OLHO DAGUA DAS FLORES".
        """
        assert cofen.normaliza_nome_municipio("Olho-d'Água do Borges") == \
            "OLHO DAGUA DO BORGES"
        assert cofen.normaliza_nome_municipio("OLHO D'AGUA DO BORGES") == \
            cofen.normaliza_nome_municipio("Olho-d'Água do Borges")

    @pytest.mark.parametrize("cofen_nome,receita_nome", [
        ("OLHO D'ÁGUA DAS FLORES", "OLHO D'AGUA DAS FLORES"),
        ("TANQUE D'ARCA", "TANQUE D'ARCA"),
        ("XIQUE-XIQUE", "XIQUE-XIQUE"),
        ("DIAS D'ÁVILA", "DIAS D'AVILA"),
        ("APICUM-AÇU", "APICUM-ACU"),
        ("CONCEIÇÃO DO LAGO-AÇU", "CONCEICAO DO LAGO-ACU"),
        ("PINDARÉ-MIRIM", "PINDARE MIRIM"),
        ("MIRASSOL D'OESTE", "MIRASSOL D'OESTE"),
        ("SÃO JOÃO D'ALIANÇA", "SAO JOAO D'ALIANCA"),
    ])
    def test_pares_reais_convergem(self, cofen_nome, receita_nome):
        """Grafias que existem de verdade nas duas bases, lado a lado."""
        assert cofen.normaliza_nome_municipio(cofen_nome) == \
            cofen.normaliza_nome_municipio(receita_nome)

    def test_pontuacao_e_espacos(self):
        assert cofen.normaliza_nome_municipio("  São   João  ") == "SAO JOAO"
        assert cofen.normaliza_nome_municipio("Mogi/Mirim") == "MOGI MIRIM"
        assert cofen.normaliza_nome_municipio("Bom Jesus.") == "BOM JESUS"

    def test_numeros_sobrevivem(self):
        assert cofen.normaliza_nome_municipio("Pau D'Arco 2") == "PAU DARCO 2"
        assert cofen.normaliza_nome_municipio("Embu 3") == "EMBU 3"

    @pytest.mark.parametrize("entrada", ["", "   ", None, float("nan")])
    def test_vazio(self, entrada):
        assert cofen.normaliza_nome_municipio(entrada) == ""


class TestApelidos:
    def test_apelido_e_aplicado(self):
        # Receita: ASSU; COFEN: AÇU
        assert cofen.chave_municipio("RN", "Açu") == ("RN", "ASSU")

    def test_apelido_e_por_uf(self):
        """O mesmo nome em outra UF não é afetado."""
        assert cofen.aplica_apelido("SP", "ACU") == "ACU"
        assert cofen.aplica_apelido("RN", "ACU") == "ASSU"

    @pytest.mark.parametrize("uf,cofen_nome,receita", [
        ("RN", "Açu", "ASSU"),
        ("PA", "Santa Izabel do Pará", "SANTA ISABEL DO PARA"),
        ("RJ", "Paraty", "PARATI"),
        ("MG", "Brazópolis", "BRASOPOLIS"),
        ("SE", "Gracho Cardoso", "GRACCHO CARDOSO"),
        ("SC", "Balneário Piçarras", "BALNEARIO DE PICARRAS"),
        ("PA", "Eldorado do Carajás", "ELDORADO DOS CARAJAS"),
        ("BA", "Muquém do São Francisco", "MUQUEM DE SAO FRANCISCO"),
        ("RN", "Januário Cicco", "BOA SAUDE"),
        ("TO", "São Valério", "SAO VALERIO DA NATIVIDADE"),
    ])
    def test_os_dez_casos_reais(self, uf, cofen_nome, receita):
        """Divergências encontradas no casamento sobre os dados reais."""
        assert cofen.chave_municipio(uf, cofen_nome)[1] == receita
        # e o lado da Receita chega ao mesmo lugar
        assert cofen.chave_municipio(uf, receita)[1] == receita

    def test_sem_par_conhecido_e_documentado(self):
        assert ("MT", "BOA ESPERANCA DO NORTE") in cofen.SEM_PAR_NO_COFEN

    def test_nome_sem_apelido_passa_direto(self):
        assert cofen.chave_municipio("CE", "Fortaleza") == ("CE", "FORTALEZA")


# --------------------------------------------------------------------------
# Leitura dos arquivos
# --------------------------------------------------------------------------


def escreve_json(caminho: Path, conteudo: dict) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8") as fh:
        json.dump(conteudo, fh, ensure_ascii=False)
    return caminho


def totalizadores(total, enf, tec, outros, nao_loc=0, aux=0, demais=0):
    return {
        "total_profissionais": total, "enfermeiros": enf, "tecnicos": tec,
        "outros": outros, "nao_localizados": nao_loc, "auxiliares": aux,
        "demais_categorias": demais,
        "detalhamento_categorias": [
            {"categoria": "ENFERMEIRO", "quantidade": enf},
            {"categoria": "TÉCNICO DE ENFERMAGEM", "quantidade": tec},
        ],
    }


@pytest.fixture
def arquivos_cofen(tmp_path: Path) -> tuple[Path, Path]:
    """Dois JSON no formato real, pequenos.

    Reproduz o que os arquivos de verdade mostram: o nacional é maior que a
    soma das UFs (por causa dos sem UF), e as categorias somam mais que o
    total (inscrição dupla).
    """
    estados = {
        "fonte": "COFEN - Power BI (coleta automatizada experimental)",
        "cobertura_nacional": "completa_27_ufs",
        "coletado_em_utc": "20261208T113516Z",
        "estados": {
            "CE": {
                "uf": "CE", "fonte": "COFEN", "consultado_em": "2026-12-08T11:36:30Z",
                "data_referencia": None,
                "totalizadores": totalizadores(1000, 400, 700, 150, 0, 140, 10),
                "municipios": [
                    {"municipio": "FORTALEZA", "total_profissionais": 800,
                     "enfermeiros": 320, "tecnicos": 560, "outros": 120, "uf": "CE"},
                    {"municipio": "ITAPAJÉ", "total_profissionais": 200,
                     "enfermeiros": 80, "tecnicos": 140, "outros": 30, "uf": "CE"},
                ],
                "quantidade_municipios": 2,
                "indicadores": {
                    "categorias": [], "sexo": [], "faixa_etaria": [],
                    "estado_civil": [], "estrangeiros": {"total_profissionais": 0},
                    "profissionais_por_10_mil": {"valor": 115.3},
                },
            },
            "RN": {
                "uf": "RN", "fonte": "COFEN", "consultado_em": "2026-12-08T11:37:00Z",
                "data_referencia": None,
                "totalizadores": totalizadores(300, 120, 200, 40, 0, 38, 2),
                "municipios": [
                    {"municipio": "AÇU", "total_profissionais": 300,
                     "enfermeiros": 120, "tecnicos": 200, "outros": 40, "uf": "RN"},
                ],
                "quantidade_municipios": 1,
                "indicadores": {
                    "categorias": [], "sexo": [], "faixa_etaria": [],
                    "estado_civil": [], "estrangeiros": {"total_profissionais": 0},
                    "profissionais_por_10_mil": {"valor": 90.0},
                },
            },
        },
    }
    nacional = {
        "fonte": "COFEN - Power BI (coleta automatizada experimental)",
        "cobertura_nacional": "completa_27_ufs",
        "coletado_em_utc": "20261208T113516Z",
        "brasil": {
            "uf": "BR", "fonte": "COFEN", "consultado_em": "2026-12-08T11:40:00Z",
            "data_referencia": None,
            # 1000 + 300 = 1300 nas UFs; 1500 no país; 200 sem UF
            "totalizadores": totalizadores(1500, 600, 1000, 220, 200, 200, 20),
            "municipios": [
                {"municipio": "FORTALEZA", "total_profissionais": 800,
                 "enfermeiros": 320, "tecnicos": 560, "outros": 120, "uf": "BR"},
            ],
            "quantidade_municipios": 1,
            "indicadores": {
                "categorias": [],
                "estrangeiros": {"total_profissionais": 7},
                "profissionais_por_10_mil": {"valor": 125.6},
            },
        },
    }
    return (escreve_json(tmp_path / "coren.json", estados),
            escreve_json(tmp_path / "coren_nacional.json", nacional))


class TestLeituraEstados:
    def test_uma_linha_por_uf(self, arquivos_cofen):
        df_uf, _mun = cofen.le_estados(arquivos_cofen[0])
        assert list(df_uf["uf"]) == ["CE", "RN"]
        assert int(df_uf.set_index("uf").loc["CE", "total_profissionais"]) == 1000

    def test_totalizadores_completos(self, arquivos_cofen):
        df_uf, _ = cofen.le_estados(arquivos_cofen[0])
        ce = df_uf.set_index("uf").loc["CE"]
        for coluna in cofen.COLUNAS_TOTALIZADORES:
            assert coluna in df_uf.columns
        assert int(ce["auxiliares"]) == 140
        assert int(ce["demais_categorias"]) == 10
        assert ce["profissionais_por_10_mil"] == pytest.approx(115.3)

    def test_municipios_com_os_campos_reais(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        assert set(mun.columns) >= {
            "uf", "municipio_cofen", "municipio_normalizado",
            "total_profissionais", "enfermeiros", "tecnicos", "outros"}
        # o município NÃO traz auxiliares: só UF e país trazem
        assert "auxiliares" not in mun.columns

    def test_municipio_ja_vem_normalizado_com_apelido(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        por_nome = mun.set_index("municipio_cofen")
        assert por_nome.loc["AÇU", "municipio_normalizado"] == "ASSU"
        assert por_nome.loc["FORTALEZA", "municipio_normalizado"] == "FORTALEZA"

    def test_total_de_municipios(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        assert len(mun) == 3


class TestLeituraNacional:
    def test_total_vem_do_arquivo_nacional(self, arquivos_cofen):
        """O ponto central: nacional não é soma de UFs."""
        df_uf, _mun = cofen.le_estados(arquivos_cofen[0])
        nacional = cofen.le_nacional(arquivos_cofen[1])
        assert cofen.soma_das_ufs(df_uf) == 1300
        assert nacional["totalizadores"]["total_profissionais"] == 1500
        assert nacional["totalizadores"]["total_profissionais"] != cofen.soma_das_ufs(df_uf)

    def test_a_diferenca_sao_os_sem_uf(self, arquivos_cofen):
        df_uf, _ = cofen.le_estados(arquivos_cofen[0])
        nacional = cofen.le_nacional(arquivos_cofen[1])
        diferenca = (nacional["totalizadores"]["total_profissionais"]
                     - cofen.soma_das_ufs(df_uf))
        assert diferenca == nacional["totalizadores"]["nao_localizados"] == 200

    def test_campos_do_nacional(self, arquivos_cofen):
        nacional = cofen.le_nacional(arquivos_cofen[1])
        assert nacional["totalizadores"]["enfermeiros"] == 600
        assert nacional["totalizadores"]["auxiliares"] == 200
        assert nacional["estrangeiros_total"] == 7
        assert nacional["profissionais_por_10_mil"] == pytest.approx(125.6)
        assert "mais de uma inscrição" in nacional["observacao_categorias"]

    def test_categorias_somam_mais_que_o_total(self, arquivos_cofen):
        """Fato dos dados reais, reproduzido na fixture."""
        t = cofen.le_nacional(arquivos_cofen[1])["totalizadores"]
        soma = t["enfermeiros"] + t["tecnicos"] + t["outros"]
        assert soma > t["total_profissionais"]


# --------------------------------------------------------------------------
# Casamento
# --------------------------------------------------------------------------


@pytest.fixture
def receita() -> pd.DataFrame:
    """Lado da Receita: Fortaleza, Assu (grafia diferente) e um extra."""
    return pd.DataFrame({
        "uf": ["CE", "CE", "CE", "RN", "RN", "SP"],
        "municipio_descricao": ["FORTALEZA", "FORTALEZA", "ITAPAJE",
                                "ASSU", "ASSU", "CAMPINAS"],
    })


class TestCasamento:
    def test_chaves_da_receita_agrupa_e_conta(self, receita):
        chaves = cofen.chaves_da_receita(receita)
        por_chave = chaves.set_index(["uf", "municipio_normalizado"])
        assert int(por_chave.loc[("CE", "FORTALEZA"), "estabelecimentos"]) == 2
        assert int(por_chave.loc[("RN", "ASSU"), "estabelecimentos"]) == 2

    def test_relatorio_casa_pelo_apelido(self, arquivos_cofen, receita):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(receita))
        # AÇU (COFEN) casou com ASSU (Receita)
        assert ("RN", "ASSU") not in set(
            zip(rel["so_na_receita"]["uf"], rel["so_na_receita"]["municipio_normalizado"]))
        assert rel["municipios_casados"] == 3

    def test_relatorio_separa_os_dois_lados(self, arquivos_cofen, receita):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(receita))
        # CAMPINAS/SP está na Receita e não no COFEN desta fixture
        assert list(rel["so_na_receita"]["municipio_receita"]) == ["CAMPINAS"]
        assert rel["falhas_de_grafia"] == 1

    def test_municipio_do_cofen_sem_estabelecimento(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        so_fortaleza = pd.DataFrame({"uf": ["CE"], "municipio_descricao": ["FORTALEZA"]})
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(so_fortaleza))
        assert rel["municipios_sem_estabelecimento"] == 2
        assert rel["profissionais_sem_estabelecimento"] == 500  # ITAPAJÉ 200 + AÇU 300
        assert rel["falhas_de_grafia"] == 0

    def test_percentuais(self, arquivos_cofen, receita):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(receita))
        assert rel["profissionais_total"] == 1300
        assert rel["profissionais_casados"] == 1300
        assert rel["pct_profissionais_casados"] == 100.0
        assert rel["estabelecimentos_total"] == 6
        assert rel["estabelecimentos_casados"] == 5
        assert rel["pct_estabelecimentos_casados"] == pytest.approx(83.33, abs=0.01)

    def test_listas_ordenadas_por_tamanho(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        vazio = pd.DataFrame({"uf": [], "municipio_descricao": []}, dtype="object")
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(vazio))
        valores = list(rel["so_no_cofen"]["total_profissionais"])
        assert valores == sorted(valores, reverse=True)

    def test_sem_par_conhecido_sai_das_falhas(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        novo = pd.DataFrame({"uf": ["MT"],
                             "municipio_descricao": ["BOA ESPERANCA DO NORTE"]})
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(novo))
        assert rel["sem_par_conhecido"] == 1
        assert rel["falhas_de_grafia"] == 0

    def test_formata_relatorio(self, arquivos_cofen, receita):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(receita))
        texto = cofen.formata_relatorio(rel)
        assert "CASAMENTO DE MUNICÍPIOS" in texto
        assert "QUALIDADE DO CASAMENTO" in texto
        assert "CAMPINAS" in texto

    def test_formata_relatorio_sem_falhas(self, arquivos_cofen):
        _uf, mun = cofen.le_estados(arquivos_cofen[0])
        so_fortaleza = pd.DataFrame({"uf": ["CE"], "municipio_descricao": ["FORTALEZA"]})
        rel = cofen.relatorio_casamento(mun, cofen.chaves_da_receita(so_fortaleza))
        assert "nenhuma divergência de grafia pendente" in cofen.formata_relatorio(rel)


# --------------------------------------------------------------------------
# por_mil
# --------------------------------------------------------------------------


class TestPorMil:
    def test_calculo(self):
        assert cofen.por_mil(50, 1000) == 50.0
        assert cofen.por_mil(1, 1000) == 1.0
        assert cofen.por_mil(3, 2000) == 1.5

    def test_divisao_por_zero_devolve_none(self):
        """Infinito num ranking estraga o ranking inteiro."""
        assert cofen.por_mil(10, 0) is None
        assert cofen.por_mil(0, 0) is None
        assert cofen.por_mil(10, -5) is None

    def test_nulos(self):
        assert cofen.por_mil(None, 100) is None
        assert cofen.por_mil(10, None) is None
        assert cofen.por_mil(float("nan"), 100) is None
        assert cofen.por_mil(10, float("nan")) is None

    def test_zero_no_numerador_e_zero(self):
        assert cofen.por_mil(0, 1000) == 0.0


# --------------------------------------------------------------------------
# Publicação
# --------------------------------------------------------------------------


class TestPublicacao:
    def test_caminhos(self, tmp_path):
        assert cofen.pasta_publicacao_cofen("2026-12-08", tmp_path).name == "cofen_2026-12-08"
        assert cofen.caminho_municipios("2026-12-08", tmp_path).name == \
            "profissionais_municipio.parquet"
        assert cofen.caminho_ufs("2026-12-08", tmp_path).name == \
            "profissionais_uf.parquet"
        assert cofen.caminho_nacional("2026-12-08", tmp_path).name == "nacional.json"

    def test_escreve_e_le(self, arquivos_cofen, tmp_path):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        df_uf, mun = cofen.le_estados(arquivos_cofen[0])
        nacional = cofen.le_nacional(arquivos_cofen[1])
        raiz = tmp_path / "publicado"
        caminhos = cofen.escreve_publicacao_cofen(df_uf, mun, nacional,
                                                  "2026-12-08", raiz)
        assert all(c.exists() for c in caminhos.values())
        lido_uf, lido_mun, lido_nac = cofen.le_publicacao_cofen("2026-12-08", raiz)
        assert len(lido_uf) == 2 and len(lido_mun) == 3
        assert lido_nac["totalizadores"]["total_profissionais"] == 1500
        assert lido_nac["soma_das_ufs"] == 1300
        assert lido_nac["data_coleta"] == "2026-12-08"

    def test_datas_disponiveis(self, arquivos_cofen, tmp_path):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        df_uf, mun = cofen.le_estados(arquivos_cofen[0])
        nacional = cofen.le_nacional(arquivos_cofen[1])
        raiz = tmp_path / "publicado"
        assert cofen.datas_disponiveis(raiz) == []
        cofen.escreve_publicacao_cofen(df_uf, mun, nacional, "2026-12-08", raiz)
        cofen.escreve_publicacao_cofen(df_uf, mun, nacional, "2026-11-01", raiz)
        assert cofen.datas_disponiveis(raiz) == ["2026-12-08", "2026-11-01"]

    def test_pasta_incompleta_e_ignorada(self, tmp_path):
        raiz = tmp_path / "publicado"
        (raiz / "cofen_2026-01-01").mkdir(parents=True)
        assert cofen.datas_disponiveis(raiz) == []


class TestApelidosDoCnes:
    """Os 10 apelidos de grafia do CNES, conferidos contra o pacote real."""

    CASOS = [
        ("CE", "Itapagé", "Itapajé"),
        ("PE", "Belém de São Francisco", "Belém do São Francisco"),
        ("MT", "Poxoreo", "Poxoréu"),
        ("SP", "São Luis do Paraitinga", "São Luiz do Paraitinga"),
        ("MG", "São Thomé das Letras", "São Tomé das Letras"),
        ("RN", "Augusto Severo", "Campo Grande"),
        ("SP", "Florínia", "Florínea"),
        ("TO", "Fortaleza do Tabocão", "Tabocão"),
        ("MG", "Dona Eusébia", "Dona Euzébia"),
        ("SE", "Amparo de São Francisco", "Amparo do São Francisco"),
    ]

    @pytest.mark.parametrize("uf,nome_cnes,nome_cofen", CASOS)
    def test_as_duas_grafias_dao_a_mesma_chave(self, uf, nome_cnes, nome_cofen):
        assert cofen.chave_municipio(uf, nome_cnes) == cofen.chave_municipio(uf, nome_cofen)

    def test_nenhum_apelido_novo_quebra_os_antigos(self):
        """Os apelidos que já casavam COFEN e Receita continuam valendo."""
        antigos = [("RN", "Açu", "Assu"), ("RJ", "Paraty", "Parati"),
                   ("MG", "Brazópolis", "Brasópolis"),
                   ("PA", "Santa Izabel do Pará", "Santa Isabel do Pará"),
                   ("SE", "Gracho Cardoso", "Graccho Cardoso"),
                   ("SC", "Balneário Piçarras", "Balneário de Piçarras"),
                   ("PA", "Eldorado do Carajás", "Eldorado dos Carajás"),
                   ("BA", "Muquém do São Francisco",
                    "Muquém de São Francisco"),
                   ("RN", "Januário Cicco", "Boa Saúde"),
                   ("TO", "São Valério", "São Valério da Natividade")]
        for uf, a, b in antigos:
            assert cofen.chave_municipio(uf, a) == cofen.chave_municipio(uf, b), f"{uf} {a}"

    def test_apelido_e_por_uf(self):
        """Campo Grande/MS não é afetado pelo apelido de Augusto Severo/RN."""
        assert cofen.chave_municipio("MS", "Campo Grande") == ("MS", "CAMPO GRANDE")
        assert cofen.chave_municipio("RN", "Augusto Severo") == ("RN", "CAMPO GRANDE")
        assert cofen.chave_municipio("MS", "Augusto Severo") == ("MS",
                                                           "AUGUSTO SEVERO")

    def test_apelido_e_idempotente(self):
        """Aplicar no destino não muda nada."""
        for uf, _, destino in self.CASOS:
            uma = cofen.chave_municipio(uf, destino)
            assert cofen.chave_municipio(uf, uma[1]) == uma, f"{uf} {destino}"

    def test_nenhum_destino_e_origem_de_outro(self):
        """Dois apelidos em cadeia dariam resultado dependente de ordem."""
        origens = set(cofen.APELIDOS_MUNICIPIO)
        for (uf, _), destino in cofen.APELIDOS_MUNICIPIO.items():
            assert (uf, destino) not in origens, f"{uf} {destino} é cadeia"


class TestColetaParaAAbaDoCnes:
    """A resolução da coleta, fora do app para poder ser testada.

    O bug: os dois testes de independência da aba passavam a fixture sem
    nenhum `publicado/cofen_<data>/`, então não testavam nada — a comparação
    não aparecia porque não havia COFEN publicado, e eu li isso como falha
    de independência.
    """

    @pytest.fixture
    def publicado(self, tmp_path):
        pytest.importorskip("pyarrow", reason="o parquet exige pyarrow")
        raiz = tmp_path / "publicado"
        ufs = pd.DataFrame({"uf": ["PE", "CE"],
                            "total_profissionais": [90_000, 80_000]})
        municipios = pd.DataFrame({
            "uf": ["PE"], "municipio_cofen": ["Caruaru"],
            "municipio_normalizado": ["CARUARU"],
            "total_profissionais": [3_000]})
        for data in ("2026-10-01", "2026-12-08"):
            cofen.escreve_publicacao_cofen(
                ufs, municipios, {"total_profissionais": 200_000}, data, raiz)
        return raiz

    def test_lista_as_coletas_com_uf(self, publicado):
        assert cofen.datas_com_ufs(publicado) == ["2026-12-08", "2026-10-01"]

    def test_mais_recente_por_padrao(self, publicado):
        assert cofen.coleta_mais_recente_com_ufs(raiz=publicado) == "2026-12-08"

    def test_respeita_a_preferida_quando_existe(self, publicado):
        assert cofen.coleta_mais_recente_com_ufs(
            "2026-10-01", publicado) == "2026-10-01"

    def test_ignora_preferida_inexistente(self, publicado):
        assert cofen.coleta_mais_recente_com_ufs(
            "1999-01-01", publicado) == "2026-12-08"

    def test_sem_nada_publicado(self, tmp_path):
        assert cofen.datas_com_ufs(tmp_path / "nao_existe") == []
        assert cofen.coleta_mais_recente_com_ufs(
            raiz=tmp_path / "nao_existe") is None

    def test_coleta_sem_municipios_ainda_serve(self, publicado):
        """O caso que o teste de independência usa.

        `datas_disponiveis` exige a publicação completa; `datas_com_ufs` não,
        porque a aba do CNES só lê o total por UF.
        """
        cofen.caminho_municipios("2026-12-08", publicado).unlink()
        assert "2026-12-08" not in cofen.datas_disponiveis(publicado)
        assert "2026-12-08" in cofen.datas_com_ufs(publicado)
        assert cofen.coleta_mais_recente_com_ufs(raiz=publicado) == "2026-12-08"

    def test_coleta_sem_o_arquivo_de_uf_nao_serve(self, publicado):
        cofen.caminho_ufs("2026-12-08", publicado).unlink()
        assert cofen.datas_com_ufs(publicado) == ["2026-10-01"]

    def test_le_ufs_traz_o_total(self, publicado):
        ufs = cofen.le_ufs("2026-12-08", publicado)
        assert int(ufs["total_profissionais"].sum()) == 170_000
        assert "municipio_cofen" not in ufs.columns
