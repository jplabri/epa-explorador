# Explorador EPA

Desarrollado por Jesús Platero. Adaptación web de EPA V20.11 para España y Aragón.

## Probar en casa con PowerShell

Extrae el ZIP y abre PowerShell en la carpeta `EPA_Streamlit`.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

En la barra lateral, selecciona los TXT de microdatos y los JSON de diseño
y pulsa **Cargar datos**. Conserva los nombres originales, por ejemplo
`md_EPA_2025T4.txt` y `dr_EPA_2021.json`. Para los trimestres de 2026,
usa `dr_EPA_2026.json`. En local también puedes colocar los archivos
en una carpeta `datos` junto a `app.py` para cargarlos al abrir el explorador.

## Subir a GitHub y publicar

Crea un repositorio **vacío** en GitHub para este explorador, por ejemplo
`epa-explorador`. Desde la carpeta del proyecto:

```powershell
git init -b main
git add app.py epa.py requirements.txt README.md .gitignore
git commit -m "Añadir explorador EPA en Streamlit"
git remote add origin https://github.com/TU_USUARIO/epa-explorador.git
git push -u origin main
```

Sustituye `TU_USUARIO` por tu cuenta. En Streamlit Community Cloud,
crea una app con el nuevo repositorio, la rama `main` y `app.py` como
archivo principal. Para limitar el acceso, configura la app como privada
e invita por correo a las compañeras.

Con esta configuración, cada persona carga los microdatos y diccionarios
en su sesión. Si se usa Community Cloud, los ficheros seleccionados se
envían al servidor de Streamlit para calcular las tablas.

## Comprobar Aragón, 2025T4

1. Selecciona Aragón y 2025T4. Con sexo en filas, los indicadores generales
   deben dar 538,95 miles de asalariados y 87,44 miles de temporales.
   La tasa de temporalidad debe ser 16,22 % en total, 12,97 % en hombres y
   19,77 % en mujeres.
2. Añade **Permanente / discontinuo** en filas. Selecciona **Asalariados**.
   El total debe dar 437,17 miles de permanentes y 14,34 miles de fijos
   discontinuos. Estos últimos se desglosan en 6,01 miles de hombres y
   8,33 miles de mujeres.
