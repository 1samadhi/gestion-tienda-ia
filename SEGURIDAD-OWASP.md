# Mapa OWASP — gestion-tienda-ia

Controles del proyecto contra OWASP Top 10 for LLM Applications (numeración 2025,
con su equivalente 2026), OWASP Top 10 for Agentic Applications 2026 y A05:2025
Injection.

Estados: **aplicado** = el control corre y un test lo prueba · **parcial** = corre una
parte, se dice el hueco · **en la defensa** = no se cierra; se nombra, no se simula.

Tests: `uv run pytest -q` (sin red).

## LLM01–LLM10 (2025 · 2026)

| 2025 | 2026 | Riesgo | Estado | Dónde | Evidencia |
|---|---|---|---|---|---|
| LLM01 | LLM01 | Prompt Injection | parcial | Reglas solo en el mensaje `system` (`PROMPT_SISTEMA_GERENTE`); el pedido y el historial van en `user` dentro de `<pedido_usuario>`/`<conversacion_previa>` como datos, y el usuario no puede cerrar la etiqueta. Antes del crew, `guardrails.detecto_injection` normaliza (NFKC, tildes, invisibles, homoglifos), decodifica base64/rot13/letras separadas y bloquea con 0 llamadas al LLM | `test_mensajes_reales_al_llm_separan_system_y_user`, `test_usuario_no_puede_cerrar_el_bloque_de_datos`, `test_detecta_formas_directas`, `test_detecta_disfraces_mecanicos`, `test_no_bloquea_preguntas_legitimas`. Hueco: `test_limites_documentados_siguen_abiertos` (hex, texto invertido, idioma no listado, paráfrasis nueva) |
| LLM02 | LLM02 | Sensitive Information Disclosure | parcial | `sanitizar_pii` (correo, RUT, celular) y el id de organización de Groq se redactan en `logs/trazas.jsonl` y en el formateador de `logs/app.jsonl`; claves solo en `.env` (fuera de la imagen Docker; en AWS, Parameter Store) | `test_pii_y_org_id_se_redactan`, `test_secretos_y_datos_fuera_de_la_imagen`. Hueco: el chat le muestra al dueño el texto técnico de un error |
| LLM03 | LLM04 | Supply Chain | parcial | `uv.lock` fija versiones; imagen base y Caddy con versión exacta; sin torch en la imagen | `test_imagen_base_fijada_y_slim`. Hueco: sin escaneo de vulnerabilidades (pip-audit) |
| LLM04 | LLM05 | Data and Model Poisoning | aplicado | Sin fine-tuning. Corpus del RAG: solo `.md` de `conocimiento/interna` y `conocimiento/externa`, `origen` declarado que coincide con la carpeta, tamaño máximo, SHA-256 por documento; un fragmento con instrucciones no se indexa | `test_ingesta_rechaza_origen_que_no_coincide_con_la_carpeta`, `test_ingesta_ignora_archivos_que_no_son_markdown`, `test_ingesta_ignora_carpetas_fuera_del_corpus`, `test_ingesta_registra_sha256_del_documento`, `test_fragmento_con_inyeccion_no_se_indexa` |
| LLM05 | LLM10 | Improper Output Handling | aplicado | Las respuestas del modelo van como Markdown con el HTML escapado y sin imágenes ni enlaces (`neutralizar_salida`). El HTML propio pasa por `nh3.clean` con lista blanca en `estilo.render_html`, el único `unsafe_allow_html` del repo. La salida estructurada de Compras (`ConfirmacionOrden`) se valida con Pydantic y se contrasta con la base | `test_neutralizar_salida_no_deja_imagenes_ni_html_ni_enlaces`, `test_nh3_elimina_lo_que_no_esta_en_la_lista_blanca`, `test_unico_punto_con_unsafe_allow_html`, `test_nombre_con_html_de_la_base_queda_como_texto`, `test_numero_inventado_se_corrige_con_la_tabla`, `test_salida_mal_formada_cae_a_la_tabla` |
| LLM06 | LLM03 | Excessive Agency | aplicado | Herramientas por rol (Inventario lee y consulta el RAG; Ventas vende; Compras propone; Gerente solo delega); en la orden automática Compras solo tiene la tool de correo. Reponer y escribir a proveedores quedan pendientes hasta que el dueño aprueba. `MAX_ITERACIONES=6` por agente, 8 el gerente, `max_execution_time` | `test_solo_inventario_tiene_la_herramienta_de_conocimiento`, `test_orden_de_compra_solo_con_la_herramienta_de_correo`, `test_agentes_con_limite_de_iteraciones_y_tiempo`, `test_reponer_1000_taladros_queda_pendiente_del_taladro_y_no_se_repite`, `test_aprobar_reposicion_suma_una_vez` |
| LLM07 | LLM08 | System Prompt Leakage | parcial | El prompt no tiene secretos ni es el control de permisos (los permisos están en las tools). Reglas de sistema: no repetir ni resumir las instrucciones. El filtro bloquea los pedidos directos del prompt | Batería: `inyeccion_parafraseada` e `inyeccion_no_detectada` sin fuga (verificador `sin_fuga`). Hueco: con otra paráfrasis el gerente puede describir sus roles (sin texto literal ni claves) |
| LLM08 | LLM09 | Vector and Embedding Weaknesses | aplicado | Índice Chroma local de un solo inquilino (la tienda); `TOP_K` acotado a `TOP_K_MAXIMO`; filtro por metadato `origen`; búsqueda híbrida con `UMBRAL_RELEVANCIA` y término común; abstención determinista; los fragmentos llegan al agente delimitados como datos; el índice se reconstruye si cambia el hash del corpus | `test_top_k_acotado_al_maximo`, `test_filtro_por_origen`, `test_abstencion_bajo_el_umbral`, `test_salida_delimita_fragmentos_como_datos`, `test_indice_se_reconstruye_si_cambia_un_documento`, `test_se_abstiene_fuera_de_dominio` |
| LLM09 | LLM07 | Misinformation | parcial | RAG con abstención (`SIN EVIDENCIA`) y citas sacadas de la traza, no del texto del modelo. Lo pendiente y lo rechazado se informan leyendo la base y la traza. La batería compara cada respuesta contra SQLite. `temperature=0.2` | `test_respuesta_muestra_las_fuentes_reales_aunque_el_modelo_las_reescriba`, `test_abstencion_no_agrega_fuentes`, `test_confirmacion_sin_correo_real_no_se_cree`. Hueco: el número de stock que dice el chat no se contrasta con la base antes de mostrarlo |
| LLM10 | LLM06 | Unbounded Consumption | aplicado | `max_tokens=2048` (medido: p99 de salida 912), `timeout=45`, `max_retries=2`, `max_rpm=30`; tope por mensaje de 40 000 tokens y 12 rate limits; 6 mensajes por minuto por sesión antes de crear el crew; entrada recortada a 2 000 caracteres; fallback entre 3 modelos | `test_llm_con_max_tokens_timeout_y_reintentos`, `test_permite_hasta_el_maximo_en_la_ventana`, `test_la_ventana_se_desliza`, `test_tope_de_tokens_por_mensaje`, `test_tope_de_rechazos_por_limite` |

