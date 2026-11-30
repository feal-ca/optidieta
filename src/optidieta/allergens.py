"""Los 14 alérgenos de declaración obligatoria (reglamento UE 1169/2011) leídos del texto de Mercadona."""

import re
from dataclasses import dataclass

from optidieta.textutil import norm

ALERGENOS: dict[str, tuple[str, ...]] = {
    "gluten": ("gluten", "trigo", "cebada", "centeno", "avena", "espelta", "kamut"),
    "crustaceos": ("crustaceo", "gamba", "langostino", "cangrejo", "cigala", "bogavante", "langosta", "necora"),
    "huevo": ("huevo",),
    # las especies, porque una lista de ingredientes puede decir "atún" sin decir "pescado"
    "pescado": ("pescado", "atun", "bonito", "merluza", "bacalao", "salmon", "anchoa", "boqueron", "sardina",
                "caballa", "trucha", "lubina", "dorada", "rape", "abadejo", "emperador"),
    "cacahuete": ("cacahuete",),
    "soja": ("soja",),
    "leche": ("leche", "lacteo", "lactea", "lactosa", "queso", "mantequilla", "nata", "suero", "caseina",
              "caseinato"),
    "frutos_cascara": ("frutos de cascara", "almendra", "avellana", "nuez", "nuece", "anacardo", "pistacho",
                       "macadamia", "pacana"),
    "apio": ("apio",),
    "mostaza": ("mostaza",),
    "sesamo": ("sesamo",),
    "sulfitos": ("sulfito", "dioxido de azufre"),
    "altramuces": ("altramuz", "altramuce"),
    "moluscos": ("molusco", "mejillon", "almeja", "berberecho", "calamar", "sepia", "pulpo", "chirla", "ostra",
                 "navaja", "vieira", "coquina", "pota", "chipiron"),
}

_PATRONES = {k: re.compile(r"\b(" + "|".join(re.escape(w) for w in ws) + r")(s|es)?\b")
             for k, ws in ALERGENOS.items()}
_TRAZAS = re.compile(r"(puede contener|elaborado en [^.]*? que (tambien )?(utiliza|elabora|manipula))[^.]*\.?")
_SIN = re.compile(r"\bsin [a-z]+|\blibre de [^.]*")  # "libre de …" hasta el punto: "libre de leche y derivados"
_MARCADOR = re.compile(r"^x\d+\.?$")  # Mercadona pone "x99." cuando no tiene el dato
_LIBRE_GLUTEN = re.compile(r"libre de (cereales que contengan )?gluten")


@dataclass(frozen=True)
class Alergenos:
    contiene: frozenset[str]
    trazas: frozenset[str]
    declarado: bool


def _buscar(texto: str) -> frozenset[str]:
    return frozenset(k for k, pat in _PATRONES.items() if pat.search(texto))


def _limpio(s: str) -> str:
    s = (s or "").strip()
    return "" if _MARCADOR.match(s.lower()) else s


def parse_alergenos(ingredientes: str, alergenos: str) -> Alergenos:
    ingredientes, alergenos = _limpio(ingredientes), _limpio(alergenos)
    texto = norm(f"{ingredientes}. {alergenos}")
    trazas = " ".join(m.group(0) for m in _TRAZAS.finditer(texto))
    resto = _SIN.sub(" ", _TRAZAS.sub(" ", texto))
    return Alergenos(contiene=_buscar(resto), trazas=_buscar(trazas),
                     declarado=bool(ingredientes.strip() or alergenos.strip()))


def _dice(nombre: str, ingredientes: str, frase: str) -> bool:
    return frase in norm(f"{nombre}. {ingredientes}")


def etiqueta_sin_lactosa(nombre: str, ingredientes: str) -> bool:
    return _dice(nombre, ingredientes, "sin lactosa")


def etiqueta_sin_gluten(nombre: str, ingredientes: str, alergenos: str = "") -> bool:
    return _dice(nombre, ingredientes, "sin gluten") or bool(_LIBRE_GLUTEN.search(norm(f"{ingredientes}. {alergenos}")))
