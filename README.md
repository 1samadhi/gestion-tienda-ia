# Gestión de Tienda IA

Agentes CrewAI sobre el stock de una tienda (productos, ventas, proveedores),
con observabilidad y controles de seguridad. ISY0101, Duoc UC.

## Arquitectura

```mermaid
flowchart LR
  U[Dueño] --> APP[Streamlit]
  APP --> F{Filtro}
  F -- bloqueado --> APP
  F --> M[Manager]
  M --> I[Inventario]
  M --> V[Ventas]
  V -- "stock ≤ mínimo" --> C[Compras]
  I & V & C --> DB[(SQLite)]
  I --> RAG[(Índice Chroma<br/>políticas · fichas · SERNAC)]
  C --> G[Gmail]
  M & I & V & C --> LLM[Groq]
```

| Rol | Puede |
|---|---|
| Inventario | leer stock, bajo mínimo, historial; dudas de políticas y garantías (RAG) |
| Ventas | registrar ventas |
| Compras | proponer reposiciones y correos a proveedores |
| Manager | solo delegar |

La orden al proveedor la dispara Python (`stock ≤ mínimo`), no el LLM.
Reponer stock y enviar correos **quedan pendientes** hasta que el dueño los
aprueba en la página Stock (`pendientes.py`).

## Una petición, paso a paso

```mermaid
flowchart TD
  A[Mensaje] --> B[validacion_entrada]
  B -- inyección --> X[Bloqueado, sin LLM]
  B --> C[crew:kickoff]
  C --> D[llm / tool / memoria]
  D --> E[Respuesta neutralizada]
  B & C & D -.-> T[(logs/trazas.jsonl)]
  D -.-> L[LangSmith]
```

Cada etapa queda como evento en la traza: duración, tokens, modelo y estado.

## RAG: políticas, fichas y garantía legal