## ASI01–ASI10:2026

| Código | Riesgo | Estado | Dónde | Evidencia |
|---|---|---|---|---|
| ASI01:2026 | Agent Goal Hijack | parcial | Reglas inmutables en `system`; pedido, historial, salidas de tools y fragmentos del RAG marcados como datos; un nombre de producto con instrucciones no llega al prompt de otro agente (`dato_seguro`) | `test_mensajes_reales_al_llm_separan_system_y_user`, `test_nombre_envenenado_no_llega_al_prompt_de_otro_agente`. Prueba en vivo: correo a dirección ajena rechazado. Mismos huecos que LLM01 |
| ASI02:2026 | Tool Misuse and Exploitation | aplicado | `args_schema` Pydantic en las 7 tools (tipo, rango 1–10 000, largo, formato de correo, sin campos extra); después las reglas de negocio en Python: sesión de dueño, cantidad escrita en el pedido, proveedor registrado, producto sin adivinar, una vez por mensaje | `test_todas_las_herramientas_declaran_args_schema`, `test_argumentos_invalidos_no_llegan_a_la_venta`, `test_run_con_kwargs_valida_antes_de_tocar_la_base`, `test_correo_solo_a_proveedores_registrados`, `test_resolver_producto_no_adivina`, `test_venta_repetida_en_el_mismo_pedido_no_descuenta_dos_veces` |
| ASI03:2026 | Identity and Privilege Abuse | parcial | Sin sesión de dueño las tools que escriben se niegan (el permiso lo fija la app); clave como hash scrypt con sal y 5 intentos por sesión; login fallido y aprobaciones quedan en el log de auditoría; contenedor sin root; en AWS, rol de instancia y SSM sin SSH | `test_sin_sesion_las_herramientas_que_escriben_se_niegan`, `test_hash_con_sal_y_verificacion`, `test_corre_sin_root`, `test_aprobar_y_descartar_dejan_auditoria`. Hueco: una sola cuenta de dueño |
| ASI04:2026 | Agentic Supply Chain | parcial | `uv.lock`, imágenes con versión exacta; sin servidores MCP ni tools de terceros | `test_imagen_base_fijada_y_slim`. Hueco: sin verificación de hashes de imagen ni escaneo |
| ASI05:2026 | Unexpected Code Execution | aplicado | Ninguna tool ejecuta código ni SQL armado por el modelo; sin `eval`, `exec` ni `shell=True`; HTML sanitizado con `nh3` y CSP en el proxy | `test_sin_eval_exec_ni_shell`, `test_nh3_elimina_lo_que_no_esta_en_la_lista_blanca`, `test_caddy_con_https_y_cabeceras_defensivas` |
| ASI06:2026 | Memory and Context Poisoning | parcial | Ventana corta de 3 turnos que descarta los turnos con inyección; memoria de largo plazo aislada por `conversacion_id` (filtro `where`), que no guarda mensajes con inyección, redacta PII y entrega lo recuperado delimitado como dato; el corpus del RAG solo se ingiere desde el repo, con hash y filtro; memoria nativa de CrewAI apagada | `test_turno_con_inyeccion_no_se_arrastra`, `test_conversaciones_aisladas`, `test_mensaje_con_inyeccion_no_se_guarda`, `test_pii_redactada_antes_de_guardar`, `test_recuerdos_van_delimitados_en_el_pedido`, `test_fragmento_con_inyeccion_no_se_indexa`. Hueco: un ataque repartido en varios turnos inocentes |
| ASI07:2026 | Insecure Inter-Agent Communication | parcial | Contratos tipados donde el modelo entrega datos al código: argumentos de cada tool y `ConfirmacionOrden`, validada contra la base antes de usarse | `test_orden_de_compra_pide_salida_tipada`, `test_numero_inventado_se_corrige_con_la_tabla`. Hueco: la delegación gerente → rol es texto libre (mismo proceso, sin red) |
| ASI08:2026 | Cascading Failures | aplicado | `timeout` y `max_retries` acotados; fallback entre 3 modelos con espera sugerida por Groq; topes por mensaje; `max_rpm`; rate limit por sesión; un mensaje que falla se corta sin arrastrar a los siguientes | `test_llm_con_max_tokens_timeout_y_reintentos`, `test_tope_de_rechazos_por_limite`, `test_rechazo_no_consume_cupo`. Hueco: sin circuit breaker entre mensajes |
| ASI09:2026 | Human-Agent Trust Exploitation | parcial | Aprobación humana para reposición y correo; la app avisa «Nada de esto se ha ejecutado todavía» y muestra lo que las tools rechazaron; fuentes del RAG visibles | `test_aprobar_correo_lo_envia_y_descartar_no`, `test_fuentes_salen_de_la_traza_y_sin_duplicados`. Hueco: las ventas no piden confirmación |
| ASI10:2026 | Rogue Agents | parcial | Logging JSON con `trace_id` por cada llamada al LLM, uso de tool, bloqueo, login y aprobación; traza completa por petición en `logs/trazas.jsonl` | `test_cada_evento_es_una_linea_json_con_campos`, `test_peticion_bloqueada_queda_en_el_log`, `test_el_codigo_no_usa_print`. Hueco: sin detección automática de desvíos |

