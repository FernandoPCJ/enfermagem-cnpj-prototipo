"""
Corrige a orientação dos anéis da malha das UFs.

O Plotly desenha mapas com o d3, que espera o anel EXTERNO de cada polígono
no sentido HORÁRIO e os buracos no sentido anti-horário. A malha do IBGE vem
na convenção oposta (RFC 7946: externo anti-horário), e o resultado é o mapa
"do avesso" — o d3 entende o polígono como o complemento dele mesmo e pinta
todo o resto do mundo, deixando só o contorno do estado à mostra.

    python scripts/preparar_geojson.py

Lê e grava `publicado/geo/br_uf.geojson` no lugar, mantendo `properties` e
tudo mais igual: só a ordem dos pontos de cada anel muda. Rodar duas vezes dá
o mesmo arquivo (a segunda não acha nada para corrigir).

Só biblioteca padrão.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CAMINHO_PADRAO = Path("publicado") / "geo" / "br_uf.geojson"


def area_com_sinal(anel) -> float:
    """Área com sinal do anel pela fórmula do shoelace (x=lon, y=lat).

    Positiva = anti-horário, negativa = horário. É a convenção matemática
    usual; o d3 quer o contrário do que o GeoJSON padroniza, daí este script.

    O valor em si não interessa (são graus², não km²) — só o sinal.
    """
    soma = 0.0
    for (x1, y1), (x2, y2) in zip(anel, anel[1:]):
        soma += x1 * y2 - x2 * y1
    return soma / 2


def horario(anel) -> bool:
    return area_com_sinal(anel) < 0


def orienta(anel, quer_horario: bool):
    """Devolve o anel no sentido pedido, invertendo os pontos se preciso.

    Inverter a lista inteira preserva o fechamento (primeiro ponto igual ao
    último), então o anel continua válido.
    """
    if horario(anel) == quer_horario:
        return anel, False
    return list(reversed(anel)), True


def corrige_poligono(poligono) -> tuple[list, int]:
    """Anel 0 (externo) horário; os demais (buracos) anti-horários."""
    saida, mudados = [], 0
    for i, anel in enumerate(poligono):
        novo, mudou = orienta(anel, quer_horario=(i == 0))
        saida.append(novo)
        mudados += int(mudou)
    return saida, mudados


def corrige_geometria(geometria) -> int:
    """Corrige no lugar e devolve quantos anéis mudaram."""
    tipo = geometria.get("type")
    coordenadas = geometria.get("coordinates")
    if not coordenadas:
        return 0
    if tipo == "Polygon":
        novo, mudados = corrige_poligono(coordenadas)
        geometria["coordinates"] = novo
        return mudados
    if tipo == "MultiPolygon":
        saida, mudados = [], 0
        for poligono in coordenadas:
            novo, quantos = corrige_poligono(poligono)
            saida.append(novo)
            mudados += quantos
        geometria["coordinates"] = saida
        return mudados
    return 0


def corrige(colecao) -> int:
    """Corrige um FeatureCollection no lugar. Devolve os anéis mudados."""
    mudados = 0
    for feature in colecao.get("features", []):
        geometria = feature.get("geometry") or {}
        mudados += corrige_geometria(geometria)
    return mudados


def confere(colecao) -> list[str]:
    """Lista os anéis ainda na orientação errada. Vazio = arquivo correto."""
    problemas = []
    for feature in colecao.get("features", []):
        codigo = (feature.get("properties") or {}).get("codarea", "?")
        geometria = feature.get("geometry") or {}
        tipo = geometria.get("type")
        if tipo == "Polygon":
            poligonos = [geometria.get("coordinates") or []]
        elif tipo == "MultiPolygon":
            poligonos = geometria.get("coordinates") or []
        else:
            continue
        for p, poligono in enumerate(poligonos):
            for i, anel in enumerate(poligono):
                externo = i == 0
                if horario(anel) != externo:
                    sentido = "anti-horário" if externo else "horário"
                    papel = "externo" if externo else "buraco"
                    problemas.append(
                        f"codarea {codigo}, polígono {p}, anel {i} "
                        f"({papel}) está {sentido}")
    return problemas


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Orienta os anéis da malha para o d3/Plotly")
    ap.add_argument("--arquivo", default=str(CAMINHO_PADRAO),
                    help=f"geojson a corrigir (padrão: {CAMINHO_PADRAO})")
    ap.add_argument("--conferir", action="store_true",
                    help="só confere e informa, sem gravar")
    args = ap.parse_args()

    caminho = Path(args.arquivo)
    if not caminho.is_file():
        print(f"ERRO: não encontrei {caminho}", file=sys.stderr)
        return 1

    with caminho.open(encoding="utf-8") as fh:
        colecao = json.load(fh)

    antes = confere(colecao)
    if args.conferir:
        if antes:
            print(f"{len(antes)} anel(is) na orientação errada:")
            for problema in antes[:20]:
                print(f"  {problema}")
            return 1
        print("todos os anéis já estão na orientação do d3/Plotly.")
        return 0

    if not antes:
        print("nada a corrigir: o arquivo já está na orientação do d3/Plotly.")
        return 0

    mudados = corrige(colecao)
    restantes = confere(colecao)
    if restantes:
        print("ERRO: sobraram anéis errados depois da correção:",
              file=sys.stderr)
        for problema in restantes[:10]:
            print(f"  {problema}", file=sys.stderr)
        return 1

    # grava no lugar, no mesmo estilo compacto do arquivo do IBGE
    with caminho.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(colecao, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")

    print(f"{mudados} anel(is) reorientado(s) em {caminho}.")
    print("Externos agora no sentido horário; buracos, anti-horário.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
