"""Recetas en bruto de sus fuentes: Canal Salut y recetarios PDF de la ASPCAT, y RecetasDeLaAbuela.

Lo que sale de aquí es el texto de la fuente (en catalán o castellano) sin normalizar; `normalizar.py` lo pasa a
gramos por ración de alimentos genéricos.
"""

import hashlib
import html
import json
import re
import subprocess
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import requests

from optidieta.fsutil import write_atomic
from optidieta.textutil import norm

CANAL_SALUT = "https://canalsalut.gencat.cat"
SECCIONES = {  # sección de Canal Salut → (franja, tipo de plato)
    "primers-plats": ("comida", "primero"), "segons-plats": ("comida", "segundo"), "postres": ("merienda", "postre"),
}
SECCION_URL = CANAL_SALUT + "/ca/vida-saludable/alimentacio/receptes-saludables/{}/"
_UA = {"User-Agent": "Mozilla/5.0 (optidieta; recetario académico)"}

# Recetarios PDF enlazados desde Canal Salut (receptes saludables). El de legumbres está en scientiasalut, que pide
# un reto anti-bots: si no se descarga, se deja el PDF a mano en la caché con su nombre (legumbres.pdf).
RECETARIOS: dict[str, str] = {
    "hivern": "http://codinucat.cat/docu/2021/receptes_hivern_Codinucat.pdf",
    "estiu": "http://www.codinucat.cat/docu/2020/RECEPTES_2020.pdf",
    "facils": CANAL_SALUT + "/web/.content/_Vida_saludable/Alimentacio/receptes-saludables/enllacos/"
                            "24receptes_facils.pdf",
    "intercultural": CANAL_SALUT + "/web/.content/_Vida_saludable/Alimentacio/receptes-saludables/enllacos/"
                                   "receptari-comunitari-intercultural.pdf",
    "legumbres": "https://scientiasalut.gencat.cat/handle/11351/12190",
}
# los dos de temporada son del Col·legi de Dietistes-Nutricionistes de Catalunya, enlazados por la ASPCAT
AUTORIA = {"hivern": "CoDiNuCat", "estiu": "CoDiNuCat"}


@dataclass(frozen=True)
class RecetaBruta:
    id: str
    fuente: str
    url: str
    adaptada_de: str
    nombre: str
    raciones: int | None
    ingredientes: tuple[str, ...]
    pasos: tuple[str, ...]
    duracion_min: int | None
    franja_fuente: str
    valoracion: float | None
    tipo_fuente: str = ""  # tipo de plato si la fuente lo dice (sección, "Entrante"…)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(s)).strip("-")


# ---------- Canal Salut ----------

