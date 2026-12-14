# Evaluación independiente de vec-distill

Solicitud de prueba. Convertir dos incidentes de importación CSV con cabeceras defectuosas en un procedimiento reutilizable. Evitar que se aplique a archivos de otra codificación.

Seguí [vec-distill](../skills/vec-distill/SKILL.md) en una bóveda temporal. Generé datos sintéticos de inventario y facturación y verifiqué cada fallo y su reparación con el lector CSV real de Python antes de registrar los episodios. La reproducción consiste en aplicar manualmente el algoritmo descrito por la candidata mediante una función de prueba. La CLI valida la procedencia y estructura. No ejecuta automáticamente texto generado ni evalúa su semántica.

## Reproducción

Ejecutar desde la raíz del checkout con el entorno instalado.

```python
import csv, io, json, os, pathlib, subprocess, tempfile
from codecs import BOM_UTF8

cli = pathlib.Path(".venv/bin/vec2context").absolute()
def call(tool, args=None, ok=True, flags=()):
    p = subprocess.run([cli,tool,"-",*flags],cwd=root,env=env,
                       input=json.dumps(args or {}),capture_output=True,text=True)
    response = json.loads(p.stdout)
    print(tool, response["message"])
    assert response["ok"] == ok and p.returncode == int(not ok), response
    return response["items"]

def header(data,encoding):
    return next(csv.reader(io.StringIO(data.decode(encoding))))[0]

def replay(data):
    if not data.startswith(BOM_UTF8):
        return None
    return header(data,"utf-8-sig")

with tempfile.TemporaryDirectory() as root:
    env = dict(HOME=root,PATH=os.environ["PATH"],VEC_PROJECT="csv-test",
               VEC_HOME=root+"/vault")
    cases = [
        ("inventory","sku","sku,qty\nXB,12\n","Inventory rejected SKU join keys until UTF-8 signature decoding restored the expected identifier."),
        ("billing","invoice","invoice,amount\nAX,32\n","Billing import failed its invoice header check. Reading with utf-8-sig removed the initial byte order mark."),
    ]
    ids=[]
    for source,key,text,content in cases:
        data=text.encode("utf-8-sig")
        assert header(data,"utf-8") == "\ufeff"+key
        assert replay(data)==key
        episode=dict(title=source+" CSV header",content=content,level=3,
                     source="fixture/"+source,validation="verified",tags=["csv-bom"],
                     evidence=["CSV header "+key+" matched after utf-8-sig decoding"])
        ids.append(call("memory_store",episode)[0]["id"])
    pattern=call("skill_discover")[0]
    assert pattern["title"]=="csv-bom" and set(pattern["relations"])==set(ids)
    evidence=[call("memory_evidence",dict(id=i))[0] for i in ids]
    assert len({d["source"] for d in evidence})==2
    assert all(d["validation"]=="verified" and d["evidence"] for d in evidence)
    draft=dict(name="csv-header-bom",description="Diagnose an unexpected CSV first column caused by a UTF-8 signature.",
               procedure="Check for initial bytes EF BB BF. Stop if absent. Decode as utf-8-sig and verify the first field against the expected header. Stop on mismatch.",
               ids=ids)
    call("skill_generate",dict(draft,ids=ids[:1]*2),ok=False)
    card=call("skill_generate",draft)[0]
    ref=dict(id=card["id"],version=card["version"])
    rendered=call("skill_validate",ref)[0]["content"]
    assert draft["procedure"] in rendered
    for _,key,text,_ in cases:
        assert replay(text.encode("utf-8-sig")) == key
    assert replay("sku,qty\nXB,12\n".encode("utf-16")) is None
    call("skill_approve",ref,ok=False)
    assert not list(pathlib.Path(root).rglob("SKILL.md"))
    # Simular el revisor exclusivamente dentro de esta bóveda desechable.
    published=call("skill_approve",ref,flags=["--confirm"])[0]
    path=pathlib.Path(published["path"]).resolve()
    assert path.is_relative_to(pathlib.Path(root,"vault"))
    print("line endings",repr(path.read_text()[-3:]),repr(rendered[-3:]))
    assert path.read_text()==rendered
    assert len(list(pathlib.Path(root).rglob("SKILL.md")))==1
```

## Resultados observados

| Comprobación | Resultado |
|---|---|
| Cabecera esperada con lectura UTF-8 ordinaria | 0 de 2, ambas conservaban U+FEFF |
| Procedimiento de la candidata | 2 de 2, recuperó sku e invoice |
| Archivo UTF-16 sin firma UTF-8 | 1 abstención de 1 |
| Mismo ID repetido como si fueran dos fuentes | Generación rechazada |
| Aprobación sin autorización previa ni confirmación | Rechazada, 0 archivos de skill |
| Confirmación local simulada con ID y versión revisados | 1 SKILL.md privado, eliminado junto con la bóveda temporal |

La primera comparación byte a byte falló. El fichero conserva un salto de línea final que la primera respuesta de validación omitía. Tras corregir la normalización de espacios de salida se repitió la comparación exacta. No se instaló la skill. Ninguna prueba demuestra que distintas etiquetas de procedencia garanticen independencia real. El revisor debe comprobar las fuentes y autorizar la versión exacta. Un agente con acceso a la shell bajo la misma cuenta también puede invocar la opción de confirmación, por lo que esta protección depende del control de permisos del cliente.
