# Gestión de Tienda IA

Agentes CrewAI sobre el stock de una tienda (productos, ventas, proveedores),
con RAG, observabilidad y controles de seguridad. ISY0101, Duoc UC.

**App desplegada:** <https://184-198-55-87.sslip.io>

> **Disponibilidad del endpoint.** Corre en un AWS Academy Learner Lab: la cuenta se apaga
> sola al terminar cada sesión (4 horas) y no se puede dejar encendida de forma permanente.
> Para esta entrega (3 de diciembre de 2026) el lab quedó encendido desde las 18:00 y se
> apaga automáticamente cerca de las 22:00 (hora de Chile, UTC−3). Fuera de esa ventana la
> URL no responde, pero la misma app se levanta en local con `docker compose up`
> ([Despliegue](#despliegue-docker--https)) y su funcionamiento queda en el video de la
> entrega, en el notebook `eft.ipynb` y en `evidencia/`.

## Cambios respecto a la evaluación anterior

Cada hallazgo del informe anterior, con dónde está corregido y qué test lo verifica.

| Hallazgo | Corrección | Evidencia |
|---|---|---|
| Sin implementación RAG | Índice Chroma sobre políticas, fichas y la garantía legal del SERNAC; top-k y umbral de relevancia; si no hay evidencia, se abstiene; citas tomadas de la traza | `rag.py`, `conocimiento/`, `test_rag.py` |
| OUT-001 / LLM05: `unsafe_allow_html` en 7 líneas de `app.py` | Un único punto de render, `estilo.render_html`, que sanitiza con nh3 (`html_seguro`); `app.py` ya no usa `unsafe_allow_html` | `estilo.py:39`, `test_estilo.py` |
| LLM10: sin límites de iteración ni consumo | Tope de tokens de salida, timeout, reintentos, iteraciones por agente y gerente, RPM del crew y 6 mensajes por minuto por sesión | `agentes.py:107-118`, `limites.py`, `test_limites.py` |
| LLM01: llamadas al LLM sin estructurar | Prompt de sistema separado; el pedido va delimitado en `<pedido_usuario>` y se trata como dato | `agentes.py:499`, `agentes.py:575`, `test_seguridad.py` |
| ASI02: tools sin validación de argumentos | `args_schema` Pydantic en las 7 tools (campos acotados, `extra="forbid"`) y orden de compra con salida estructurada | `contratos.py`, `test_contratos.py` |
| Despliegue inexistente / sin Dockerfile endurecido | Imagen slim, usuario sin privilegios, HEALTHCHECK; Caddy con HTTPS en 80/443 y cabeceras de seguridad (HSTS, CSP) | `Dockerfile`, `docker-compose.yml`, `Caddyfile`, `test_despliegue.py` |
| Endpoint no disponible | Desplegado en AWS con Elastic IP y certificado de Let's Encrypt (ver nota de disponibilidad arriba) | URL de arriba |
| Observabilidad sin logs estructurados | Logs JSON con `trace_id`, sin `print()` y con datos personales redactados | `registro.py`, `test_registro.py` |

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
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2` con fastembed (ONNX, sin torch), local: Groq no ofrece embeddings |
| Chunking | por sección `##`; secciones largas en ventanas de `CHUNK_SIZE=600` con `CHUNK_OVERLAP=100` |
| Recuperación | `TOP_K=3` (máx. 5), filtro por metadato `origen`, búsqueda híbrida: similitud ≥ `UMBRAL_RELEVANCIA` (0,25) y un término en común |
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

## Despliegue (Docker + HTTPS)

**URL pública:** <https://184-198-55-87.sslip.io> (AWS, Elastic IP, certificado de Let's Encrypt).

```bash
DOMINIO=localhost docker compose --env-file /dev/null up -d --build   # https://localhost
```

```mermaid
flowchart LR
  U[Navegador] -- "443 TLS" --> C[Caddy<br/>cabeceras de seguridad]
  U -- "80 → 308" --> C
  C -- "red interna" --> A[app · uid 10001<br/>Streamlit :8501]
  A --> G[Groq]
```

| Control | Cómo |
|---|---|
| Imagen | `python:3.13.9-slim-bookworm` fijada; sin torch (embeddings ONNX); modelo e índice dentro de la imagen |
| Usuario | `tienda` (uid 10001), nunca root |
| Salud | `HEALTHCHECK` a `/_stcore/health`; Caddy arranca cuando la app está `healthy` |
| Red | la app solo hace `expose` en la red interna; afuera, solo Caddy en 80/443 |
| TLS | Caddy con Let's Encrypt sobre `<ip>.sslip.io`; HTTP redirige a HTTPS (308) |
| Cabeceras | HSTS, CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`; sin `Server` |
| Contenedor | `cap_drop: ALL`, `no-new-privileges`, `mem_limit` |
| Secretos | `.env` fuera de la imagen (`.dockerignore`), leído sin interpolar (`format: raw`); en AWS, Parameter Store |

Probado en local: app `healthy`, HTTP → 308, las seis cabeceras presentes, 8501
inaccesible desde el host, RAG respondiendo dentro del contenedor y 0 errores de
consola con el CSP. AWS: rama `aws` (`aws-desplegar.sh`), EC2 con este mismo
compose. `test_despliegue.py` fija estas reglas.

## Notebook

[`eft.ipynb`](eft.ipynb) ([abrir en Colab](https://colab.research.google.com/github/1samadhi/gestion-tienda-ia/blob/main/eft.ipynb))
recorre el proyecto con el mismo código: prompts, herramientas y permisos,
guardarraíles, el agente con el modelo real y las métricas sobre
`evidencia/trazas.jsonl` (trazas de la batería, con PII redactada). Solo la
sección 6 gasta tokens y viene apagada (`GASTAR_TOKENS`).

## Desplegar en AWS (Learner Lab)

```bash
./aws-desplegar.sh                         # simula
./aws-desplegar.sh --aplicar --publico     # EC2 + Elastic IP + 80/443 + 2 parámetros; espera el HTTPS
./aws-desplegar.sh --estado                # URL y salud
./aws-desplegar.sh --reanudar --publico    # tras reiniciar el lab (la URL no cambia)
./aws-desplegar.sh --actualizar            # git pull + rebuild por SSM
./aws-desplegar.sh --detener
```

```mermaid
flowchart LR
  U[Navegador] -- "443 · <ip>.sslip.io" --> EC2[EC2 t3.medium · Elastic IP<br/>docker compose: Caddy + app]
  EC2 -- "rol de la instancia" --> PS[(Parameter Store<br/>GROQ_API_KEY · DUENO_CLAVE_HASH)]
  EC2 --> G[Groq]
```

La EC2 corre el mismo `docker-compose.yml` de la sección anterior. Un servicio
de systemd, en cada arranque, lee los secretos del Parameter Store, arma el
dominio con la Elastic IP y levanta el compose. Sin SSH (se entra por SSM). El
script verifica que la cuenta sea la del lab de la tienda antes de tocar nada.
Sin Gmail en el servidor: aprobar un correo ahí falla con aviso.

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

Logs (`registro.py`): una línea JSON por evento en `logs/app.jsonl`, con
`trace_id` y `conversacion_id` para cruzar con la traza, y PII redactada en el
formateador. Eventos: `peticion.inicio/fin`, `entrada.bloqueada`,
`llm.llamada`, `llm.fallback`, `tool.uso`, `tool.error`, `tope.*`,
`chat.rate_limit`, `acceso.ok/fallido` y la auditoría de pendientes
(`pendiente.propuesta/aprobada/descartada`).

LangSmith (opcional): `LANGSMITH_TRACING=true` y `LANGSMITH_API_KEY` en `.env`.

## Seguridad

| Riesgo | Control |
|---|---|
| Inyección directa | filtro normalizado (tildes, invisibles, homoglifos, base64, rot13) |
| Inyección indirecta | un nombre de producto con instrucciones no llega al prompt |
| Prompt de sistema vs. usuario | reglas solo en el mensaje `system`; pedido e historial en `user`, dentro de `<pedido_usuario>` como datos (el usuario no puede cerrar la etiqueta) |
| Argumentos del LLM | `args_schema` Pydantic en cada tool (`contratos.py`: tipo, rango, largo, sin campos extra), luego SQL parametrizado y `LIKE` escapado |
| Salida estructurada | la orden de compra vuelve como `ConfirmacionOrden` y se contrasta con la tabla de pendientes |
| Correo a terceros | solo a proveedores registrados en la base |
| Quién puede escribir | sin sesión de dueño, las herramientas de venta, reposición y correo se niegan |
| Acciones irreversibles | reposición y correo esperan aprobación humana |
| Producto equivocado o repetido | la tool resuelve el nombre sin adivinar y no repite una operación en el mismo mensaje |
| Consumo sin tope | `max_tokens`, `timeout`, `max_retries`, `MAX_ITERACIONES`, `max_rpm`; tope de tokens y de rate limits por mensaje; 6 mensajes por minuto por sesión (`limites.py`) |
| Salida en pantalla | respuestas del modelo como Markdown con HTML escapado; el HTML propio pasa por `nh3` en un único `render_html` |
| Datos personales en logs | correos, RUT y teléfonos redactados |

El filtro es la primera capa y se puede evadir (hex, otro idioma, paráfrasis);
los tests lo dejan escrito. Lo que contiene el daño es el mínimo privilegio y
la validación en las tools. Detalle: `SEGURIDAD-OWASP.md`.

## Decisiones

- **CrewAI y no LangGraph:** tres roles con prompts incompatibles (vender ≠
  negociar con proveedores), el caso que el curso reserva para un framework de roles.
- **Lo irreversible no depende del LLM:** la orden de compra se dispara por
  regla y va directo a Compras, sin pasar por el manager.
- **Memoria en dos niveles** (`memoria.py`): corto plazo = ventana deslizante
  con los últimos `TURNOS_HISTORIAL=3` mensajes en el pedido; largo plazo = cada
  mensaje en una colección Chroma aislada por `conversacion_id`, y al armar el
  pedido se recuperan por similitud los `MEMORIA_TOP_K=2` que ya salieron de la
  ventana. Embeddings locales: no gasta tokens. La memoria nativa de CrewAI
  quedó opcional (`MEMORIA_CREW=true`): medida, multiplicaba la latencia por ~5
  sin mejorar la precisión (p50 35 s → 6 s).
- **RAG con embeddings ONNX:** fastembed corre el mismo modelo que
  sentence-transformers (coseno 1,0 entre vectores) sin los ~5 GB de torch; la
  imagen y el servidor no necesitan GPU.
- **Fallback de modelos:** si Groq devuelve rate limit, se rota entre
  `gpt-oss-120b`, `qwen3.8-27b` y `gpt-oss-20b` (cupos separados).

## Archivos

| Archivo | Qué es |
|---|---|
| `agentes.py` | roles, tools, prompts de sistema, límites, fallback de modelos |
| `contratos.py` | esquemas Pydantic de argumentos y salidas |
| `memoria.py` | memoria de largo plazo por conversación (recuperación semántica) |
| `limites.py` | rate limiting del chat por sesión |
| `registro.py` | logging estructurado JSON |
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
| `Dockerfile`, `docker-compose.yml`, `Caddyfile` | imagen sin root, proxy HTTPS con cabeceras |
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