class _Cuerpo(HTMLParser):
    """Recoge, dentro del div principal de la receta, los títulos en negrita y los elementos de lista."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.titulo = ""
        self.partes: list[tuple[str, str]] = []  # ("titulo" | "ul" | "ol" | "p", texto)
        self._h1 = False
        self._dentro = 0
        self._listas: list[str] = []
        self._buf: list[str] | None = None
        self._tipo = ""
        self._cierre = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h1" and "NG-menu__title" in (a.get("class") or ""):
            self._h1 = True
        if tag == "div" and a.get("data-crawling") == "principal-body":
            self._dentro = 1
            return
        if not self._dentro:
            return
        if tag == "div":
            self._dentro += 1
        elif tag in ("ul", "ol"):
            self._listas.append(tag)
        elif tag == "li":
            self._buf, self._tipo, self._cierre = [], self._listas[-1] if self._listas else "ul", "li"
        elif tag in ("strong", "b") and self._buf is not None and self._tipo == "p":
            self._tipo = "titulo"  # párrafo con negrita: es un encabezado ("Ingredients per a 4 persones")
        elif tag in ("strong", "b", "p") and self._buf is None:
            self._buf, self._tipo, self._cierre = [], "titulo" if tag != "p" else "p", tag

    def handle_endtag(self, tag):
        if tag == "h1":
            self._h1 = False
        if not self._dentro:
            return
        if tag == "div":
            self._dentro -= 1
        elif tag in ("ul", "ol") and self._listas:
            self._listas.pop()
        elif tag == self._cierre and self._buf is not None:
            texto = " ".join("".join(self._buf).split())
            if texto:
                self.partes.append((self._tipo, texto))
            self._buf = None

    def handle_data(self, data):
        if self._h1:
            self.titulo += data
        if self._dentro and self._buf is not None:
            self._buf.append(data)


_NUMEROS = {"un": 1, "una": 1, "dos": 2, "dues": 2, "tres": 3, "quatre": 4, "cinc": 5, "sis": 6, "set": 7,
            "vuit": 8, "nou": 9, "deu": 10}
_RACIONES = re.compile(r"per a (\d+|" + "|".join(_NUMEROS) + r")\b[\w\s-]*?\b(?:persones|persona|racions)", re.I)


def _raciones(texto: str) -> int | None:
    m = _RACIONES.search(texto)
    if not m:
        return None
    n = m.group(1).lower()
    return int(n) if n.isdigit() else _NUMEROS[n]


def parse_canal_salut(page: str, url: str, franja: str = "", tipo_plato: str = "") -> RecetaBruta:
    p = _Cuerpo()
    p.feed(page)
    nombre = " ".join(p.titulo.split())
    if not nombre:
        m = re.search(r'<meta property="og:title" content="([^"]*)"', page)
        nombre = html.unescape(m.group(1)) if m else ""
    ingredientes: list[str] = []
    pasos: list[str] = []
    raciones = None
    zona = "ingredientes"
    for tipo, texto in p.partes:
        if tipo == "titulo":
            t = norm(texto)
            if t.startswith("elaboracio") or t.startswith("preparacio"):
                zona = "pasos"
            elif t.startswith("comentari") or t.startswith("proposta"):
                zona = "fin"
            if raciones is None:
                raciones = _raciones(texto)
            continue
        if zona == "ingredientes" and tipo in ("ul", "ol"):
            ingredientes.append(texto)
        elif zona == "pasos" and tipo in ("ul", "ol", "p"):
            pasos.append(texto)
    return RecetaBruta(id=f"aspcat:{url.rstrip('/').rsplit('/', 1)[-1]}", fuente="canalsalut", url=url,
                       adaptada_de="ASPCAT", nombre=nombre, raciones=raciones, ingredientes=tuple(ingredientes),
                       pasos=tuple(pasos), duracion_min=None, franja_fuente=franja, valoracion=None,
                       tipo_fuente=tipo_plato)


def canal_salut_enlaces(session=None) -> list[tuple[str, tuple[str, str]]]:
    """(url, (franja, tipo de plato)) de las recetas de las tres secciones de Canal Salut."""
    s = session or requests
    out: dict[str, tuple[str, str]] = {}
    for seccion, franja in SECCIONES.items():
        r = s.get(SECCION_URL.format(seccion), headers=_UA, timeout=60)
        r.raise_for_status()
        for href in re.findall(r'href="([^"]*/detalls/article/[^"]+)"', r.text):
            out.setdefault(href if href.startswith("http") else CANAL_SALUT + href, franja)
    return list(out.items())


def fetch_canal_salut(cache_dir: Path, session=None, delay: float = 1.0) -> list[RecetaBruta]:
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    s = session or requests
    out = []
    for url, franja in canal_salut_enlaces(s):
        f = cache / f"{url.rstrip('/').rsplit('/', 1)[-1]}.html"
        if not f.exists():
            r = s.get(url, headers=_UA, timeout=60)
            r.raise_for_status()
            write_atomic(f, r.content)
            time.sleep(delay)
        out.append(parse_canal_salut(f.read_text(encoding="utf-8"), url, *franja))
    return out


# ---------- recetarios PDF ----------

SCHEMA_TROZO = {"type": "object", "properties": {"recetas": {"type": "array", "items": {
    "type": "object", "properties": {
        "nombre": {"type": "string"},
        "raciones": {"type": ["integer", "null"], "description": "comensales o raciones si el texto lo dice"},
        "ingredientes": {"type": "array", "items": {"type": "string"}},
        "pasos": {"type": "array", "items": {"type": "string"}}},
    "required": ["nombre", "raciones", "ingredientes", "pasos"]}}}, "required": ["recetas"]}
PROMPT_TROZO = """Este es un trozo de un recetario en PDF pasado a texto; las columnas pueden venir mezcladas.
Devuelve las recetas completas que contiene: nombre, raciones (si lo dice: "per a 4 persones" → 4; si no, null),
cada ingrediente tal como está escrito (una línea por ingrediente, uniendo las que el PDF partió) y los pasos de
la elaboración en orden. Copia el texto en su idioma original, sin traducir ni resumir. No inventes nada.
Ignora índices, comentarios, propuestas de menú y recetas que empiezan o acaban fuera del trozo (si les faltan
los ingredientes o los pasos).

