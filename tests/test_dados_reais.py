"""
Testes contra os arquivos REAIS de dados/ — fora da suíte padrão.

    python -m pytest -m dados_reais

Por que separados: eles abrem o TAB_CNES descompactado (1.009 arquivos) e os
parquets de verdade, que só existem na máquina que baixou tudo. Na suíte
padrão isso seria lento e falharia em qualquer clone novo do repositório.

Por que existem: validei o parser de .cnv à mão contra o pacote real e foi
assim que apareceram três defeitos que as fixtures pequenas não pegaram —
cabeçalho com "N" na frente, faixa de grupo atropelando código específico e
código de letra em TPGESTAO. Um teste automático pega a próxima.

Todos leem, nenhum escreve. A fixture de proteção continua valendo, e a
conferência do fim da sessão cobre `dados/` inteiro.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import cnes
import cnes_cnv as cnv
from protecao import RAIZ_PROJETO

pytestmark = pytest.mark.dados_reais

PASTA_TABELAS = RAIZ_PROJETO / "dados" / "cnes" / "tabelas"


@pytest.fixture(scope="module")
def tabelas() -> dict:
    if not PASTA_TABELAS.is_dir():
        pytest.skip(
            f"{PASTA_TABELAS} não existe — rode "
            "scripts/baixar_tabelas_cnes.py primeiro")
    carregadas = cnv.carrega_tabelas(PASTA_TABELAS)
    if carregadas.get("cbo") is None:
        pytest.skip("pacote de tabelas incompleto (sem CBO)")
    return carregadas


class TestPacoteCompleto:
    def test_todos_os_papeis_resolvidos(self, tabelas):
        """Nenhum papel pode ficar ausente com o pacote completo baixado."""
        ausentes = [papel for papel, t in tabelas.items() if t is None]
        assert ausentes == [], f"papéis sem arquivo: {ausentes}"

    def test_nenhuma_linha_nao_parseada(self, tabelas):
        """Se um .cnv tiver linha que o parser não entende, quero saber."""
        problemas = {papel: t.nao_parseadas
                     for papel, t in tabelas.items() if t and t.nao_parseadas}
        assert problemas == {}, problemas

    def test_tamanhos_esperados(self, tabelas):
        """Ordem de grandeza, não número exato: o pacote pode ser atualizado."""
        assert len(tabelas["cbo"]) > 2500
        assert len(tabelas["municipio"]) > 5000
        assert 40 <= len(tabelas["vinculo"]) <= 200
        assert 20 <= len(tabelas["tipo_unidade"]) <= 100


class TestVinculacReal:
    def test_familia_08_e_intermediado(self, tabelas):
        """O achado central da investigação: 32% dos vínculos."""
        rotulo = tabelas["vinculo"].busca("080400")
        assert rotulo is not None
        assert "INTERMEDIADO" in rotulo.upper()

    @pytest.mark.parametrize("codigo,trecho", [
        ("010101", "VINCULO EMPREGATICIO"),
        ("010101", "ESTATUTARIO"),
        ("080600", "COOPERADO"),
        ("080501", "PESSOA JURIDICA"),
        ("021000", "AUTONOMO"),
        ("050102", "RESIDENCIA"),
        ("070101", "BOLSA"),
        ("090200", "INFORMAL"),
    ])
    def test_codigos_do_ce_decodificam(self, tabelas, codigo, trecho):
        rotulo = tabelas["vinculo"].busca(codigo)
        assert rotulo is not None, codigo
        assert trecho in rotulo.upper(), (codigo, rotulo)

    # Os 31 códigos que apareceram no PF do CE 2026-08.
    CODIGOS_DO_CE = [
        "010101", "010301", "080400", "080600", "010500", "010202",
        "010302", "080200", "010102", "021000", "010203", "010403",
        "050102", "050101", "080501", "080502", "020900", "021100",
        "080100", "010405", "090200", "070101", "080701", "100100",
        "070102", "080300", "060101", "090100", "010404", "100200",
        "060102",
    ]

    def test_todo_codigo_sem_rotulo_e_excecao_conhecida(self, tabelas):
        """A regra: pode faltar rótulo, não pode faltar explicação.

        Um código do PF sem linha no TAB_CNES só é aceito se estiver em
        cnes.VINCULOS_SEM_ROTULO_OFICIAL com o motivo escrito. Qualquer
        código novo nessa situação faz este teste falhar — foi assim que o
        080701 apareceu.
        """
        assert len(self.CODIGOS_DO_CE) == 31
        sem_rotulo = [c for c in self.CODIGOS_DO_CE
                      if tabelas["vinculo"].busca(c) is None]
        inesperados = [c for c in sem_rotulo
                       if not cnes.e_vinculo_sem_rotulo_oficial(c)]
        assert inesperados == [], (
            f"códigos sem rótulo oficial e sem explicação: {inesperados}. "
            "Investigue e acrescente a cnes.VINCULOS_SEM_ROTULO_OFICIAL "
            "com o motivo.")

    def test_as_excecoes_sao_de_fato_ausentes(self, tabelas):
        """O contrário também: exceção que já tem rótulo deve sair da lista."""
        tem_rotulo = [c for c in cnes.VINCULOS_SEM_ROTULO_OFICIAL
                      if tabelas["vinculo"].busca(c) is not None]
        assert tem_rotulo == [], (
            f"{tem_rotulo} já está no TAB_CNES: tire de "
            "VINCULOS_SEM_ROTULO_OFICIAL")

    def test_080701_nao_esta_em_nenhuma_das_duas_fontes(self, tabelas):
        """Conferido arquivo por arquivo, não só na tabela fundida."""
        assert tabelas["vinculo"].fontes == ["VINCULO.dbf", "Vinculo.cnv"]
        for nome in tabelas["vinculo"].fontes:
            caminho = PASTA_TABELAS / nome
            if not caminho.exists():
                continue
            sozinha = cnv.le_tabela(caminho, nome=nome)
            assert sozinha.busca("080701") is None, nome

    def test_080701_decodifica_pela_hierarquia(self, tabelas):
        """Sem rótulo próprio, mas a família 08 é documentada."""
        rotulo = cnes.rotulo_vinculo("080701", tabelas["vinculo"])
        assert "INTERMEDIADO" in rotulo.upper()
        assert "07" in rotulo
        assert cnes.MARCA_NAO_DOCUMENTADO in rotulo
        assert cnes.origem_do_rotulo_de_vinculo(
            "080701", tabelas["vinculo"]) == "hierarquia do código"

    def test_a_hierarquia_nao_inventa_subtipo(self, tabelas):
        """A família 08 documenta 01 a 06; o 07 não pode herdar nome."""
        rotulo = cnes.rotulo_vinculo("080701", tabelas["vinculo"])
        for palavra in ("CELETISTA", "COOPERADO", "COMISSIONADO",
                        "TEMPORARIO", "AUTONOMO"):
            assert palavra not in rotulo.upper(), (palavra, rotulo)

    def test_todo_codigo_do_ce_tem_familia_documentada(self, tabelas):
        """Mesmo sem linha própria, a família tem de ser reconhecível."""
        sem_familia = [
            c for c in self.CODIGOS_DO_CE
            if tabelas["vinculo"].busca(c) is None
            and cnes.rotulo_vinculo_por_hierarquia(c, tabelas["vinculo"]) is None
        ]
        assert sem_familia == [], sem_familia


class TestCboReal:
    def test_familia_confirma_o_recorte(self, tabelas):
        familias = tabelas["cbo_familia"]
        assert "Enfermeiro" in familias.busca("2235")
        assert "enfermagem" in familias.busca("3222").lower()

    @pytest.mark.parametrize("codigo,trecho", [
        ("322205", "Técnico de enfermagem"),
        ("223505", "Enfermeiro"),
        ("322245", "estratégia de saúde da família"),
        ("322250", "Auxiliar de enfermagem"),
        ("223580", "estomaterapeuta"),
    ])
    def test_quem_fica_no_recorte(self, tabelas, codigo, trecho):
        rotulo = tabelas["cbo"].busca(codigo)
        assert rotulo and trecho.lower() in rotulo.lower(), (codigo, rotulo)
        assert cnes.menciona_enfermagem(rotulo), (codigo, rotulo)
        assert cnes.e_cbo_enfermagem(codigo)

    @pytest.mark.parametrize("codigo", ["322255", "223570", "322225"])
    def test_os_excluidos_de_fato_nao_mencionam_enfermagem(self, tabelas, codigo):
        """A justificativa da exclusão vem da tabela oficial, não de mim."""
        rotulo = tabelas["cbo"].busca(codigo)
        assert rotulo is not None, codigo
        assert not cnes.menciona_enfermagem(rotulo), (codigo, rotulo)
        assert not cnes.e_cbo_enfermagem(codigo)

    def test_a_copia_no_codigo_bate_com_a_tabela(self, tabelas):
        """ROTULOS_CBO foi copiado da tabela: tem de continuar igual."""
        divergentes = []
        for codigo, copiado in cnes.ROTULOS_CBO.items():
            oficial = tabelas["cbo"].busca(codigo)
            if oficial is not None and oficial != copiado:
                divergentes.append((codigo, copiado, oficial))
        assert divergentes == [], divergentes

    def test_codigos_alfanumericos_sobrevivem(self, tabelas):
        """O pacote tem 30 deles (2235C1, 3222E1); normaliza_cbo preserva."""
        alfanumericos = [c for c in tabelas["cbo"].rotulos if not c.isdigit()]
        assert len(alfanumericos) >= 20
        for codigo in alfanumericos[:10]:
            assert cnes.normaliza_cbo(codigo) == codigo

    def test_cnv_de_cbo_antiga_nao_e_usado(self, tabelas):
        """CBO_94/TECNICOS/MEDICOS são de 5 dígitos: não servem para o PF."""
        presentes = [n for n in cnv.CNV_DE_CBO_ANTIGA
                     if (PASTA_TABELAS / n).exists()]
        assert presentes, "o pacote deveria ter os .cnv de CBO antiga"
        escolhido = cnv.acha_cnv(PASTA_TABELAS, "cbo")
        assert escolhido is not None
        assert escolhido.name not in cnv.CNV_DE_CBO_ANTIGA


class TestNaturezaJuridicaReal:
    @pytest.mark.parametrize("codigo,trecho", [
        ("1244", "Municipio"),
        ("2062", "Sociedade Empresaria Limitada"),
        ("2127", "Sociedade em Conta de Participacao"),
    ])
    def test_codigo_especifico_ganha_da_faixa_do_grupo(self, tabelas, codigo, trecho):
        """O bug real: a faixa 1000-1999 atropelava o código 1244."""
        rotulo = tabelas["natureza_juridica"].busca(codigo)
        assert rotulo and trecho in rotulo, (codigo, rotulo)

    def test_a_faixa_ainda_atende_quem_nao_tem_linha(self, tabelas):
        rotulo = tabelas["natureza_juridica"].busca("1150")
        assert rotulo and "Administracao Publica" in rotulo

    def test_a_scp_do_projeto_decodifica(self, tabelas):
        from cnpj_layout import NATUREZA_SCP
        rotulo = tabelas["natureza_juridica"].busca(NATUREZA_SCP)
        assert rotulo and "Conta de Participacao" in rotulo


class TestOutrosDominiosReais:
    def test_municipio_por_codigo_ibge(self, tabelas):
        assert tabelas["municipio"].busca("230440") == "FORTALEZA"
        assert tabelas["municipio"].busca("231290") == "SOBRAL"
        assert tabelas["municipio"].largura_do_codigo == 6

    def test_tipo_de_unidade(self, tabelas):
        assert tabelas["tipo_unidade"].busca("05") == "HOSPITAL GERAL"
        assert tabelas["tipo_unidade"].busca("74") is not None

    def test_gestao_usa_codigo_de_letra(self, tabelas):
        """TPGESTAO.CNV: D, E, M, "Z,S" — e o parser precisa aceitar."""
        assert tabelas["gestao"].busca("M") == "MUNICIPAL"
        assert tabelas["gestao"].busca("E") == "ESTADUAL"
        assert tabelas["gestao"].busca("D") == "DUPLA"

    def test_esfera(self, tabelas):
        assert tabelas["esfera"].busca("01") == "FEDERAL"


class TestNaoEscreve:
    def test_este_modulo_so_le(self, tabelas, retrato_inicial):
        """Explícito: nem os testes de dados reais tocam na árvore."""
        from protecao import compara_retratos, tira_retrato
        assert compara_retratos(retrato_inicial["completo"],
                                tira_retrato(RAIZ_PROJETO)) == []


@pytest.mark.dados_reais
class TestMunicipiosReais:
    """Confere as grafias e os códigos contra o TAB_CNES real.

    Existe porque eu inventei dois códigos IBGE num teste de fixture
    (353060 e 240100) e ele passou: a tabela falsa era montada a partir do
    meu próprio par, então era autoconsistente e não verificava o arquivo.
    """

    @pytest.fixture(scope="class")
    def municipios(self):
        import cnes_cnv
        import cnes_agregados as agg
        caminho = PASTA_TABELAS / "br_municip_completo.cnv"
        if not caminho.is_file():
            pytest.skip(f"sem {caminho}")
        return agg.tabela_de_municipios(cnes_cnv.le_cnv(caminho))

    @pytest.mark.parametrize("codigo,nome,uf", [
        ("120040", "RIO BRANCO", "AC"),
        ("230440", "FORTALEZA", "CE"),
        ("260545", "FERNANDO DE NORONHA", "PE"),
        ("200010", "FERNANDO DE NORONHA", "PE"),
        ("353080", "MOGI MIRIM", "SP"),
        ("240020", "ACU", "RN"),
        ("330380", "PARATY", "RJ"),
    ])
    def test_codigo_nome_e_uf_batem(self, municipios, codigo, nome, uf):
        linha = municipios[municipios["codigo_ibge"] == codigo]
        assert not linha.empty, f"{codigo} não está na tabela real"
        assert linha.iloc[0]["municipio"].upper() == nome
        assert linha.iloc[0]["uf"] == uf

    def test_todo_municipio_real_tem_uf(self, municipios):
        reais = municipios[~municipios["sintetico"]]
        sem_uf = reais[reais["uf"] == ""]
        assert sem_uf.empty, (
            f"{len(sem_uf)} município(s) sem UF derivada do código: "
            f"{list(sem_uf['codigo_ibge'])[:10]}")

    def test_casos_reais_casam_com_a_grafia_da_receita(self, municipios):
        import cnes_agregados as agg
        from cofen import chave_municipio
        pares = [("AC", "Rio Branco"), ("CE", "Fortaleza"),
                 ("PE", "Fernando de Noronha"), ("SP", "Mogi-Mirim"),
                 ("RN", "Açu"), ("RJ", "Paraty")]
        chaves = {chave_municipio(uf, nome) for uf, nome in pares}
        relatorio = agg.casamento_do_cnes(municipios, chaves)
        assert relatorio["fonte_casada"] == len(chaves), (
            "não casaram: "
            f"{sorted(chaves - set(zip(relatorio['sem_par_na_fonte']['uf'], relatorio['sem_par_na_fonte']['municipio'])))}")

    def test_as_fusoes_sao_poucas_e_conhecidas(self, municipios):
        import cnes_agregados as agg
        _, fusoes = agg.canoniza_municipios(municipios)
        assert len(fusoes) == 17, (
            f"{len(fusoes)} fusões; eram 17 no pacote conferido — "
            "se o TAB_CNES mudou, confira a lista antes de aceitar")
        # capitais e cidades grandes, que é onde a divisão mais distorce
        esperadas = {"MANAUS", "GOIANIA", "JOAO PESSOA", "CAMPINA GRANDE",
                     "BOA VISTA", "VOLTA REDONDA", "FERNANDO DE NORONHA"}
        assert esperadas <= set(fusoes["municipio"])

    def test_noronha_funde_no_codigo_do_ibge(self, municipios):
        import cnes_agregados as agg
        mapa, _ = agg.canoniza_municipios(municipios)
        assert mapa["200010"] == "260545"
