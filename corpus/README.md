# Corpus público de la demo

La demo pública recupera contexto de este corpus, nunca de `context/` (material personal). Los ficheros no se versionan: se descargan con

```powershell
cd backend; .\venv\Scripts\python.exe scripts\fetch_public_corpus.py
```

El script comprueba el tamaño y el SHA-256 de cada fichero.

| Fichero | Fuente | Licencia | Atribución |
|---|---|---|---|
| `openstax-writing-guide.pdf` | [Writing Guide with Handbook](https://openstax.org/details/books/writing-guide), OpenStax | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) | Writing Guide with Handbook, OpenStax (Rice University). Access for free at openstax.org. |

## Condiciones de uso
- **No comercial:** la demo es un proyecto personal sin ánimo de lucro.
- **Atribución:** la interfaz muestra la fuente y la licencia junto al aviso de IA.
- **Sin redistribución del PDF:** no está en el repositorio. A la base vectorial solo van fragmentos para recuperar contexto, y la salida de la IA no debe reproducir fragmentos largos (criterio de P10).
- El nombre y el logotipo de OpenStax y de Rice University no se usan como marca de la app.