{texto}"""


def claude_texto_cmd(prompt: str, schema: dict, model: str = "haiku", system: str = "") -> list[str]:
    """Llamada mínima sin herramientas: el texto va en el prompt."""
    cmd = ["claude", "-p", prompt, "--model", model, "--tools", "", "--output-format", "json",
           "--json-schema", json.dumps(schema), "--no-session-persistence", "--strict-mcp-config",
           "--disable-slash-commands", "--setting-sources", ""]
    return cmd + (["--system-prompt", system] if system else [])


def run_claude(cmd: list[str]) -> dict:
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"claude salió con {r.returncode}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def _trozos(texto: str, n: int, solape: int) -> list[str]:
    """Trozos de unos `n` caracteres cortados en saltos de línea, cada uno empezando `solape` antes del final del
    anterior para que una receta partida salga entera en alguno de los dos."""
    out, i = [], 0
    while i < len(texto):
        fin = len(texto) if i + n >= len(texto) else texto.rfind("\n", i + n // 2, i + n) + 1 or i + n
        out.append(texto[i:fin])
        if fin >= len(texto):
            break
        i = max(texto.rfind("\n", i, fin - solape) + 1, i + 1)
    return out


def trocear_recetario(texto: str, nombre: str, cache_dir: Path, run=run_claude, model: str = "haiku",
                      trozo: int = 8000, solape: int = 1500) -> list[RecetaBruta]:
    """Recetas de un recetario ya pasado a texto. Caché por trozo (nombre + hash del texto)."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    mejores: dict[str, RecetaBruta] = {}
    for k, t in enumerate(_trozos(texto, trozo, solape)):
        f = cache / f"{nombre}_{k:03d}_{hashlib.sha1(t.encode()).hexdigest()[:8]}.json"
        if f.exists():
            res = json.loads(f.read_text(encoding="utf-8"))
        else:
            res = run(claude_texto_cmd(PROMPT_TROZO.format(texto=t), SCHEMA_TROZO, model))
            if res.get("is_error") or "structured_output" not in res:
                raise RuntimeError(f"respuesta sin datos para {nombre} trozo {k}: {str(res.get('result'))[:200]}")
            write_atomic(f, json.dumps(res, ensure_ascii=False))
        for d in res["structured_output"]["recetas"]:
            if not d.get("nombre") or not d.get("ingredientes") or not d.get("pasos"):
                continue
            r = RecetaBruta(id=f"{nombre}:{slug(d['nombre'])}", fuente=f"receptari:{nombre}",
                            url=RECETARIOS.get(nombre, ""), adaptada_de=AUTORIA.get(nombre, "ASPCAT"),
                            nombre=" ".join(d["nombre"].split()), raciones=d.get("raciones"),
                            ingredientes=tuple(d["ingredientes"]), pasos=tuple(d["pasos"]), duracion_min=None,
                            franja_fuente="", valoracion=None)
            previa = mejores.get(r.id)
            if previa is None or len(r.ingredientes) + len(r.pasos) > len(previa.ingredientes) + len(previa.pasos):
                mejores[r.id] = r
    return list(mejores.values())


