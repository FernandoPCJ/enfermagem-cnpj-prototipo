"""
Testes da própria rede de proteção.

Se estes quebrarem, a rede pode estar deixando passar uma escrita na árvore
do projeto — foi assim que o parquet publicado real virou um arquivo de 3
registros de fixture.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from protecao import (
    PASTAS_PROTEGIDAS,
    RAIZ_PROJETO,
    compara_retratos,
    mensagem_de_falha,
    tira_retrato,
)


@pytest.fixture
def arvore(tmp_path: Path) -> Path:
    """Uma árvore de projeto de mentira, com as duas pastas protegidas."""
    (tmp_path / "publicado" / "2026-08").mkdir(parents=True)
    (tmp_path / "publicado" / "2026-08" / "estabelecimentos_2026-08.parquet"
     ).write_bytes(b"R" * 3_846_396)
    (tmp_path / "publicado" / "2026-08" / "dicionario_2026-08.json"
     ).write_text("{}", encoding="utf-8")
    (tmp_path / "dados" / "processados").mkdir(parents=True)
    (tmp_path / "dados" / "processados" / "completo.parquet").write_bytes(b"C" * 999)
    (tmp_path / "app.py").write_text("# fora das pastas protegidas", encoding="utf-8")
    return tmp_path


class TestRetrato:
    def test_cobre_as_duas_pastas(self, arvore):
        assert PASTAS_PROTEGIDAS == ("publicado", "dados")
        retrato = tira_retrato(arvore)
        assert "publicado/2026-08/estabelecimentos_2026-08.parquet" in retrato
        assert "dados/processados/completo.parquet" in retrato

    def test_guarda_tamanho_e_mtime(self, arvore):
        retrato = tira_retrato(arvore)
        tamanho, mtime = retrato["publicado/2026-08/estabelecimentos_2026-08.parquet"]
        assert tamanho == 3_846_396
        assert mtime > 0

    def test_ignora_o_que_esta_fora_das_pastas(self, arvore):
        assert "app.py" not in tira_retrato(arvore)

    def test_pasta_inexistente_nao_quebra(self, tmp_path):
        assert tira_retrato(tmp_path) == {}

    def test_entra_em_subpastas(self, arvore):
        fundo = arvore / "dados" / "brutos" / "2026-08"
        fundo.mkdir(parents=True)
        (fundo / "Estabelecimentos0.zip").write_bytes(b"z")
        assert "dados/brutos/2026-08/Estabelecimentos0.zip" in tira_retrato(arvore)


class TestComparacao:
    def test_nada_mudou(self, arvore):
        retrato = tira_retrato(arvore)
        assert compara_retratos(retrato, retrato) == []

    def test_detecta_sobrescrita_menor(self, arvore):
        """O caso real: 3.846.396 bytes viraram 24.877."""
        antes = tira_retrato(arvore)
        (arvore / "publicado" / "2026-08" / "estabelecimentos_2026-08.parquet"
         ).write_bytes(b"x" * 24_877)
        mudancas = compara_retratos(antes, tira_retrato(arvore))
        assert len(mudancas) == 1
        assert "alterado" in mudancas[0]
        assert "3,846,396 -> 24,877" in mudancas[0]

    def test_detecta_arquivo_criado(self, arvore):
        antes = tira_retrato(arvore)
        (arvore / "publicado" / "novo.parquet").write_bytes(b"n" * 10)
        mudancas = compara_retratos(antes, tira_retrato(arvore))
        assert mudancas == ["criado: publicado/novo.parquet (10 bytes)"]

    def test_detecta_arquivo_apagado(self, arvore):
        antes = tira_retrato(arvore)
        (arvore / "dados" / "processados" / "completo.parquet").unlink()
        assert compara_retratos(antes, tira_retrato(arvore)) == [
            "apagado: dados/processados/completo.parquet"]

    def test_detecta_mudanca_de_mesmo_tamanho(self, arvore):
        """Sobrescrever com o mesmo número de bytes também é mudança."""
        alvo = arvore / "dados" / "processados" / "completo.parquet"
        antes = tira_retrato(arvore)
        import os
        alvo.write_bytes(b"D" * 999)
        os.utime(alvo, ns=(0, 0))
        mudancas = compara_retratos(antes, tira_retrato(arvore))
        assert len(mudancas) == 1 and "outra mtime" in mudancas[0]

    def test_varias_mudancas_de_uma_vez(self, arvore):
        antes = tira_retrato(arvore)
        (arvore / "publicado" / "2026-08" / "dicionario_2026-08.json"
         ).write_text('{"a":1}', encoding="utf-8")
        (arvore / "publicado" / "extra.json").write_text("{}", encoding="utf-8")
        mudancas = compara_retratos(antes, tira_retrato(arvore))
        assert len(mudancas) == 2

    def test_mensagem_de_falha_ensina_a_consertar(self):
        texto = mensagem_de_falha(["alterado: publicado/x.parquet (10 -> 2 bytes)"])
        assert "escreveu na árvore do projeto" in texto
        assert "raiz_publicacao" in texto
        assert "--somente-publicacao" in texto


class TestFixtureAutouse:
    """A fixture `arvore_do_projeto_intacta` vale para todo teste."""

    def test_o_cwd_nao_e_a_raiz_do_projeto(self):
        """Camada de prevenção: um caminho relativo não alcança o projeto."""
        assert Path.cwd() != RAIZ_PROJETO
        assert RAIZ_PROJETO not in Path.cwd().parents

    def test_escrita_relativa_cai_no_descartavel(self):
        """Reproduz o default relativo que causou o incidente."""
        destino = Path("publicado/2026-08/estabelecimentos_2026-08.parquet")
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(b"x" * 24_877)
        assert destino.resolve() != (
            RAIZ_PROJETO / "publicado/2026-08/estabelecimentos_2026-08.parquet")

    def test_o_projeto_real_segue_intacto(self, retrato_inicial):
        """Nada do que rodou até aqui mexeu nas pastas protegidas."""
        assert compara_retratos(retrato_inicial["retrato"],
                                tira_retrato(RAIZ_PROJETO)) == []