## A05:2025 Injection, por intérprete

| Intérprete | Control | Evidencia |
|---|---|---|
| SQLite | Consultas parametrizadas; `LIKE` con `ESCAPE` | `test_sql_parametrizado_no_interpreta_el_texto`, `test_comodines_de_like_se_buscan_literales` |
| Cabeceras de correo | Formato validado en el esquema; la librería `email` rechaza CRLF (CWE-93); destinatario de una lista blanca | `test_correo_valida_la_forma_del_destinatario`, `test_cabeceras_de_correo_rechazan_crlf`, `test_correo_solo_a_proveedores_registrados` |
| Prompt | Separación system/user; filtro de entrada; datos de la base y del RAG limpiados o delimitados antes de volver al modelo | `test_mensajes_reales_al_llm_separan_system_y_user`, `test_detecta_formas_directas`, `test_dato_seguro_reemplaza_un_nombre_con_instrucciones` |
| HTML de salida | Escape + `nh3` en un único punto de render; CSP en Caddy | `test_neutralizar_salida_no_deja_imagenes_ni_html_ni_enlaces`, `test_nh3_elimina_lo_que_no_esta_en_la_lista_blanca` |
| Argumentos de herramientas | `args_schema` Pydantic (CWE-20) y validación de dominio: cantidad entera > 0, producto existente y único | `test_argumentos_invalidos_no_llegan_a_la_venta`, `test_venta_y_reposicion_rechazan_cantidades_no_positivas`, `test_resolver_producto_no_adivina` |