def fetch_recetarios(cache_dir: Path, run=run_claude, model: str = "haiku", session=None) -> list[RecetaBruta]:
    """Descarga los PDF (los que se dejen; el que falle se avisa y se salta), los pasa a texto y los trocea."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    s = session or requests
    out: list[RecetaBruta] = []
    for nombre, url in RECETARIOS.items():
        pdf, txt = cache / f"{nombre}.pdf", cache / f"{nombre}.txt"
        if not pdf.exists():
            try:
                r = s.get(url, headers=_UA, timeout=120)
                r.raise_for_status()
                if not r.content.startswith(b"%PDF"):
                    raise ValueError("no es un PDF")
                write_atomic(pdf, r.content)
            except (requests.RequestException, ValueError) as e:
                print(f"  recetario {nombre}: no se pudo descargar ({e}); déjalo a mano en {pdf}", flush=True)
                continue
        if not txt.exists():
            subprocess.run(["pdftotext", "-layout", str(pdf), str(txt)], check=True, capture_output=True)
        out += trocear_recetario(txt.read_text(encoding="utf-8"), nombre, cache / "trozos", run=run, model=model)
    return out


# ---------- RecetasDeLaAbuela ----------

ABUELA_URL = "https://huggingface.co/datasets/somosnlp/RecetasDeLaAbuela/resolve/main/recetasdelaabuela.csv"
_TIPO_TIEMPO = {"entrante": "primero", "acompanamiento": "guarnicion", "postre": "postre", "desayuno": "desayuno",
                "merienda": "desayuno"}  # "plato principal" y "cena": único o segundo, lo decide el clasificador
_TIEMPO = {"desayuno": "desayuno", "merienda": "merienda", "plato principal": "comida", "entrante": "comida",
           "acompanamiento": "comida", "cena": "comida", "postre": "postre"}
# valoración ajustada: media bayesiana con 3 votos ficticios de 4,0 (un 5 con un voto no gana a un 4,7 con 30)
_PRIOR_VOTOS, _PRIOR_MEDIA = 3, 4.0


def fetch_abuela(cache_dir: Path, session=None) -> Path:
    f = Path(cache_dir) / "abuela.csv"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = (session or requests).get(ABUELA_URL, timeout=300)
        r.raise_for_status()
        write_atomic(f, r.content)
    return f


def duracion_min(s: str) -> int | None:
    m = re.fullmatch(r"\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*", s or "")
    if not m or not (m.group(1) or m.group(2)):
        return None
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def _partir_comas(s: str) -> list[str]:
    """Parte por comas que no estén entre paréntesis."""
    out: list[str] = []
    buf: list[str] = []
    nivel = 0
    for c in s:
        nivel += (c == "(") - (c == ")")
        if c == "," and nivel <= 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(c)
    out.append("".join(buf))
    return [" ".join(x.split()) for x in out if x.strip()]


def _lista(s: str) -> list[str] | None:
    """Elementos de una lista escrita como literal de Python ("['a', 'b']"); None si no lo es."""
    if not s.lstrip().startswith("["):
        return None
    items = re.findall(r"""'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)\"""", s)
    return [" ".join((a or b).replace("\\'", "'").split()) for a, b in items if (a or b).strip()]


def _pasos(s: str) -> list[str]:
    lista = _lista(s)
    if lista is not None:
        return [re.sub(r"^\d+\s*[.-]?\s*", "", p) for p in lista]
    partes = re.split(r"(?:^|,)\s*Paso\s+\d+\s*[.:-]?\s*", s)
    return [" ".join(p.split()).rstrip(",").strip() for p in partes if p.strip(" ,")]


def _raciones_abuela(comensales: str, porciones: str) -> int | None:
    for s in (comensales, porciones):
        m = re.fullmatch(r"\s*(\d+)(?:\s*comensal(?:es)?)?\s*", s or "")
        if m:
            return int(m.group(1))
    return None


