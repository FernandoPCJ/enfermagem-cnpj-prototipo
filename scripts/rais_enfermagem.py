"""
RAIS 2025 - vinculos de enfermagem (OBEnf)

Le os arquivos RAIS_VINC_PUB_*.7z direto (sem descompactar no disco), separa
os vinculos de enfermagem pelo CBO e gera tabelas AGREGADAS em CSV
(so contagens, medias e medianas; nenhum dado individual e gravado).

Uso (PowerShell):
  python rais_enfermagem.py --brutos C:\\Users\\Fernando\\dados_obenf\\05_rais\\brutos --saida C:\\Users\\Fernando\\dados_obenf\\05_rais\\agregados

Requisitos: Python 3.9+ (so biblioteca padrao) e 7-Zip instalado.
"""
import argparse, csv, glob, io, os, statistics, subprocess, sys, time, unicodedata
from collections import defaultdict

SEVEN_ZIP_PADRAO = r"C:\Program Files\7-Zip\7z.exe"

# ---------------- categorias de enfermagem (CBO 2002) ----------------
# 2235xx = Enfermeiros e afins | 3222xx = Tecnicos e auxiliares de enfermagem
TECNICOS = {"322205", "322210", "322215", "322220", "322245"}
AUXILIARES = {"322230", "322235", "322250"}

# Mesma regra do CBOS_EXCLUIDOS do cnes.py: codigo na familia, mas fora do
# recorte de enfermagem. Sai antes de qualquer categoria, inclusive de
# "Outros 3222".
CBOS_EXCLUIDOS = {
    "223570": "Perfusionista: opera circulacao extracorporea, formacao "
              "distinta da enfermagem",
}

def categoria(cbo):
    if cbo in CBOS_EXCLUIDOS:
        return None
    if cbo.startswith("2235"):
        return "Enfermeiro"
    if cbo in TECNICOS:
        return "Tecnico de enfermagem"
    if cbo in AUXILIARES:
        return "Auxiliar de enfermagem"
    if cbo.startswith("3222"):
        return "Outros 3222 (instrumentador etc.)"
    return None

# ---------------- rotulos (conferidos no RAIS_vinculos_layout2023a2025.xlsx) ----------------
SEXO = {"1": "Masculino", "2": "Feminino"}
RACA = {"1": "Indigena", "2": "Branca", "4": "Preta", "6": "Amarela", "8": "Parda",
        "9": "Nao identificado", "-1": "Ignorado"}
TIPO_VINC_GRUPO = {}
for c in ("10", "15", "20", "25"): TIPO_VINC_GRUPO[c] = "CLT prazo indeterminado"
for c in ("60", "65", "70", "75"): TIPO_VINC_GRUPO[c] = "CLT prazo determinado"
for c in ("30", "31", "35"): TIPO_VINC_GRUPO[c] = "Estatutario"
for c in ("95", "96", "97"): TIPO_VINC_GRUPO[c] = "Contrato temporario do setor publico (lei federal, estadual ou municipal)"
TIPO_VINC_GRUPO["90"] = "Contrato por prazo determinado"
TIPO_VINC_GRUPO.update({"50": "Temporario (Lei 6.019)", "55": "Aprendiz", "40": "Avulso", "80": "Diretor"})
NAT_JUR = {"1": "Administracao publica", "2": "Entidade empresarial", "3": "Entidade sem fins lucrativos",
           "4": "Pessoa fisica", "5": "Organizacao internacional"}
CAUSA_AFAST = {"10": "Acidente de trabalho tipico", "20": "Acidente de trabalho de trajeto",
               "30": "Doenca relacionada ao trabalho", "40": "Doenca nao relacionada ao trabalho",
               "50": "Licenca-maternidade", "60": "Servico militar", "70": "Licenca sem vencimento",
               "80": "Licenca com vencimento", "85": "Suspensao temporaria do contrato",
               "90": "Acidente/doenca do trabalho", "99": "Sem afastamento", "999": "Sem afastamento",
               "-1": "Ignorado"}
UF = {"11":"RO","12":"AC","13":"AM","14":"RR","15":"PA","16":"AP","17":"TO","21":"MA","22":"PI","23":"CE",
      "24":"RN","25":"PB","26":"PE","27":"AL","28":"SE","29":"BA","31":"MG","32":"ES","33":"RJ","35":"SP",
      "41":"PR","42":"SC","43":"RS","50":"MS","51":"MT","52":"GO","53":"DF"}

