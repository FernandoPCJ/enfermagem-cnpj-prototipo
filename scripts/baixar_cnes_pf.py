"""
Baixa arquivos do CNES do FTP público do DATASUS.

    python scripts/baixar_cnes_pf.py --uf CE --competencia 2026-08
    python scripts/baixar_cnes_pf.py --tipo ST --uf CE PE RN --competencia 2026-08

PF = Profissionais (um registro por vínculo). ST = Estabelecimentos (um
registro por estabelecimento), bem menor — basta para saber se um CNES
existe na competência.

Se a competência pedida não existir, lista as 5 mais recentes daquela UF e
sai sem baixar nada.

Só biblioteca padrão (ftplib). O FTP do DATASUS aceita login anônimo.
"""

from __future__ import annotations

import argparse
import ftplib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cnes  # noqa: E402
import cnes_ftp  # noqa: E402

cnes.prepara_saida_utf8()

cnes.prepara_saida_utf8()


def conecta() -> ftplib.FTP:
    return cnes_ftp.conecta(cnes_ftp.CAMINHO_PF)


def lista_arquivos(ftp: ftplib.FTP) -> list[str]:
    return cnes_ftp.lista(ftp)


def baixa(ftp: ftplib.FTP, nome: str, destino: Path) -> int:
    destino.parent.mkdir(parents=True, exist_ok=True)
    bytes_baixados = cnes_ftp.baixa(ftp, nome, destino)
    print(f"  pronto -> {destino}")
    return bytes_baixados


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Baixa PF ou ST <UF><AAMM>.dbc do FTP do DATASUS.")
    parser.add_argument("--uf", required=True, nargs="+",
                        help="sigla(s) da UF, ex.: CE, ou CE PE RN")
    parser.add_argument("--tipo", default="PF", choices=["PF", "ST"],
                        help="PF = profissionais (padrão), ST = "
                             "estabelecimentos (bem menor)")
    parser.add_argument("--competencia", required=True,
                        help="AAMM ou AAAA-MM, ex.: 2608 ou 2026-08")
    parser.add_argument("--destino", type=Path, default=cnes.PASTA_BRUTOS,
                        help=f"pasta de saída (padrão: {cnes.PASTA_BRUTOS})")
    parser.add_argument("--forcar", action="store_true",
                        help="baixa de novo mesmo se o arquivo já existir")
    args = parser.parse_args(argv)

    caminho_ftp = cnes_ftp.CAMINHO_POR_TIPO[args.tipo]
    ufs = [u.upper() for u in args.uf]

    try:
        competencia = cnes.normaliza_competencia(args.competencia)
    except (AttributeError, ValueError):
        competencia = args.competencia.replace("-", "")[2:]

    pendentes = []
    for uf in ufs:
        nome = f"{args.tipo}{uf}{competencia}.dbc"
        destino = Path(args.destino) / nome
        if destino.exists() and not args.forcar:
            tamanho = destino.stat().st_size / 1_048_576
            print(f"{nome} já existe ({tamanho:.1f} MB), pulando.")
            continue
        pendentes.append((uf, nome, destino))

    if not pendentes:
        print("Nada a baixar. Use --forcar para baixar de novo.")
        return 0

    print(f"conectando em {cnes_ftp.SERVIDOR}{caminho_ftp}")
    try:
        ftp = cnes_ftp.conecta(caminho_ftp)
    except cnes_ftp.FtpIndisponivel as erro:
        print(f"não foi possível conectar: {erro}", file=sys.stderr)
        print("Confira a conexão e se o FTP do DATASUS está de pé "
              "(ele sai do ar com alguma frequência).", file=sys.stderr)
        return 2

    falharam = []
    try:
        arquivos = cnes_ftp.lista(ftp)
        presentes = {a.upper(): a for a in (Path(x).name for x in arquivos)}
        for uf, nome, destino in pendentes:
            if nome.upper() not in presentes:
                print(f"{nome} não está no servidor.", file=sys.stderr)
                falharam.append(uf)
                continue
            print(f"baixando {presentes[nome.upper()]}")
            baixa(ftp, presentes[nome.upper()], destino)
    finally:
        cnes_ftp.fecha(ftp)

    if falharam:
        print(f"\nNão vieram: {' '.join(falharam)}", file=sys.stderr)
        return 1

    if args.tipo == "PF":
        print("\nPróximo passo:")
        print("  python scripts/converter_cnes_dbc.py --arquivo <arquivo>")
    else:
        print("\nPróximo passo: rode o diagnóstico com --st "
              f"{args.destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
