"""Static, offline view of the same sanitized Lab Insights projection as the CLI."""

from html import escape


def _cell(value):
    if value is None:
        return "sem dado"
    return escape(str(value))


def _table(title, columns, rows):
    headings = "".join(f'<th scope="col">{label}</th>' for label in columns.values())
    body = "".join(
        "<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key in columns) + "</tr>"
        for row in rows
    )
    if not body:
        return f"<h2>{title}</h2><p>Sem registros.</p>"
    return (f"<h2>{title}</h2><div><table><thead><tr>{headings}</tr></thead>"
            f"<tbody>{body}</tbody></table></div>")


def render(data):
    """Render allowlisted fields only. A missing measurement is distinct from zero."""
    summary = data["metrics"]
    counts = {
        "applicable": "Aplicáveis", "verified": "Verificados", "passed": "Aprovados",
        "failed": "Falhas", "pending": "Pendentes", "scope_errors": "Erros de escopo",
        "interventions": "Intervenções", "unnecessary": "Chamadas extras",
        "latency_ms": "Latência (ms)", "tokens": "Tokens", "credits": "Créditos",
        "cost_usd": "Custo (USD)",
    }
    dimensions = {
        "layer": "Camada", "provider": "Provedor", "host": "Host", "sdk": "SDK",
        "requested": "Pedido", "model": "Modelo", "effort": "Esforço", "ide": "IDE", "extension": "Extensão",
        "profile": "Perfil", "catalog": "Catálogo",
    }
    matrix = ({**item, **item["metrics"]} for item in data["matrix"])
    pending = {
        "id": "Caso", "layer": "Camada", "host": "Host", "provider": "Provedor",
        "verdict": "Resultado", "reason": "Motivo", "next": "Próxima ação",
    }
    page = f"""<!doctype html>
<html lang="pt-BR"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AAG Lab · Insights</title>
<style>
body{{font:1rem/1.5 system-ui;margin:4%;color:#152c3e;background:#f5f8fb}}
h1,h2{{line-height:1.2}} h2{{margin-top:2rem;font-size:1.2rem}}
div{{overflow:auto}}table{{border-collapse:collapse;background:white}}
th,td{{padding:.6rem .9rem;text-align:left;white-space:nowrap;border-bottom:1px solid #dfebed}}
th{{background:#154b55;color:white}}tr:nth-child(even){{background:#eff6f7}}
</style>
<main><h1>AAG Lab · Insights</h1>
<p>Campanha <bdi>{_cell(data['id'])}</bdi> · {_cell(data['state'])}</p>
{_table('Resumo da campanha', counts, [summary])}
<p>Confira a cobertura e o estado antes de concluir. Uma medida ausente permanece sem dado.</p>
{_table('Pendências e próxima ação', pending, data['exceptions'])}
{_table('Resultados por combinação', dimensions | counts, matrix)}
</main></html>"""
    # Keep redirected HTML portable across native console encodings.
    return page.encode("ascii", "xmlcharrefreplace").decode("ascii")
