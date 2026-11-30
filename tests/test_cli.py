import requests

from optidieta import cli


def test_off_stage_stops_gracefully(monkeypatch, capsys):
    calls = []

    def limited(ean, *a, **k):
        calls.append(ean)
        raise requests.HTTPError("429 Too Many Requests")

    monkeypatch.setattr(cli.off, "fetch_label", limited)
    n = cli.fetch_labels([type("P", (), {"ean": e})() for e in ("1", "2", "3")], None, None, 0)
    assert n == 0 and calls == ["1"]
    assert "Open Food Facts" in capsys.readouterr().out


def test_recetas_resumen(tmp_path, monkeypatch, capsys):
    from optidieta import cli
    monkeypatch.setenv("OPTIDIETA_DATA", str(tmp_path))
    d = tmp_path / "revision_recetas"
    d.mkdir()
    (d / "muestra.csv").write_text("id;nombre;url;correcto;nota\na;A;u;sí;\nb;B;u;no;gramos\nc;C;u;;\n",
                                   encoding="utf-8")
    cli.main(["recetas", "--resumen"])
    assert "Revisadas 2, con error 1: tasa de error 50.0%" in capsys.readouterr().out
