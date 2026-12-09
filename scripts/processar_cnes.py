"""
Processa o PF do CNES de várias UFs numa passada: baixa, converte, aplica o
recorte de enfermagem e grava um parquet intermediário por UF.

    python scripts/processar_cnes.py --competencia 2026-08 --ufs CE PE RN
    python scripts/processar_cnes.py --competencia 2026-08            # as 27

Por UF, grava `dados/cnes/processados/pf_enfermagem_<UF>_<AAMM>.parquet`, que
é pequeno: o recorte de enfermagem é ~30% das linhas do PF. O parquet
completo (todas as ocupações) só é guardado com --guardar-completo, porque
somando as 27 UFs ele passa de muitos GB sem servir para esta investigação.

Nada vai para publicado/. O parquet intermediário fica em dados/, que está
inteiro no .gitignore: o PF traz nome e CPF/CNS de profissionais reais.

Retomada: UF cujo parquet já existe é pulada. --refazer força tudo de novo.
Assim uma queda do FTP no meio das 27 não obriga a recomeçar.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import cnes  # noqa: E402
import cnes_dbc  # noqa: E402
import cnes_ftp  # noqa: E402

cnes.prepara_saida_utf8()


def processa_uf(ftp, uf: str, competencia: str, pasta_brutos: Path,
                pasta_processados: Path, guardar_completo: bool,
                apagar_brutos: bool, refazer: bool) -> dict:
    """Uma UF, do FTP ao parquet de enfermagem. Devolve o resumo."""
    resumo = {"uf": uf, "situacao": "", "vinculos_pf": 0,
              "vinculos_enfermagem": 0, "profissionais": 0, "segundos": 0.0,
              "origem": ""}
    inicio = time.perf_counter()

    destino = cnes.caminho_parquet_enfermagem(uf, competencia, pasta_processados)
    if destino.exists() and not refazer:
        relido = pd.read_parquet(destino, columns=["CBO"])
        resumo.update(situacao="já existia (use --refazer)",
                      vinculos_enfermagem=len(relido))
        return resumo

    # Se o parquet completo já foi convertido antes (pelo
    # converter_cnes_dbc.py, por exemplo), aproveita: converter de novo o
    # .dbc do CE custa minutos e dá o mesmo resultado.
    completo_existente = cnes.caminho_parquet_completo(
        uf, competencia, pasta_processados)
    if completo_existente.is_file():
        print(f"  aproveitando {completo_existente.name} "
              f"({completo_existente.stat().st_size / 1_048_576:.0f} MB)")
        df = pd.read_parquet(completo_existente)
        return _recorta_e_grava(df, uf, competencia, pasta_processados,
                                destino, resumo, inicio,
                                origem=completo_existente.name)

    nome_dbc = cnes.nome_arquivo_pf(uf, competencia)
    caminho_dbc = Path(pasta_brutos) / nome_dbc

    if not caminho_dbc.exists():
        presentes = {n.upper(): n for n in cnes_ftp.lista(ftp)}
        if nome_dbc.upper() not in presentes:
            disponiveis = cnes.competencias_da_uf(presentes.values(), uf)
            recentes = ", ".join(cnes.rotulo_competencia(c)
                                 for c in disponiveis[:5])
            resumo["situacao"] = (
                f"{nome_dbc} não está no FTP"
                + (f"; mais recentes: {recentes}" if recentes else ""))
            return resumo
        print(f"  baixando {nome_dbc}")
        cnes_ftp.baixa(ftp, presentes[nome_dbc.upper()], caminho_dbc)
    else:
        print(f"  {nome_dbc} já baixado "
              f"({caminho_dbc.stat().st_size / 1_048_576:.0f} MB)")

    print("  convertendo")
    try:
        df, backend = cnes_dbc.para_dataframe(caminho_dbc, pasta_processados)
    except (cnes_dbc.SemDescompressor, cnes_dbc.SemLeitorDbf) as erro:
        resumo["situacao"] = str(erro).splitlines()[0]
        return resumo
    resumo["vinculos_pf"] = len(df)
    print(f"    {backend}: {len(df):,} vínculos, {len(df.columns)} colunas")

    if guardar_completo:
        completo = cnes.caminho_parquet_completo(uf, competencia, pasta_processados)
        df.to_parquet(completo, index=False)
        print(f"    completo -> {completo.name} "
              f"({completo.stat().st_size / 1_048_576:.0f} MB)")

    saida = _recorta_e_grava(df, uf, competencia, pasta_processados, destino,
                             resumo, inicio, origem=nome_dbc)
    if saida["situacao"] == "ok" and apagar_brutos and caminho_dbc.exists():
        caminho_dbc.unlink()
        print(f"    .dbc apagado ({nome_dbc})")
    return saida


def _recorta_e_grava(df: pd.DataFrame, uf: str, competencia: str,
                     pasta_processados: Path, destino: Path, resumo: dict,
                     inicio: float, origem: str) -> dict:
    """Aplica o recorte de enfermagem e grava o parquet intermediário."""
    resumo["vinculos_pf"] = len(df)
    mapa = cnes.mapa_de_colunas(df)
    coluna_cbo = mapa["cbo"]
    if not coluna_cbo:
        resumo["situacao"] = "sem coluna de CBO: recorte impossível"
        return resumo

    enf = cnes.filtra_enfermagem(df, coluna_cbo)
    if "uf" not in (c.lower() for c in enf.columns):
        enf = enf.assign(UF_ARQUIVO=uf)
    destino.parent.mkdir(parents=True, exist_ok=True)
    enf.to_parquet(destino, index=False)

    resumo["vinculos_enfermagem"] = len(enf)
    coluna_id = mapa["identificador_profissional"]
    if coluna_id and coluna_id in enf.columns:
        resumo["profissionais"] = int(enf[coluna_id].nunique())
    proporcao = f" ({len(enf) / len(df) * 100:.1f}% do PF)" if len(df) else ""
    print(f"    enfermagem -> {destino.name}: {len(enf):,} vínculos{proporcao}")
    resumo["situacao"] = "ok"
    resumo["origem"] = origem
    resumo["segundos"] = time.perf_counter() - inicio
    return resumo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Baixa, converte e recorta o PF do CNES por UF.")
    parser.add_argument("--competencia", required=True, help="AAMM ou AAAA-MM")
    parser.add_argument("--ufs", nargs="*", default=None,
                        help="siglas das UFs; sem isto, todas as 27")
    parser.add_argument("--brutos", type=Path, default=cnes.PASTA_BRUTOS)
    parser.add_argument("--processados", type=Path, default=cnes.PASTA_PROCESSADOS)
    parser.add_argument("--guardar-completo", action="store_true",
                        help="grava também o parquet com todas as ocupações")
    parser.add_argument("--apagar-brutos", action="store_true",
                        help="apaga o .dbc depois de converter com sucesso")
    parser.add_argument("--refazer", action="store_true",
                        help="reprocessa UF cujo parquet já existe")
    args = parser.parse_args(argv)

    try:
        competencia = cnes.normaliza_competencia(args.competencia)
    except ValueError as erro:
        parser.error(str(erro))

    ufs = [u.upper() for u in (args.ufs or cnes.UFS)]
    desconhecidas = [u for u in ufs if u not in cnes.UFS]
    if desconhecidas:
        parser.error(f"UF desconhecida: {', '.join(desconhecidas)}")

    print(f"competência {cnes.rotulo_competencia(competencia)} · "
          f"{len(ufs)} UF(s): {' '.join(ufs)}")
    print(f"recorte: famílias {' e '.join(cnes.PREFIXOS_ENFERMAGEM)} "
          f"menos {len(cnes.CBOS_EXCLUIDOS)} CBOs excluídos "
          f"({', '.join(sorted(cnes.CBOS_EXCLUIDOS))})")
    if args.apagar_brutos:
        print("ATENÇÃO: --apagar-brutos apaga o .dbc depois de converter.")

    inicio = time.perf_counter()
    try:
        ftp = cnes_ftp.conecta(cnes_ftp.CAMINHO_PF)
    except cnes_ftp.FtpIndisponivel as erro:
        print(f"\nnão foi possível conectar: {erro}", file=sys.stderr)
        print("O FTP do DATASUS sai do ar com alguma frequência; "
              "tente de novo mais tarde.", file=sys.stderr)
        return 2

    resumos = []
    try:
        for posicao, uf in enumerate(ufs, start=1):
            print(f"\n[{posicao}/{len(ufs)}] {uf}")
            try:
                resumos.append(processa_uf(
                    ftp, uf, competencia, args.brutos, args.processados,
                    args.guardar_completo, args.apagar_brutos, args.refazer))
            except Exception as erro:          # noqa: BLE001
                # uma UF com problema não pode derrubar as outras 26
                print(f"  ERRO: {erro}", file=sys.stderr)
                resumos.append({"uf": uf, "situacao": f"ERRO: {erro}",
                                "vinculos_pf": 0, "vinculos_enfermagem": 0,
                                "profissionais": 0, "segundos": 0.0,
                                "origem": ""})
    finally:
        cnes_ftp.fecha(ftp)

    tabela = pd.DataFrame(resumos)
    print("\n" + "=" * 78)
    print("RESUMO")
    print("=" * 78)
    print(tabela[["uf", "situacao", "vinculos_pf", "vinculos_enfermagem",
                  "profissionais"]].to_string(index=False))
    ok = tabela[tabela["situacao"] == "ok"]
    if not ok.empty:
        print(f"\n  {len(ok)} UF(s) processada(s): "
              f"{int(ok['vinculos_enfermagem'].sum()):,} vínculos de enfermagem")
    problemas = tabela[~tabela["situacao"].isin(["ok"])
                       & ~tabela["situacao"].str.startswith("já existia")]
    if not problemas.empty:
        print(f"\n  {len(problemas)} UF(s) com problema: "
              f"{', '.join(problemas['uf'])}")
    print(f"\ntempo total: {(time.perf_counter() - inicio) / 60:.1f} min")

    print("\nAVISO: os parquets têm nome e CPF/CNS de profissionais reais.")
    print("Ficam em dados/, que está inteiro no .gitignore. Não publique.")
    print("\nPróximo passo:")
    print("  python scripts/comparar_cnes_ufs.py --competencia "
          f"{cnes.rotulo_competencia(competencia)} --ufs {' '.join(ufs)}")
    # código de saída diferente de zero quando alguma UF falhou, para dar
    # para encadear com outro comando sem olhar a tela
    return 1 if not problemas.empty else 0


if __name__ == "__main__":
    raise SystemExit(main())