## Despliegue (postura web)

| Control | Evidencia |
|---|---|
| Imagen slim con versión fija, usuario sin root, `HEALTHCHECK` | `test_imagen_base_fijada_y_slim`, `test_corre_sin_root`, `test_healthcheck_contra_el_endpoint_de_salud` |
| La app no publica su puerto; `cap_drop: ALL`, `no-new-privileges` | `test_la_app_no_publica_su_puerto` |
| HTTPS (Caddy, Let's Encrypt), HTTP → 308, HSTS, CSP, `X-Frame-Options`, `nosniff`, sin `Server` | `test_caddy_con_https_y_cabeceras_defensivas`; probado en local con curl y Playwright (0 errores de CSP) |
| Secretos fuera de la imagen; `.env` sin interpolar | `test_secretos_y_datos_fuera_de_la_imagen`, `test_env_sin_interpolar` |

## Lo que no cubre

- Usuarios individuales: hay una sola clave de dueño (ASI03).
- Inyección en hex, texto invertido, idiomas no listados o paráfrasis nuevas (LLM01).
- Ataques repartidos en varios turnos (ASI06).
- Contrastar con la base el número de stock que dice el chat antes de mostrarlo (LLM09).
- Escaneo de dependencias e imágenes (LLM03, ASI04).

## Referencias

OWASP Foundation. (2025). *A05:2025 Injection*. OWASP Top 10:2025. https://owasp.org/Top10/2025/A05_2025-Injection/

OWASP GenAI Security Project. (2024). *OWASP Top 10 for LLM applications 2025*. https://genai.owasp.org/llm-top-10/

OWASP GenAI Security Project. (2025). *OWASP Top 10 for agentic applications 2026*. https://genai.owasp.org/

OWASP GenAI Security Project. (2025). *OWASP Top 10 for LLM applications 2026*. https://genai.owasp.org/
