"""Tipo de plato de cada receta (primero, segundo, único…) para componer comidas de primero y segundo.

Si la fuente lo dice (sección de Canal Salut, "Entrante" en RecetasDeLaAbuela), se usa eso. El resto lo
clasifica `claude -p` (suscripción, Haiku) en lotes, con caché por receta.
"""

import json
from collections.abc import Mapping
from pathlib import Path

from optidieta.fsutil import write_atomic
from optidieta.recetas.fuentes import claude_texto_cmd, run_claude
from optidieta.recetas.modelo import TIPOS_PLATO, Receta

SCHEMA = {"type": "object", "properties": {"tipos": {"type": "array", "items": {"type": "object", "properties": {
    "id": {"type": "string"}, "tipo_plato": {"type": "string", "enum": list(TIPOS_PLATO)}},
    "required": ["id", "tipo_plato"]}}}, "required": ["tipos"]}
PROMPT = """Clasifica cada receta por el papel que tiene en un menú español:
- primero: entrante o primer plato ligero (ensaladas, cremas, sopas, verduras, pasta o arroz ligeros) que va
  antes de un segundo;
- segundo: plato de proteína (carne, pescado, huevos) pensado para ir tras un primero o con guarnición;
- unico: plato completo que es una comida por sí solo (legumbres con verduras, arroces y pastas completos, guisos);
- guarnicion: acompañamiento de otro plato;
- postre: postre de fruta o lácteo;
- desayuno: desayuno o merienda (tostadas, batidos, bizcochos, yogur con fruta).
Una línea por receta: id | nombre | franjas | ingredientes principales. Devuelve un tipo por id.

{lista}"""


def _f(cache_dir: Path, rid: str) -> Path:
    return Path(cache_dir) / f"{rid.replace(':', '_').replace('/', '_')}.json"


def clasificar(recetas: list[Receta], pistas: Mapping[str, str], cache_dir: Path, run=run_claude,
               model: str = "haiku", lote: int = 50) -> dict[str, str]:
    """receta → tipo de plato ("" si el modelo no la devolvió)."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}
    pendientes = []
    for r in recetas:
        if pistas.get(r.id) in TIPOS_PLATO:
            out[r.id] = pistas[r.id]
        elif _f(cache, r.id).exists():
            out[r.id] = json.loads(_f(cache, r.id).read_text(encoding="utf-8"))["tipo_plato"]
        else:
            pendientes.append(r)
    for k in range(0, len(pendientes), lote):
        grupo = pendientes[k:k + lote]
        lineas = [f"{r.id} | {r.nombre} | {', '.join(sorted(r.franjas))} | "
                  + ", ".join(i.texto for i in r.ingredientes if i.papel != "opcional")[:200] for r in grupo]
        res = run(claude_texto_cmd(PROMPT.format(lista="\n".join(lineas)), SCHEMA, model))
        if res.get("is_error") or "structured_output" not in res:
            raise RuntimeError(f"clasificación sin datos: {str(res.get('result'))[:200]}")
        ids = {r.id for r in grupo}
        for t in res["structured_output"]["tipos"]:
            if t.get("id") in ids and t.get("tipo_plato") in TIPOS_PLATO:
                out[t["id"]] = t["tipo_plato"]
                write_atomic(_f(cache, t["id"]), json.dumps({"tipo_plato": t["tipo_plato"]}))
    for r in recetas:
        out.setdefault(r.id, "")
    return out