def faixa_idade(i):
    if i is None: return "Ignorada"
    if i < 18: return "Ate 17"
    if i < 25: return "18 a 24"
    if i < 30: return "25 a 29"
    if i < 40: return "30 a 39"
    if i < 50: return "40 a 49"
    if i < 60: return "50 a 59"
    return "60 ou mais"

def faixa_horas(h):
    if h is None: return "Ignorada"
    if h <= 20: return "Ate 20 h"
    if h <= 30: return "21 a 30 h"
    if h <= 36: return "31 a 36 h"
    if h <= 40: return "37 a 40 h"
    return "41 a 44 h"

# ---------------- utilitarios ----------------
def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace('"', "").split())

COLUNAS = {  # nome interno -> trecho do nome no cabecalho (normalizado)
    "cbo": "cbo 2002 ocupacao", "ativo": "ind vinculo ativo 31/12", "idade": "idade",
    "sexo": "sexo", "raca": "raca cor", "horas": "qtd hora contr", "rem_dez": "vl rem dezembro nom",
    "rem_media": "vl rem media nom", "tipo_vinc": "tipo vinculo", "nat_jur": "natureza juridica",
    "causa1": "causa afastamento 1", "dias_afast": "qtd dias afastamento",
    "mun_trab": "municipio trab", "mun": "municipio - codigo", "abandonado": "ind vinculo abandonado",
    "mes_deslig": "mes desligamento", "intermitente": "ind trabalho intermitente", "parcial": "ind trabalho parcial",
}

def mapear_colunas(cabecalho):
    h = [norm(c) for c in cabecalho]
    idx = {}
    for chave, trecho in COLUNAS.items():
        achou = [i for i, c in enumerate(h) if c.startswith(trecho)] or [i for i, c in enumerate(h) if trecho in c]
        if chave == "idade":
            achou = [i for i, c in enumerate(h) if c == "idade"]
        if not achou:
            sys.exit(f"ERRO: coluna '{trecho}' nao encontrada no cabecalho. Mande o cabecalho para revisao.")
        idx[chave] = achou[0]
    return idx

def num(s):
    s = s.strip().strip('"').strip()
    if not s: return None
    try: return float(s.replace(",", "."))
    except ValueError: return None

def cod(s):
    s = s.strip().strip('"').strip()
    if s.isdigit():
        return s.lstrip("0") or "0"
    return s

def separador(cabecalho):
    """Descobre se o arquivo usa virgula ou ponto e virgula.

    O layout do MTE diz ";" na primeira linha, mas os arquivos de 2025 vem com
    ",". Em vez de fixar um dos dois, conta na linha de cabecalho: ela tem 61
    separadores e nenhum valor livre, entao a contagem nao tem como enganar.
    """
    return ";" if cabecalho.count(";") > cabecalho.count(",") else ","


