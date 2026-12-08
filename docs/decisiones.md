# Decisiones

Decisiones técnicas del proyecto, la más reciente arriba.

| Fecha | Decisión | Por qué | Descartado |
|---|---|---|---|
| 2026-12-09 | Capa de proveedores propia (SDK de Anthropic + httpx) en vez de Pydantic AI | Experimento con el esquema real de Writing: Pydantic AI sube la imagen de 753 a 888 MB y la RAM en reposo de 81 a 118 MiB, y obliga a subir pydantic y anthropic de versión mayor; su ventaja (reintento ante salida inválida) son unas 10 líneas propias | Pydantic AI (36 líneas frente a 96, trazas OpenTelemetry incluidas) |
| 2026-12-09 | Pasar al siguiente proveedor ante 429, sin conexión, timeout o 5xx; nunca ante salida inválida o petición rechazada | Cambiar de proveedor solo arregla la falta de disponibilidad; una salida inválida se reintenta una vez con el mismo y una petición rechazada fallaría igual en otro | Fallback solo ante 429 (Ollama apagado no pasaría a otro proveedor) |
| 2026-12-09 | gpt-oss en Groq con reasoning_effort low y 2048 tokens extra para el razonamiento | El razonamiento cuenta como salida; sin margen, una corrección larga podría cortarse y dar 502. Se calibra en P7 con la evaluación | Dejar los valores por defecto de Groq (no documentados) |
| 2026-12-08 | Descargar el modelo de embeddings al construir la imagen y arrancar con `HF_HUB_OFFLINE=1` | En Render Free el contenedor se duerme; bajar 90 MB en cada arranque en frío alarga la primera respuesta y depende de Hugging Face | Descargarlo en el primer uso; montarlo como volumen |
| 2026-12-08 | FastEmbed medido antes de cambiar: mismos vectores y menos recursos | Sobre los 2.761 fragmentos del corpus y 15 consultas: coseno 1,000000 con sentence-transformers y mismo top-5 en las 15. En el CI: imagen 2,39 GB → 753 MB, pico de RAM al cargar el modelo 529 → 242 MB, primera consulta 8,2 → 1,3 s | Cambiar sin medir; quedarse con torch CPU (no cabe en los 512 MB de Render Free) |
| 2026-12-08 | Corpus de la demo: OpenStax Writing Guide with Handbook (CC BY-NC-SA 4.0), descargado con hash fijado y fuera de git | Licencia abierta para uso no comercial con atribución; cubre géneros, argumentación y gramática; el PDF (63,5 MB) no se redistribuye | Material de Trinity (con derechos), CEFR Companion Volume (condiciones de reutilización no encontradas) |
| 2026-12-08 | Evaluar la corrección contra notas humanas (QWK, MAE) y frente a un baseline de scikit-learn, no contra Claude | Los papers recientes muestran sesgos del LLM como juez y por longitud; sin referencia humana solo se mide parecido entre modelos | Tomar la nota de Claude como verdad |
| 2026-12-08 | Demo pública en Render Free (imagen de GHCR) con Postgres+pgvector en Neon Free | Los Spaces Docker de Hugging Face exigen plan de pago; Render despliega por digest con deploy hook y Neon da 1 GB y pgvector gratis | HF Spaces con PRO, Supabase Free (500 MB, pausa semanal), Render Postgres (caduca a 30 días) |
| 2026-12-08 | Quitar torch con FastEmbed (ONNX) y el mismo all-MiniLM-L6-v2 | Mismo modelo y misma dimensión (384): el recall no debería cambiar (se mide en P3) y la imagen deja de cargar torch | Cambiar de modelo de embeddings en el mismo paso |
| 2026-12-07 | Subir checkout, setup-python y setup-node a v7 (Node 24) | GitHub avisó de que Node 20 está obsoleto; el CI se rompería al retirarlo | Fijar las actions por SHA |
| 2026-12-07 | Imagen pública en GHCR | Un visitante puede hacer `docker pull`; la imagen no lleva secretos | Imagen privada |
| 2026-12-07 | La release vuelve a pasar el CI completo antes de publicar | Nunca se publica una imagen con tests en rojo | Fiarse del CI que ya pasó en `main` |
| 2026-12-07 | Primera versión v0.1.0 | Coincide con el código y 0.x indica desarrollo inicial | v1.0.0, que promete una API estable |
| 2026-12-07 | Versión en pyproject, app y frontend, con un test que las compara | Evita que diverjan sin que el CI lo note | Una sola fuente leída en tiempo de ejecución |
| 2026-12-07 | Speaking: conversation sin topic da 422 | Es un error del cliente; un tema al azar no coincidiría con la pantalla | Elegir un tema al azar |
| 2026-12-07 | Validar la respuesta de la IA antes de guardar y lanzar AIServiceError (502) | Las respuestas malformadas dejaban sesiones fantasma y daban 500 o 404 | Capturar ValidationError en los routers |
| 2026-12-06 | Fallos encontrados en los tests: primero xfail(strict), arreglo en otra PR | PR pequeñas y el xfail avisa solo cuando se arregla | Arreglar en la misma PR de tests |
| 2026-12-06 | Tests sin API real ni pgvector: dobles y SQLite en memoria | CI rápido, gratis y sin torch | Postgres con pgvector en el CI |
| 2026-12-06 | Torch solo CPU en la imagen del backend | La imagen pesaba demasiado con CUDA y la app no usa GPU | Mantener torch con CUDA |
| 2026-12-06 | Job docker en el CI con arranque y comprobación de health | Deja constancia de que el contenedor arranca, sin root | Solo construir la imagen |
| 2026-12-06 | pre-commit con ruff y gitleaks, más gitleaks de toda la historia en el CI | Los secretos se paran antes del commit y se revisa lo ya subido | Solo el escaneo del CI |
| 2026-12-06 | Driver psycopg2 explícito en la URL de pgvector | SQLAlchemy 2.1 elige psycopg v3 por defecto y no está instalado | Instalar psycopg v3 |
