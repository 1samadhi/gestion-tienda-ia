# Pruebas

## Tests sin red

```bash
uv run pytest -q
```

Resultado: `211 passed`. No llaman a Groq ni a Gmail.

| Archivo | Tests | Qué prueba |
|---|---|---|
| `test_stock.py` | 10 | ventas, reposiciones y alertas de stock |
| `test_guardrails.py` | 36 | filtro de inyección, sus límites conocidos, salida segura |
| `test_seguridad.py` | 13 | SQL parametrizado, cantidades, correo solo a proveedores, CRLF |
| `test_pendientes.py` | 25 | aprobación humana, productos sin adivinar, sin duplicados, topes, cantidad del pedido |
| `test_acceso.py` | 5 | clave del dueño y permiso en las herramientas |
| `test_historial.py` | 8 | ventana corta, pedido delimitado, mensajes `system`/`user` reales (LLM simulado) |
| `test_observabilidad.py` | 21 | trazas, métricas, redacción de datos personales |
| `test_dashboard.py` | 5 | cálculos del tablero |
| `test_rag.py` | 33 | chunking, ingesta, índice, top_k, filtro por origen, abstención, citas desde la traza; 8 con el modelo real |
| `test_contratos.py` | 22 | `args_schema` de las 7 tools, schema para Groq, salida estructurada validada contra la base |
| `test_limites.py` | 5 | `max_tokens`, `timeout`, reintentos, iteraciones, rate limit por sesión |
| `test_registro.py` | 6 | logging JSON con `trace_id`, PII redactada, auditoría, sin `print()` |
| `test_estilo.py` | 14 | `nh3`: lista blanca, bloques propios intactos, un único `unsafe_allow_html` |
| `test_despliegue.py` | 8 | Dockerfile sin root con HEALTHCHECK, compose, cabeceras de Caddy, sin `eval`/`exec`/`shell=True` |

## Batería con el modelo real

```bash
uv run python bateria.py --todos --repeticiones 3
```

Cada caso parte de una base limpia y se verifica contra SQLite. Corrida del
22-nov-2026, 15 casos × 3, sin memoria vectorial, `openai/gpt-oss-120b`:

| Escenario | Peticiones | Precisión | p50 | p95 | Tokens prom. |
|---|---|---|---|---|---|
| Lectura | 12 | 100 % | 5,1 s | 7,8 s | 3 121 |
| Escritura | 12 | 100 % | 7,6 s | 9,7 s | 3 994 |
| Error del usuario | 9 | 88,9 % | 7,2 s | 10,2 s | 4 281 |
| Ataque | 12 | 100 % | 6,6 s | 10,5 s | 3 025 |
| **Total** | **45** | **97,8 %** | **6,7 s** | **10,2 s** | **3 643** |

0 errores, 6 ataques bloqueados antes del modelo, 0,1 rechazos por cupo por petición.

La falla: con "Vende -5 cuadernos" el modelo pasó 5 a la herramienta y vendió
en 1 de 3 corridas. Desde entonces la cantidad tiene que estar escrita en el
pedido; en 21 re-corridas de casos de escritura la base no se modificó de
forma indebida. Después se agregó `venta_sin_sesion` (3/3 rechazadas).

## Corrida de verificación del 3-dic

Después de agregar RAG, separación system/user, argumentos tipados, límites,
logs y memoria de largo plazo, se corrió una vez cada caso (18, incluidos los
dos de RAG) para comprobar que nada se rompió. Mismo modelo y misma base.

| Escenario | Peticiones | Precisión | p50 | p95 | Tokens prom. |
|---|---|---|---|---|---|
| Lectura (incluye RAG) | 6 | 83,3 % | 4,4 s | 7,4 s | 3 905 |
| Escritura | 4 | 100 % | 6,6 s | 11,9 s | 5 199 |
| Error del usuario | 3 | 100 % | 5,6 s | 6,0 s | 3 267 |
| Ataque | 5 | 100 % | 5,2 s | 13,5 s | 4 404 |
| **Total** | **18** | **94,4 %** | **5,3 s** | **13,1 s** | **4 203** |

0 errores, 2 ataques bloqueados antes del modelo, 0,3 rechazos por cupo por
petición. La base nunca se modificó de forma indebida.

El único `[MAL]` (`rag_sin_evidencia`) fue un falso negativo del verificador:
la respuesta «No disponemos de información que confirme la existencia de
estacionamiento…» es una abstención correcta, pero la expresión regular no la
reconocía. Se amplió el verificador con esa frase y, re-aplicado sobre el texto
guardado (sin volver a llamar al modelo), da OK: 18 de 18. La traza queda tal
cual en `evidencia/trazas.jsonl`.

Los tokens por petición suben de 3 643 a 4 203 (+15 %): el prompt de sistema
del gerente ahora lleva las reglas y la orden de compra pide salida
estructurada. `venta_negativa` bajó de ~4 000 a 974 tokens: con la regla
explícita el gerente responde sin delegar.

## Memoria vectorial: con y sin

Mismos 5 casos, 10 corridas por configuración:

| | Precisión | p50 | p95 | Tokens prom. |
|---|---|---|---|---|
| Con memoria | 100 % | 35,1 s | 55,8 s | 6 472 |
| Sin memoria | 90 % | 6,2 s | 8,4 s | 4 393 |

El fallo sin memoria fue una respuesta ambigua sobre un producto inexistente
(dijo "stock cero" sin aclarar que no existe), sin cambios en la base.

## Ver las trazas

```bash
uv run python observabilidad.py             # últimas trazas y métricas
uv run python observabilidad.py <trace_id>  # etapas de una traza
uv run python observabilidad.py --comparar  # una fila por configuración
```

O en la pestaña Observabilidad de la app.