def abrir_linhas(caminho, seven_zip):
    """Gera as linhas de texto do arquivo (7z via stdout do 7-Zip, ou texto ja extraido)."""
    if caminho.lower().endswith(".7z"):
        p = subprocess.Popen([seven_zip, "e", "-so", caminho], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        yield from io.TextIOWrapper(p.stdout, encoding="cp1252", errors="replace", newline="")
        p.wait()
        if p.returncode not in (0, None):
            sys.exit(f"ERRO: 7-Zip falhou ao ler {caminho} (codigo {p.returncode}).")
    else:
        with open(caminho, encoding="cp1252", errors="replace", newline="") as f:
            yield from f

# ---------------- processamento ----------------
def processar(arquivos, seven_zip):
    cont = defaultdict(int)                 # (tabela, chaves...) -> contagem
    soma = defaultdict(float)
    rem = defaultdict(list)                 # (recorte...) -> remuneracoes de dezembro (ativos)
    idades = defaultdict(list)
    controle = defaultdict(int)
    for arq in arquivos:
        t0 = time.time(); lidas = 0; enf = 0
        linhas = abrir_linhas(arq, seven_zip)
        cab_bruto = next(linhas)
        sep = separador(cab_bruto)
        cab = next(csv.reader([cab_bruto], delimiter=sep))
        ix = mapear_colunas(cab)
        # o filtro rapido usa o mesmo separador do arquivo; a variante com
        # aspas cobre o campo citado ("223505")
        marcas = (sep + "2235", sep + "3222", '"2235', '"3222')
        for linha in linhas:
            lidas += 1
            if not any(m in linha for m in marcas):
                continue  # filtro rapido antes de ler a linha inteira
            r = next(csv.reader([linha], delimiter=sep))
            if len(r) < len(cab): continue
            cbo = r[ix["cbo"]].strip().strip('"').strip()
            cat = categoria(cbo)
            if cat is None: continue
            if cod(r[ix["abandonado"]]) == "1":
                controle["abandonados_excluidos", cat] += 1
                continue
            enf += 1
            ativo = cod(r[ix["ativo"]]) == "1"
            mun = r[ix["mun_trab"]].strip().strip('"')
            if not mun[:2] in UF: mun = r[ix["mun"]].strip().strip('"')
            uf = UF.get(mun[:2], "Ignorada")
            cont["vinculos_ano", cat, uf] += 1
            if not ativo:
                if cod(r[ix["mes_deslig"]]) not in ("0", ""):
                    cont["desligados_ano", cat, uf] += 1
                continue
            # ---- daqui para baixo: so vinculos ativos em 31/12 ----
            cont["ativos", cat, uf] += 1
            i = num(r[ix["idade"]]); i = int(i) if i is not None else None
            if i is not None: idades[cat].append(i)
            cont["idade", cat, faixa_idade(i)] += 1
            sx = SEXO.get(cod(r[ix["sexo"]]), "Ignorado")
            rc = RACA.get(cod(r[ix["raca"]]), "Ignorado")
            cont["sexo", cat, sx] += 1
            cont["raca", cat, rc] += 1
            h = num(r[ix["horas"]])
            cont["horas", cat, faixa_horas(h)] += 1
            if h: soma["horas_soma", cat] += h; cont["horas_n", cat] += 1
            tv_cod = cod(r[ix["tipo_vinc"]])
            cont["tipo_vinculo", cat, TIPO_VINC_GRUPO.get(tv_cod, f"Outro (codigo {tv_cod})"), tv_cod] += 1
            nj = r[ix["nat_jur"]].strip().strip('"')
            cont["natureza", cat, NAT_JUR.get(nj[:1], "Ignorada") if nj != "9999" else "Ignorada"] += 1
            if cod(r[ix["intermitente"]]) == "1": cont["intermitente", cat] += 1
            if cod(r[ix["parcial"]]) == "1": cont["parcial", cat] += 1
            c1 = cod(r[ix["causa1"]]); d = num(r[ix["dias_afast"]]) or 0
            rot = CAUSA_AFAST.get(c1, f"Outra causa (codigo {c1})")
            cont["afast", cat, rot] += 1
            soma["afast_dias", cat, rot] += d
            v = num(r[ix["rem_dez"]])
            if v and v > 0:
                for chave in [(cat,), (cat, "sexo", sx), (cat, "raca", rc), (cat, "uf", uf),
                              (cat, "sexo_raca", f"{sx} / {rc}")]:
                    rem[chave].append(v)
        dt = time.time() - t0
        print(f"{os.path.basename(arq)}: {lidas:,} linhas lidas, {enf:,} vinculos de enfermagem ({dt/60:.1f} min)".replace(",", "."))
        controle["linhas_lidas"] += lidas
    return cont, soma, rem, idades, controle

# ---------------- saida ----------------
def gravar(nome, cab, linhas, saida):
    with open(os.path.join(saida, nome), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";"); w.writerow(cab); w.writerows(linhas)

def pct(a, b): return round(100 * a / b, 2) if b else ""

def exportar(cont, soma, rem, idades, controle, saida):
    os.makedirs(saida, exist_ok=True)
    cats = sorted({k[1] for k in cont if k[0] == "ativos"})
    tot = {c: sum(v for k, v in cont.items() if k[0] == "ativos" and k[1] == c) for c in cats}

    ufs = sorted({k[2] for k in cont if k[0] == "vinculos_ano"})
    gravar("01_vinculos_por_uf.csv", ["categoria", "uf", "ativos_31_12", "vinculos_no_ano", "desligados_no_ano"],
           [[c, u, cont["ativos", c, u], cont["vinculos_ano", c, u], cont["desligados_ano", c, u]] for c in cats for u in ufs
            if cont["vinculos_ano", c, u]], saida)

    def dist(tabela, arquivo, nome_col):
        linhas = []
        for c in cats:
            itens = sorted((k[2], v) for k, v in cont.items() if k[0] == tabela and k[1] == c)
            for rot, v in itens: linhas.append([c, rot, v, pct(v, tot[c])])
        gravar(arquivo, ["categoria", nome_col, "ativos_31_12", "pct_da_categoria"], linhas, saida)

    dist("idade", "02_faixa_etaria.csv", "faixa_etaria")
    gravar("02b_idade_resumo.csv", ["categoria", "idade_media", "idade_mediana"],
           [[c, round(statistics.mean(idades[c]), 1), statistics.median(idades[c])] for c in cats if idades[c]], saida)
    dist("sexo", "03_sexo.csv", "sexo")
    dist("raca", "04_raca_cor.csv", "raca_cor")
    dist("horas", "05_horas_contratadas.csv", "faixa_horas_semanais")
    gravar("05b_horas_media.csv", ["categoria", "horas_semanais_media"],
           [[c, round(soma["horas_soma", c] / cont["horas_n", c], 1)] for c in cats if cont["horas_n", c]], saida)
    dist("natureza", "06_natureza_juridica.csv", "natureza_juridica")

    linhas = []
    for c in cats:
        for k, v in sorted(((k, v) for k, v in cont.items() if k[0] == "tipo_vinculo" and k[1] == c), key=lambda x: (x[0][2], x[0][3])):
            linhas.append([c, k[2], k[3], v, pct(v, tot[c])])
    gravar("07_tipo_vinculo.csv", ["categoria", "grupo", "codigo_rais", "ativos_31_12", "pct_da_categoria"], linhas, saida)
    gravar("07b_intermitente_parcial.csv", ["categoria", "trabalho_intermitente", "trabalho_parcial", "pct_intermitente", "pct_parcial"],
           [[c, cont["intermitente", c], cont["parcial", c], pct(cont["intermitente", c], tot[c]), pct(cont["parcial", c], tot[c])] for c in cats], saida)

    linhas = []
    for c in cats:
        for k, v in sorted((k, v) for k, v in cont.items() if k[0] == "afast" and k[1] == c):
            d = soma["afast_dias", c, k[2]]
            linhas.append([c, k[2], v, pct(v, tot[c]), int(d), round(d / v, 1) if v and k[2] != "Sem afastamento" else ""])
    gravar("08_afastamentos.csv", ["categoria", "causa_principal", "vinculos", "pct_da_categoria", "dias_afastados_total", "dias_medios"], linhas, saida)

    linhas = []
    for chave, vals in sorted(rem.items(), key=lambda x: tuple(map(str, x[0]))):
        if len(vals) < 30: continue  # nao publica recortes muito pequenos
        recorte, valor = (chave[1], chave[2]) if len(chave) == 3 else ("total", "")
        linhas.append([chave[0], recorte, valor, len(vals), round(statistics.mean(vals), 2), round(statistics.median(vals), 2)])
    gravar("09_remuneracao_dezembro.csv", ["categoria", "recorte", "grupo", "n_vinculos", "media_reais", "mediana_reais"], linhas, saida)

    gravar("00_controle.csv", ["item", "valor"],
           [["linhas_lidas_todas_ocupacoes", controle["linhas_lidas"]]] +
           [[f"abandonados_excluidos - {c}", controle["abandonados_excluidos", c]] for c in cats] +
           [[f"ativos_31_12 - {c}", tot[c]] for c in cats], saida)
    print("\nAtivos em 31/12 por categoria:")
    for c in cats: print(f"  {c}: {tot[c]:,}".replace(",", "."))
    print(f"\nTabelas gravadas em: {saida}")

def main():
    ap = argparse.ArgumentParser(description="RAIS - vinculos de enfermagem (agregados)")
    ap.add_argument("--brutos", required=True, help="pasta com os RAIS_VINC_PUB_*.7z")
    ap.add_argument("--saida", required=True, help="pasta onde gravar as tabelas")
    ap.add_argument("--7z", dest="seven_zip", default=SEVEN_ZIP_PADRAO, help="caminho do 7z.exe")
    a = ap.parse_args()
    arquivos = sorted(glob.glob(os.path.join(a.brutos, "RAIS_VINC_PUB_*.7z"))) or \
               sorted(glob.glob(os.path.join(a.brutos, "RAIS_VINC_PUB_*.COMT")) + glob.glob(os.path.join(a.brutos, "RAIS_VINC_PUB_*.txt")))
    if not arquivos: sys.exit("ERRO: nenhum arquivo RAIS_VINC_PUB_* encontrado na pasta --brutos.")
    if any(x.lower().endswith(".7z") for x in arquivos) and not os.path.exists(a.seven_zip):
        sys.exit(f"ERRO: 7-Zip nao encontrado em {a.seven_zip}. Use --7z com o caminho do 7z.exe.")
    print(f"{len(arquivos)} arquivo(s) para ler.\n")
    exportar(*processar(arquivos, a.seven_zip), a.saida)

if __name__ == "__main__":
    main()