| | |
|---|---|
| Fuente interna | `conocimiento/interna/`: políticas de la tienda y fichas de productos |
| Fuente externa | `conocimiento/externa/`: garantía legal, extracto del [SERNAC](https://www.sernac.cl/portal/618/w3-propertyvalue-8062.html) |
| Índice vectorial | Chroma persistido en `.indice_rag/`, distancia coseno |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2`, local (Groq no ofrece embeddings) |
| Chunking | por sección `##`; secciones largas en ventanas de `CHUNK_SIZE=600` con `CHUNK_OVERLAP=100` |
| Recuperación | `TOP_K=3` (máx. 5), filtro por metadato `origen`, búsqueda híbrida: similitud ≥ 0,30 y un término en común |
| Abstención | sin fragmento relevante la tool responde `SIN EVIDENCIA` y el agente lo dice |
| Citas | bajo la respuesta, sacadas de la traza (metadatos del índice), no del texto del modelo |
| Ingesta | solo `.md` de esas dos carpetas, `origen` declarado, SHA-256 por documento, fragmentos con inyección se descartan |

```bash
uv run python rag.py --reindexar
uv run python rag.py "¿puedo cambiar un pan vencido?"   # 0 tokens
```

El modelo de embeddings se eligió midiendo: con `all-MiniLM-L6-v2` (solo inglés)
«¿cuál es la capital de Francia?» puntuaba igual que una pregunta válida y no
había umbral posible. Límite conocido: una pregunta fuera de las fuentes que
comparte palabras con una política («informe de ventas» ↔ «Reposición de stock»)
recupera ese fragmento; el agente igual responde que no tiene el informe.

## Instalar

```bash
uv sync
cp .env.example .env                # GROQ_API_KEY; LangSmith es opcional
uv run python db.py                 # base de demo
uv run python acceso.py             # clave del dueño (sin ella el chat solo consulta)
uv run python autenticar_gmail.py   # una vez, login de Gmail en el navegador
```

`.env`, `credentials.json`, `gmail_token.json`, `tienda.db` y `logs/` no se versionan.

## Correr

```bash
uv run streamlit run app.py --server.fileWatcherType none   # app
uv run pytest -q                                              # tests, sin LLM ni red
uv run python bateria.py --listar                             # casos de medición
uv run python bateria.py --todos --repeticiones 3             # gasta cuota de Groq
uv run python observabilidad.py [trace_id]                    # ver trazas y métricas
```

`bateria.py` reinicia la base antes de cada caso, verifica la respuesta contra
SQLite y nunca aprueba pendientes (no manda correos). Resultados: `PRUEBAS.md`.

## Notebook

[`eft.ipynb`](eft.ipynb) ([abrir en Colab](https://colab.research.google.com/github/1samadhi/gestion-tienda-ia/blob/main/eft.ipynb))
recorre el proyecto con el mismo código: prompts, herramientas y permisos,
guardarraíles, el agente con el modelo real y las métricas sobre
`evidencia/trazas.jsonl` (trazas de la batería, con PII redactada). Solo la
sección 6 gasta tokens y viene apagada (`GASTAR_TOKENS`).

## Desplegar en AWS (Learner Lab)

```bash
./aws-desplegar.sh              # simula
./aws-desplegar.sh --aplicar    # EC2 + security group + 2 parámetros, espera a que responda
./aws-desplegar.sh --estado     # IP y salud
./aws-desplegar.sh --reanudar   # tras reiniciar el lab: prende y reabre el puerto a tu IP
./aws-desplegar.sh --detener
```

```mermaid
flowchart LR
  U[Navegador] -- "8501, solo tu IP" --> EC2[EC2 t3.small · Streamlit]
  EC2 -- "rol de la instancia" --> PS[(Parameter Store<br/>GROQ_API_KEY · DUENO_CLAVE_HASH)]
  EC2 --> G[Groq]
```

Sin SSH (se entra por SSM). Los secretos se copian de `.env` como SecureString y no
pasan por el user-data. El servidor se instala sin el grupo `memoria` (sin torch:
1,2 GB en vez de 6,7 GB) y sin Gmail: aprobar un correo ahí falla con aviso.

## Observabilidad

| Métrica | De dónde sale |
|---|---|
| Precisión | respuesta comparada contra la base (`bateria.py`) |
| Consistencia | mismo caso repetido N veces |
| Latencia (p50, p95) | duración por traza y por etapa |
| Tokens y llamadas | cada llamada a Groq, medida en `LLMConFallback` |
| Errores | traza caída vs. errores internos (rate limit, memoria) |
| Bloqueos | inyecciones cortadas antes del crew |

`observabilidad.py` sigue el formato de `RA3/IL3.1` y `RA3/IL3.2` del curso,
pero con datos reales del bus de eventos de CrewAI. Los tokens no salen de
`crew.usage_metrics`, que cuenta el LLM compartido una vez por agente.

LangSmith (opcional): `LANGSMITH_TRACING=true` y `LANGSMITH_API_KEY` en `.env`.

## Seguridad

| Riesgo | Control |
|---|---|
| Inyección directa | filtro normalizado (tildes, invisibles, homoglifos, base64, rot13) |
| Inyección indirecta | un nombre de producto con instrucciones no llega al prompt |
| Argumentos del LLM | cantidades positivas, SQL parametrizado, `LIKE` escapado |
| Correo a terceros | solo a proveedores registrados en la base |
| Quién puede escribir | sin sesión de dueño, las herramientas de venta, reposición y correo se niegan |
| Acciones irreversibles | reposición y correo esperan aprobación humana |
| Producto equivocado o repetido | la tool resuelve el nombre sin adivinar y no repite una operación en el mismo mensaje |
| Consumo sin tope | máximo de tokens y de rechazos por límite en cada mensaje |
| Salida en pantalla | HTML escapado, sin imágenes ni enlaces markdown |
| Datos personales en logs | correos, RUT y teléfonos redactados |

El filtro es la primera capa y se puede evadir (hex, otro idioma, paráfrasis);
los tests lo dejan escrito. Lo que contiene el daño es el mínimo privilegio y
la validación en las tools. Detalle: `SEGURIDAD-OWASP.md`.

## Decisiones

- **CrewAI y no LangGraph:** tres roles con prompts incompatibles (vender ≠
  negociar con proveedores), el caso que el curso reserva para un framework de roles.
- **Lo irreversible no depende del LLM:** la orden de compra se dispara por
  regla y va directo a Compras, sin pasar por el manager.
- **Contexto por historial corto**, no por memoria vectorial: los últimos 3
  turnos van en el pedido. La memoria de CrewAI quedó opcional
  (`MEMORIA_CREW=true`): medida, multiplicaba la latencia por ~5 sin mejorar
  la precisión (p50 35 s → 6 s).
- **Fallback de modelos:** si Groq devuelve rate limit, se rota entre
  `gpt-oss-120b`, `qwen3.8-27b` y `gpt-oss-20b` (cupos separados).

## Archivos

| Archivo | Qué es |
|---|---|
| `agentes.py` | roles, tools, manager, fallback de modelos |
| `rag.py`, `conocimiento/` | índice vectorial, chunking, búsqueda con citas y abstención |
| `stock.py`, `db.py` | dominio en Python puro, sin LLM |
| `pendientes.py` | acciones que esperan aprobación del dueño |
| `dashboard.py` | agregaciones del tablero (página Observabilidad) |
| `estilo.py` | CSS y bloques visuales de la app |
| `acceso.py` | clave del dueño |
| `aws-desplegar.sh`, `aws-user-data.sh` | despliegue en AWS |
| `guardrails.py` | filtro de entrada, PII, salida segura |
| `observabilidad.py` | trazas, métricas, analizador |
| `bateria.py` | casos de medición con verificación |
| `app.py` | interfaz Streamlit |
| `test_*.py` | tests sin red |
| `ESQUEMA-PLANIFICACION.md` | orden de decisión del sistema |
| `SEGURIDAD-OWASP.md` | mapeo OWASP 2026 |
| `DISENO.md` | bocetos de pantallas y del recorrido de un pedido |
| `PRUEBAS.md` | tests, batería y resultados medidos |

## Referencias

- CrewAI — <https://docs.crewai.com/>
- Groq — <https://console.groq.com/docs/models>
- OWASP Top 10:2025, A05 Injection — <https://owasp.org/Top10/2025/A05_2025-Injection/>
- OWASP Top 10 for LLM Applications 2026 — <https://genai.owasp.org/>
- Gmail API — <https://developers.google.com/gmail/api/guides>