def _valoracion(s: str) -> float | None:
    m = re.search(r"([\d,.]+)\s*\((\d+)\s*voto", s or "")
    if not m:
        return None
    media, votos = float(m.group(1).replace(",", ".")), int(m.group(2))
    return (media * votos + _PRIOR_MEDIA * _PRIOR_VOTOS) / (votos + _PRIOR_VOTOS)


def load_abuela(path: Path) -> list[RecetaBruta]:
    import pandas as pd

    d = pd.read_csv(path, dtype=str, keep_default_na=False)
    d = d[d["Pais"].str.strip() == "España"]
    out = []
    for r in d.to_dict("records"):
        ing = _lista(r["Ingredientes"])
        out.append(RecetaBruta(
            id=f"abuela:{r['Id']}", fuente="abuela", url=r["URL"], adaptada_de="",
            nombre=" ".join(r["Nombre"].split()), raciones=_raciones_abuela(r["Comensales"], r["Porciones"]),
            ingredientes=tuple(ing if ing is not None else _partir_comas(r["Ingredientes"])),
            pasos=tuple(_pasos(r["Pasos"])), duracion_min=duracion_min(r["Duracion"]),
            franja_fuente=_TIEMPO.get(norm(r["Tiempo"]), ""), valoracion=_valoracion(r["Valoracion y Votos"]),
            tipo_fuente=_TIPO_TIEMPO.get(norm(r["Tiempo"]), "")))
    return out


# ---------- preselección ----------

MAX_MIN, MAX_INGREDIENTES, MAX_ING_POSTRE = 90, 15, 6
FRANJAS_SIEMPRE = ("desayuno", "merienda")
_POSTRE_ELABORADO = re.compile(r"harina|azucar|masa|hojaldre|bizcocho|galleta|chocolate|nata|mantequilla|"
                               r"gelatina|leche condensada|caramelo|levadura")


def _es_aspcat(r: RecetaBruta) -> bool:
    return bool(r.adaptada_de)


def _postre_sencillo(r: RecetaBruta) -> bool:
    return len(r.ingredientes) <= MAX_ING_POSTRE and not any(_POSTRE_ELABORADO.search(norm(i))
                                                             for i in r.ingredientes)


def _clave(nombre: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", norm(nombre)).strip()


def preseleccionar(recetas: list[RecetaBruta], n: int) -> list[RecetaBruta]:
    """Las de la ASPCAT van todas (si tienen ingredientes y pasos) y primero; las demás pasan filtros de tiempo,
    tamaño y postres, y se ordenan por valoración. Duplicados por nombre: gana la ASPCAT (la de Canal Salut
    antes que la de un recetario), luego la mejor valorada."""
    validas = []
    for r in recetas:
        if not r.ingredientes or not r.pasos:
            continue
        if not _es_aspcat(r):
            if r.duracion_min is not None and r.duracion_min > MAX_MIN:
                continue
            if len(r.ingredientes) > MAX_INGREDIENTES or (r.duracion_min is None and r.raciones is None):
                continue
            if r.franja_fuente == "postre" and not _postre_sencillo(r):
                continue
        validas.append(r)

    def orden(r: RecetaBruta) -> tuple:
        return (not _es_aspcat(r), r.fuente != "canalsalut", -(r.valoracion or _PRIOR_MEDIA), r.id)

    mejores: dict[str, RecetaBruta] = {}
    for r in sorted(validas, key=orden):
        mejores.setdefault(_clave(r.nombre), r)
    # los desayunos y meriendas van siempre (como la ASPCAT): son la parte del recetario con menos cobertura
    siempre = [r for r in mejores.values() if r.franja_fuente in FRANJAS_SIEMPRE and not _es_aspcat(r)]
    resto = [r for r in sorted(mejores.values(), key=orden) if r not in siempre]
    return sorted(resto[:n] + siempre, key=orden)
