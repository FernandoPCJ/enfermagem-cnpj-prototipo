"""
Baixa o pacote de tabelas de domínio do CNES (TabWin) do FTP do DATASUS.

    python scripts/baixar_tabelas_cnes.py

Lista a pasta /dissemin/publicos/CNES/200508_/Auxiliar/, escolhe o pacote de
tabelas mais recente, baixa para dados/cnes/tabelas/ e descompacta.

Com --listar, só mostra o conteúdo da pasta e sai — útil porque eu não pude
ver essa pasta (sem internet) e o nome do pacote pode não ser o que espero.
"""

from __future__ import annotations

import argparse
import ftplib
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cnes  # noqa: E402

cnes.prepara_saida_utf8()

CAMINHO_AUXILIAR = "/dissemin/publicos/CNES/200508_/Auxiliar/"
PASTA_TABELAS = Path("dados/cnes/tabelas")

# Nomes plausíveis do pacote, em ordem de preferência. O script mostra tudo
# que encontrou, então se nenhum bater dá para escolher à mão com --arquivo.
PADROES_DO_PACOTE = [
    re.compile(r"^TAB_CNES.*\.ZIP$", re.IGNORECASE),
    re.compile(r"^TABCNES.*\.ZIP$", re.IGNORECASE),
    re.compile(r"^.*CNES.*TAB.*\.ZIP$", re.IGNORECASE),
    re.compile(r"^TAB.*\.ZIP$", re.IGNORECASE),
]


def conecta(caminho: str) -> ftplib.FTP:
    ftp = ftplib.FTP(cnes.SERVIDOR_FTP, timeout=60)
    ftp.login()
    ftp.set_pasv(True)
    ftp.cwd(caminho)
    return ftp


def escolhe_pacote(nomes: list[str]) -> str | None:
    """Primeiro nome que casa com os padrões; entre iguais, o maior nome.

    "Maior nome" porque esses pacotes costumam carregar a data no nome
    (TAB_CNES_202608.zip), e aí a ordem textual é a cronológica.
    """
    for padrao in PADROES_DO_PACOTE:
        casaram = sorted((n for n in nomes if padrao.match(n)), reverse=True)
        if casaram:
            return casaram[0]
    return None


def baixa(ftp: ftplib.FTP, nome: str, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    baixados = 0
    try:
        tamanho = ftp.size(nome)
    except Exception:
        tamanho = None
    inicio = time.perf_counter()
    with parcial.open("wb") as fh:
        def escreve(bloco: bytes) -> None:
            nonlocal baixados
            fh.write(bloco)
            baixados += len(bloco)
            if tamanho:
                print(f"\r  {baixados / 1_048_576:6.1f} MB de "
                      f"{tamanho / 1_048_576:.1f} MB", end="", flush=True)
            else:
                print(f"\r  {baixados / 1_048_576:6.1f} MB", end="", flush=True)
        ftp.retrbinary(f"RETR {nome}", escreve, blocksize=65536)
    print()
    parcial.replace(destino)
    print(f"  pronto em {time.perf_counter() - inicio:.0f}s -> {destino}")


def descompacta(zip_path: Path, destino: Path) -> list[Path]:
    destino.mkdir(parents=True, exist_ok=True)
    extraidos = []
    with zipfile.ZipFile(zip_path) as zf:
        for membro in zf.infolist():
            if membro.is_dir():
                continue
            # achata a estrutura e evita caminho para fora do destino
            nome = Path(membro.filename).name
            if not nome:
                continue
            alvo = destino / nome
            with zf.open(membro) as origem, alvo.open("wb") as saida:
                saida.write(origem.read())
            extraidos.append(alvo)
    return extraidos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Baixa e descompacta as tabelas de domínio do CNES.")
    parser.add_argument("--destino", type=Path, default=PASTA_TABELAS,
                        help=f"pasta de saída (padrão: {PASTA_TABELAS})")
    parser.add_argument("--listar", action="store_true",
                        help="só lista a pasta Auxiliar do FTP e sai")
    parser.add_argument("--arquivo",
                        help="nome exato do zip a baixar (pula a escolha automática)")
    args = parser.parse_args(argv)

    print(f"conectando em {cnes.SERVIDOR_FTP}{CAMINHO_AUXILIAR}")
    try:
        ftp = conecta(CAMINHO_AUXILIAR)
    except Exception as erro:
        print(f"não foi possível conectar: {erro}", file=sys.stderr)
        return 2

    try:
        nomes = sorted(Path(x).name for x in ftp.nlst() if Path(x).name)
        print(f"\n{len(nomes)} itens na pasta Auxiliar:")
        for nome in nomes:
            print(f"  {nome}")

        if args.listar:
            escolhido = escolhe_pacote(nomes)
            print(f"\nO script escolheria: {escolhido or '(nenhum candidato)'}")
            print("Rode sem --listar para baixar, ou use --arquivo <nome>.")
            return 0

        escolhido = args.arquivo or escolhe_pacote(nomes)
        if not escolhido:
            print("\nNenhum pacote de tabelas reconhecido na pasta.",
                  file=sys.stderr)
            print("Escolha um da lista acima com --arquivo <nome>.",
                  file=sys.stderr)
            return 1
        if escolhido not in nomes:
            print(f"\n{escolhido} não está na pasta.", file=sys.stderr)
            return 1

        print(f"\nbaixando {escolhido}")
        destino_zip = Path(args.destino) / escolhido
        baixa(ftp, escolhido, destino_zip)
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()

    print("\ndescompactando")
    extraidos = descompacta(destino_zip, Path(args.destino))
    cnvs = [c for c in extraidos if c.suffix.lower() == ".cnv"]
    print(f"  {len(extraidos)} arquivos, dos quais {len(cnvs)} são .cnv")

    if cnvs:
        print("\n.cnv encontrados:")
        for caminho in sorted(cnvs, key=lambda c: c.name.upper()):
            print(f"  {caminho.name}")

    import cnes_cnv  # noqa: E402  (import tardio: só aqui é necessário)
    print("\nTabelas que a exploração procura:")
    for papel in cnes_cnv.CANDIDATOS_CNV:
        achado = cnes_cnv.acha_cnv(args.destino, papel)
        print(f"  {papel:<20} {achado.name if achado else '— AUSENTE —'}")

    print("\nSe algum papel importante ficou ausente, me mande a lista de .cnv")
    print("acima que eu acerto os candidatos em cnes_cnv.CANDIDATOS_CNV.")
    print("\nPróximo passo:")
    print("  python scripts/explorar_cnes_pf.py "
          "--arquivo dados/cnes/processados/pf_CE_2608.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
