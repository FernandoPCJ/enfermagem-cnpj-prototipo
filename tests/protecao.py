"""
Rede de proteção da árvore do projeto.

Um teste gravou por cima de `publicado/2026-08/estabelecimentos_2026-08.parquet`
real: ele passava a pasta de saída do parquet completo como `tmp_path`, mas
deixava `raiz_publicacao` no default, que é `Path("publicado")` — **relativo
ao diretório de trabalho**. Rodando o pytest na raiz do projeto, a etapa de
publicação escreveu os três registros das fixtures em cima do arquivo de
verdade, e o app passou a mostrar 1 estabelecimento ativo no Brasil.

Há vários caminhos relativos assim no código (`publicado`, `dados/processados`,
`dados/geo`), e eles têm de continuar relativos: é assim que o app funciona no
Streamlit Cloud. Então a proteção fica no arranjo dos testes, em duas camadas:

1. **prevenção** — cada teste roda com o diretório de trabalho num `tmp_path`
   próprio, então um default relativo que escape vai para o descartável;
2. **detecção** — um retrato (tamanho + data de modificação de cada arquivo) é
   tirado antes da suíte e conferido depois, de modo que o teste culpado é
   nomeado na hora.

Custo da detecção
-----------------
A primeira versão varria `publicado/` e `dados/` inteiros depois de CADA
teste. Funcionou enquanto `dados/` tinha ~30 arquivos. Quando o TAB_CNES do
CNES foi descompactado, a pasta passou a ter **1.041 arquivos**, e a varredura
começou a custar ~150 ms por teste no Windows (2,5 s por uma pasta montada).
Com ~580 testes, a suíte foi de ~24 s para ~110 s — tudo em `os.stat`, nada em
teste de verdade.

A conferência agora é em dois níveis:

* **depois de cada teste**, só a ZONA_DE_RISCO: as pastas onde o código do
  projeto realmente grava. São poucos arquivos, o custo é desprezível, e é
  onde um default relativo esquecido iria cair — foi exatamente o caso do
  incidente (`publicado/2026-08/`).
* **no fim da sessão**, as pastas protegidas inteiras, incluindo os 1.009
  arquivos de tabelas e os 27 zips brutos. Cobre o resto, ao custo de uma
  varredura só.

A troca é consciente: uma escrita fora da zona de risco é detectada no fim da
sessão em vez de ser atribuída ao teste culpado. Em compensação, a suíte volta
a ser rodável.
"""

from __future__ import annotations

from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

# As duas pastas que nenhum teste pode tocar: uma tem os dados brutos e o
# parquet completo com dado pessoal, a outra é o que vai para o repositório.
# Conferidas por inteiro uma vez, no fim da sessão.
PASTAS_PROTEGIDAS = ("publicado", "dados")

# Onde o código do projeto grava de verdade — conferido depois de cada teste.
# Se uma função nova passar a gravar em outro lugar, acrescente aqui.
ZONA_DE_RISCO = (
    "publicado",                 # a versão publicável: o que mais importa
    "dados/processados",         # parquet completo do CNPJ
    "dados/cofen",               # JSON do COFEN
    "dados/cnes/processados",    # parquet do PF
    "dados/geo",                 # geojson do mapa
)


def tira_retrato(raiz: Path = RAIZ_PROJETO,
                 alvos: tuple[str, ...] = PASTAS_PROTEGIDAS
                 ) -> dict[str, tuple[int, int]]:
    """Tamanho e data de modificação de cada arquivo das pastas indicadas.

    A chave é o caminho relativo à raiz. Pasta inexistente simplesmente não
    contribui — um clone novo do repositório não tem `dados/`.
    """
    retrato: dict[str, tuple[int, int]] = {}
    for nome in alvos:
        base = Path(raiz) / nome
        if not base.is_dir():
            continue
        for caminho in base.rglob("*"):
            if not caminho.is_file():
                continue
            try:
                estado = caminho.stat()
            except OSError:  # arquivo sumiu no meio da varredura
                continue
            retrato[caminho.relative_to(raiz).as_posix()] = (
                estado.st_size, estado.st_mtime_ns)
    return retrato


def tira_retrato_da_zona(raiz: Path = RAIZ_PROJETO) -> dict[str, tuple[int, int]]:
    """Retrato só da ZONA_DE_RISCO — barato o bastante para rodar por teste."""
    return tira_retrato(raiz, ZONA_DE_RISCO)


def compara_retratos(antes: dict, depois: dict) -> list[str]:
    """Descreve o que mudou entre dois retratos. Lista vazia = nada mudou."""
    mudancas: list[str] = []
    for caminho in sorted(set(depois) - set(antes)):
        tamanho = depois[caminho][0]
        mudancas.append(f"criado: {caminho} ({tamanho:,} bytes)")
    for caminho in sorted(set(antes) - set(depois)):
        mudancas.append(f"apagado: {caminho}")
    for caminho in sorted(set(antes) & set(depois)):
        if antes[caminho] == depois[caminho]:
            continue
        tamanho_antes, _ = antes[caminho]
        tamanho_depois, _ = depois[caminho]
        if tamanho_antes != tamanho_depois:
            mudancas.append(
                f"alterado: {caminho} ({tamanho_antes:,} -> "
                f"{tamanho_depois:,} bytes)")
        else:
            mudancas.append(f"alterado: {caminho} (mesmo tamanho, outra mtime)")
    return mudancas


def mensagem_de_falha(mudancas: list[str], no_fim_da_sessao: bool = False) -> str:
    aviso = ""
    if no_fim_da_sessao:
        aviso = (
            "\n\nEsta conferência é a do FIM DA SESSÃO, que cobre as pastas "
            "protegidas inteiras,\nentão ela não aponta qual teste foi o "
            "culpado. Para descobrir, acrescente o\ncaminho a "
            "protecao.ZONA_DE_RISCO e rode de novo: aí a checagem passa a ser "
            "por teste."
        )
    return (
        "um teste escreveu na árvore do projeto — isto é proibido:\n  "
        + "\n  ".join(mudancas)
        + "\n\nQuase sempre a causa é um caminho relativo deixado no default "
          "(raiz_publicacao, saida, raiz). Passe tmp_path explicitamente.\n"
          "Se o arquivo real foi sobrescrito, regenere com:\n"
          "  python preparar_dados.py --somente-publicacao --competencia <AAAA-MM>"
        + aviso
    )
