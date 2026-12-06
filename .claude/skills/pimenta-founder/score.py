#!/usr/bin/env python3
"""pimenta-founder: pontuacao ponderada e caminho ate a meta de receita.

Uso: python3 score.py pontuacao.json [--out ranking.md]
So biblioteca padrao. Campo em falta = erro, nunca um valor por omissao.
"""
import argparse
import json
import sys

PESOS = {
    "demanda": 25,
    "distribuicao": 20,
    "margem": 15,
    "autonomia": 15,
    "diferenciacao": 10,
    "recursos": 10,
    "regulacao": 5,
}
ECONOMIA = [
    "preco_anual_por_cliente",   # EUR por cliente por ano (ARPA)
    "margem_bruta",              # 0..1
    "churn_mensal",              # 0..1, clientes perdidos por mes
    "cac",                       # EUR para adquirir um cliente
    "colaboradores_na_meta",     # pessoas necessarias a receita-meta
    "evidencia_real",            # true so com dinheiro/LOI/pre-encomenda real
]
MARGEM_MIN = 0.70
LTV_CAC_MIN = 3.0
PESSOAS_POR_MILHAO_MAX = 1.0


class Erro(Exception):
    pass


def num(d, k, ctx, lo=None, hi=None):
    if k not in d:
        raise Erro(f"{ctx}: falta o campo '{k}'")
    v = d[k]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise Erro(f"{ctx}: '{k}' tem de ser numero")
    if lo is not None and v < lo or hi is not None and v > hi:
        raise Erro(f"{ctx}: '{k}'={v} fora de [{lo}, {hi}]")
    return float(v)


def avaliar(op, meta, anos):
    nome = op.get("nome") or "?"
    ctx = f"oportunidade '{nome}'"
    notas = op.get("notas")
    if not isinstance(notas, dict):
        raise Erro(f"{ctx}: falta 'notas'")
    total = sum(num(notas, k, ctx, 0, 10) * p for k, p in PESOS.items()) / 10
    eco = op.get("economia")
    if not isinstance(eco, dict):
        raise Erro(f"{ctx}: falta 'economia'")
    for k in ECONOMIA:
        if k not in eco:
            raise Erro(f"{ctx}: falta economia.'{k}'")
    if not isinstance(eco["evidencia_real"], bool):
        raise Erro(f"{ctx}: economia.evidencia_real tem de ser true/false")
    arpa = num(eco, "preco_anual_por_cliente", ctx, 1)
    mb = num(eco, "margem_bruta", ctx, 0, 1)
    churn = num(eco, "churn_mensal", ctx, 0, 1)
    cac = num(eco, "cac", ctx, 0)
    pessoas = num(eco, "colaboradores_na_meta", ctx, 0)

    clientes = meta / arpa
    # Novos clientes brutos por mes para atingir a base em `anos` anos,
    # repondo o churn medio da base (aproximacao linear, conservadora).
    meses = anos * 12
    novos_mes = clientes / meses + churn * clientes / 2
    ltv = (arpa / 12) * mb / churn if churn > 0 else float("inf")
    ltv_cac = ltv / cac if cac > 0 else float("inf")
    payback = cac / ((arpa / 12) * mb) if mb > 0 else float("inf")
    pessoas_m = pessoas / (meta / 1e6)

    alertas = []
    if mb < MARGEM_MIN:
        alertas.append(f"margem bruta {mb:.0%} < {MARGEM_MIN:.0%}")
    if ltv_cac < LTV_CAC_MIN:
        alertas.append(f"LTV/CAC {ltv_cac:.1f} < {LTV_CAC_MIN:.0f}")
    if pessoas_m > PESSOAS_POR_MILHAO_MAX:
        alertas.append(f"{pessoas_m:.2f} pessoas por EUR 1M > {PESSOAS_POR_MILHAO_MAX:.0f}")
    if notas["demanda"] > 5 and not eco["evidencia_real"]:
        alertas.append("nota de demanda > 5 sem evidencia real")
    return {
        "nome": nome, "nota": total, "clientes": clientes, "novos_mes": novos_mes,
        "ltv": ltv, "ltv_cac": ltv_cac, "payback": payback, "pessoas_m": pessoas_m,
        "alertas": alertas, "evidencia_real": eco["evidencia_real"],
    }


def eur(x):
    return "inf" if x == float("inf") else f"{x:,.0f}".replace(",", ".")


def relatorio(res, meta, anos):
    res = sorted(res, key=lambda r: (not r["alertas"], r["nota"]), reverse=True)
    linhas = [
        f"# Ranking pimenta-founder",
        "",
        f"Meta: EUR {eur(meta)}/ano em {anos:g} anos. Calculado por score.py; nao editar a mao.",
        "",
        "| # | oportunidade | nota (0-100) | clientes na meta | novos/mes | LTV/CAC | payback CAC (meses) | evidencia real | alertas |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(res, 1):
        lc = "inf" if r["ltv_cac"] == float("inf") else f"{r['ltv_cac']:.1f}"
        pb = "inf" if r["payback"] == float("inf") else f"{r['payback']:.1f}"
        linhas.append(
            f"| {i} | {r['nome']} | {r['nota']:.1f} | {eur(r['clientes'])} | {eur(r['novos_mes'])} "
            f"| {lc} | {pb} | {'sim' if r['evidencia_real'] else 'nao'} | {'; '.join(r['alertas']) or '-'} |"
        )
    linhas += ["", "Oportunidades com alertas ficam abaixo das que passam os filtros duros, qualquer que seja a nota.", ""]
    return "\n".join(linhas)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ficheiro")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        with open(a.ficheiro, encoding="utf-8") as f:
            dados = json.load(f)
        meta = num(dados, "meta_receita_anual", "ficheiro", 1)
        anos = num(dados, "anos_ate_meta", "ficheiro", 0.5)
        ops = dados.get("oportunidades")
        if not isinstance(ops, list) or not ops:
            raise Erro("ficheiro: 'oportunidades' tem de ser lista nao vazia")
        md = relatorio([avaliar(o, meta, anos) for o in ops], meta, anos)
    except (Erro, json.JSONDecodeError, OSError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
