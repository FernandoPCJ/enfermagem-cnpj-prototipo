"""
Baixa um arquivo de Profissionais (PF) do CNES do FTP público do DATASUS.

    python scripts/baixar_cnes_pf.py --uf CE --competencia 2026-08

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
        description="Baixa PF<UF><AAMM>.dbc do FTP do DATASUS.")
    parser.add_argument("--uf", required=True, help="sigla da UF, ex.: CE")
    parser.add_argument("--competencia", required=True,
                        help="AAMM ou AAAA-MM, ex.: 2608 ou 2026-08")
    parser.add_argument("--destino", type=Path, default=cnes.PASTA_BRUTOS,
                        help=f"pasta de saída (padrão: {cnes.PASTA_BRUTOS})")
    parser.add_argument("--forcar", action="store_true",
                        help="baixa de novo mesmo se o arquivo já existir")
    args = parser.parse_args(argv)

    try:
        nome = cnes.nome_arquivo_pf(args.uf, args.competencia)
    except ValueError as erro:
        parser.error(str(erro))

    destino = Path(args.destino) / nome
    if destino.exists() and not args.forcar:
        print(f"{destino} já existe ({destino.stat().st_size / 1_048_576:.1f} MB).")
        print("Use --forcar para baixar de novo.")
        return 0

    print(f"conectando em {cnes_ftp.SERVIDOR}{cnes_ftp.CAMINHO_PF}")
    try:
        ftp = conecta()
    except cnes_ftp.FtpIndisponivel as erro:
        print(f"não foi possível conectar: {erro}", file=sys.stderr)
        print("Confira a conexão e se o FTP do DATASUS está de pé "
              "(ele sai do ar com alguma frequência).", file=sys.stderr)
        return 2

    try:
        arquivos = lista_arquivos(ftp)
        presentes = {a.upper(): a for a in (Path(x).name for x in arquivos)}
        if nome.upper() not in presentes:
            print(f"\n{nome} não está no servidor.")
            disponiveis = cnes.competencias_da_uf(arquivos, args.uf)
            if not disponiveis:
                print(f"Nenhum arquivo PF encontrado para a UF {args.uf.upper()}.")
                return 1
            print(f"\n5 competências mais recentes de {args.uf.upper()}:")
            for competencia in disponiveis[:5]:
                print(f"  {cnes.rotulo_competencia(competencia)}   "
                      f"(PF{args.uf.upper()}{competencia}.dbc)")
            print(f"\nTotal disponível para a UF: {len(disponiveis)} competências "
                  f"({cnes.rotulo_competencia(disponiveis[-1])} a "
                  f"{cnes.rotulo_competencia(disponiveis[0])}).")
            return 1

        print(f"baixando {presentes[nome.upper()]}")
        baixa(ftp, presentes[nome.upper()], destino)
    finally:
        cnes_ftp.fecha(ftp)

    print("\nPróximo passo:")
    print(f"  python scripts/converter_cnes_dbc.py --arquivo {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
