"""
Acesso ao FTP público do DATASUS. Só biblioteca padrão (ftplib).

Separado dos scripts porque tanto o download de uma UF quanto o
processamento em lote precisam das mesmas quatro operações.
"""

from __future__ import annotations

import ftplib
import time
from pathlib import Path

SERVIDOR = "ftp.datasus.gov.br"
CAMINHO_PF = "/dissemin/publicos/CNES/200508_/Dados/PF/"
CAMINHO_ST = "/dissemin/publicos/CNES/200508_/Dados/ST/"
CAMINHO_AUXILIAR = "/dissemin/publicos/CNES/200508_/Auxiliar/"

# ST = estabelecimentos (um registro por estabelecimento), PF =
# profissionais (um por vínculo). Para saber se um CNES existe, o ST basta
# e é muito menor.
CAMINHO_POR_TIPO = {"PF": CAMINHO_PF, "ST": CAMINHO_ST}
TEMPO_LIMITE = 60
BLOCO = 65536


class FtpIndisponivel(RuntimeError):
    """O FTP do DATASUS não respondeu. Ele sai do ar com alguma frequência."""


def conecta(caminho: str = CAMINHO_PF) -> ftplib.FTP:
    try:
        ftp = ftplib.FTP(SERVIDOR, timeout=TEMPO_LIMITE)
        ftp.login()            # anônimo
        ftp.set_pasv(True)     # o DATASUS exige modo passivo
        ftp.cwd(caminho)
        return ftp
    except Exception as erro:
        raise FtpIndisponivel(f"{SERVIDOR}{caminho}: {erro}") from erro


def lista(ftp: ftplib.FTP) -> list[str]:
    """Nomes de arquivo da pasta corrente, sem o caminho."""
    try:
        nomes = ftp.nlst()
    except ftplib.error_perm as erro:
        if str(erro).startswith("550"):
            return []
        raise
    return [Path(x).name for x in nomes if Path(x).name]


def baixa(ftp: ftplib.FTP, nome: str, destino: Path,
          mostrar_progresso: bool = True) -> int:
    """Baixa um arquivo, escrevendo primeiro num .parcial.

    Download interrompido não deixa arquivo pela metade com cara de bom —
    o nome final só aparece quando terminou.
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    try:
        tamanho = ftp.size(nome)
    except Exception:
        tamanho = None

    inicio = time.perf_counter()
    baixados = 0
    with parcial.open("wb") as fh:
        def escreve(bloco: bytes) -> None:
            nonlocal baixados
            fh.write(bloco)
            baixados += len(bloco)
            if not mostrar_progresso:
                return
            if tamanho:
                print(f"\r    {baixados / 1_048_576:7.1f} MB de "
                      f"{tamanho / 1_048_576:.1f} MB "
                      f"({baixados / tamanho * 100:5.1f}%)", end="", flush=True)
            else:
                print(f"\r    {baixados / 1_048_576:7.1f} MB", end="", flush=True)
        ftp.retrbinary(f"RETR {nome}", escreve, blocksize=BLOCO)

    if mostrar_progresso:
        print(f"\r    {baixados / 1_048_576:7.1f} MB em "
              f"{time.perf_counter() - inicio:.0f}s" + " " * 20)
    parcial.replace(destino)
    return baixados


def fecha(ftp: ftplib.FTP) -> None:
    try:
        ftp.quit()
    except Exception:
        ftp.close()
