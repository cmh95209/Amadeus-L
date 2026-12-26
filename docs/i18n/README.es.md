<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1: Compañera IA y asistente de escritorio de código abierto con Live2D modular y Sistema de Atuendos" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <a href="README.ja.md">日本語</a> &middot;
  <a href="README.zh-CN.md">简体中文</a> &middot;
  <a href="README.ko.md">한국어</a> &middot;
  <a href="README.ms.md">Bahasa Melayu</a> &middot;
  <strong>Español</strong> &middot;
  <a href="README.pt-BR.md">Português (BR)</a> &middot;
  <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/es/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: Compañera IA y Asistente de Escritorio Open-Source (Steins;Gate 0)

> **Compañera IA y asistente de escritorio gratuita y de código abierto para Windows, macOS y Linux.** Conversa, intercambia ideas, lee PDFs, busca en la web, mira videos de YouTube juntos o simplemente relájate con una IA Live2D expresiva que de verdad te recuerda.

La mayoría de las apps de compañía son envoltorios superficiales de roleplay con una imagen estática, memoria débil y una suscripción mensual. **Amadeus-L** está diseñada para superar a las apps de compañía y de chat establecidas en capacidad diaria real y profundidad, manteniéndose gratuita, privada y totalmente bajo tu control.

Su personalidad y forma de hablar están reconstruidas fielmente desde *Steins;Gate 0* (distinta de Makise Kurisu), trayendo una presencia IA aguda, ingeniosa y genuinamente útil a tu escritorio conozcas o no el anime. La construyo y la uso todos los días.

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Sistema de Atuendos Live2D Modular de Amadeus-L: abrigo navideño Holly in Merlot, bata abotonada, bata abierta y chaqueta marrón" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="Amadeus-L con el atuendo navideño Holly in Merlot de v3.7.1, diálogo bilingüe y sus pensamientos fugaces" /><br />
      <sub><strong>Live2D y Sus Pensamientos</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="Bata abierta con menú táctil Rápido/Mantener y reacción natural" /><br />
      <sub><strong>Menú Táctil y Reacciones Naturales</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="Chaqueta marrón con YouTube Watch Memory, lectura de PDF y fuentes citadas" /><br />
      <sub><strong>YouTube Watch Memory y Escritorio PDF</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>Instalación Rápida (Windows &middot; macOS &middot; Linux)</h2></summary>

Un único instalador configura automáticamente su interfaz Live2D, voz GPT-SoVITS, motor propio de memoria local, `yt-dlp` para ver YouTube e IA local opcional (`llama.cpp`) dentro de una sola carpeta.

### Windows (10 / 11)

Descarga y haz doble clic en [**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat), o pega esto en PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon e Intel, sin `sudo`)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 y Debian 12, sin `sudo`)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**Consejos de instalación:**
- **Windows SmartScreen / Antivirus:** Haz clic en **Más información → Ejecutar de todas formas** en `Install Amadeus.bat`, o usa el comando de PowerShell.
- **Carpeta personalizada:** Añade `-InstallDir "D:\Amadeus"` al comando de PowerShell.
- **Iniciar / Actualizar:** Ejecuta `start_windows.bat` (`start_macos.command` en macOS, `start_linux.sh` en Linux). Actualiza desde **Ajustes → Sistema** o `Update Amadeus.bat` (tus cambios locales se resguardan en `my-edits`).
- **Nube / Servidor propio:** Abre **Ajustes → Conexión**, elige tu proveedor o servidor local, pulsa **Probar** y guarda.
- **Versiones fijas e instalación manual:** En cada [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases) hay instaladores fijados por versión; la guía paso a paso está en [docs/manual-installation.md](../manual-installation.md).

</details>

## Amadeus-L de un vistazo

| Área | Detalles |
|---|---|
| **Categoría** | Compañera IA y asistente de escritorio de código abierto (*Steins;Gate 0* Amadeus, apta para nuevos usuarios) |
| **Plataformas** | Windows 10/11, macOS (Apple Silicon e Intel), Linux (Ubuntu 22.04/24.04, Debian 12) |
| **IA Local sin Conexión** | Gemma 4 integrado vía `llama.cpp` (GPU 6 GB+ o Apple Silicon 16 GB+ RAM), más Ollama, LM Studio, vLLM, Basalt, Strata |
| **Nube y Cuentas** | Google Gemini y Vertex AI (API nativa), OpenRouter, OpenAI, inicio de sesión ChatGPT Plus/Pro, DeepSeek, Groq |
| **Motor de Memoria** | Memoria local de 12 capas + recuerdo semántico híbrido + verificador local de archivos opcional ([más detalles](https://cmh95209.github.io/Amadeus-L/memory/)) |
| **Avatar y Voz** | Avatar Live2D modular (4 atuendos, 34+ animaciones sincronizadas) + voz neural GPT-SoVITS en 5 idiomas, UI en 17 |
| **Herramientas Diarias** | YouTube Watch Memory, escritorio PDF/Word/fotos/videos, Galería mensual, búsqueda semántica, web con fuentes y clima |
| **Privacidad y Licencia** | Almacenamiento 100% local en SQLite (acceso móvil privado por Tailscale); gratis bajo GNU AGPL-3.0 |

## Por qué Amadeus-L va más lejos que las apps de compañía y chat habituales

- **Motor propio de memoria local de 12 capas y embeddings:** Construido específicamente para conversaciones diarias de largo recorrido, no un simple wrapper RAG. Nuestro pipeline local de embeddings impulsa recuerdo híbrido (palabras + significado) entre todas las pestañas de chat, búsqueda multilingüe, búsqueda de archivos y pistas emocionales de respuesta. Resúmenes continuos en segundo plano, estado de ánimo a corto plazo que decae de forma natural, preocupaciones abiertas sobre ti y un modelo de decisión local opcional que verifica a qué foto o PDF anterior te refieres corren dentro de un prompt optimizado para caché.
- **Avatar Live2D Modular y Sistema de Atuendos:** Modelos Live2D intercambiables y cuatro atuendos, incluido el abrigo navideño **Holly in Merlot** de v3.7.1 (toca el pompón de su gorro para un rebote divertido), bata abierta, bata abotonada y chaqueta marrón. Cuando cambias su atuendo en Ajustes, ella lo nota y comenta con naturalidad lo que lleva puesto. Acompañado de dos estilos de iluminación, ajuste de rubor, texturas 8K opcionales, más de 34 animaciones sincronizadas con la voz, toque directo y menú táctil Rápido/Mantener. Los modelos alternativos y Classic Live2D siguen disponibles en Ajustes.
- **Capacidad de app de chat completa en su escritorio:** Pega un enlace de YouTube y ella lo ve, guardando notas en Watch Memory durante toda la charla. Coloca fotos, PDFs, documentos Word o videos en su escritorio, navega por todo en la Galería mensual, busca en todos tus chats por palabra exacta o por significado, organiza conversaciones en grupos y archivo, y usa búsqueda web en vivo (mostrando por qué buscó y qué leyó) o clima en tiempo real.
- **Sus pensamientos fugaces y razonamiento visible del modelo:** Tras cada respuesta, un breve pensamiento privado cruza por su mente. Ella decide si puedes leerlo o si lo mantiene cerrado (puedes preguntarle y aun así puede decir que no). También puedes activar el resumen de razonamiento del modelo, incluidos niveles de Razonamiento al iniciar sesión con ChatGPT.
- **Voz real en 5 idiomas, texto en 17:** Piensa y escribe su línea hablada de forma nativa en japonés primero, y luego la traduce a tu idioma en el mismo turno. GPT-SoVITS le da voz localmente en japonés (predeterminado), inglés, mandarín, cantonés o coreano.
- **IA integrada sin conexión o cualquier modelo de frontera:** Ejecuta Gemma 4 sin conexión en un clic (`llama.cpp`, GPU de 6 GB+ o Apple Silicon 16 GB+) con tamaño de contexto configurable en Ajustes, o conecta Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq o tu cuenta de ChatGPT Plus/Pro. Cada conexión conserva sus propios modelos y límite de contexto.
- **Privada y bajo tu control:** Todos tus chats, recuerdos y archivos se quedan en tu propio equipo. Incluye acceso privado desde el móvil con Tailscale, carga y descarga por sesión para voz/memoria/modelos y un actualizador resistente en un clic.

## Cómo funcionan la conversación y la voz

Amadeus separa lo que dice de lo que lees. Aunque hables en español, inglés o malayo, primero escribe su línea hablada en japonés natural para que su voz y memoria se mantengan coherentes, y después la traduce a tu idioma de pantalla.

```text
Tu mensaje --> LLM --> Japonés nativo --> GPT-SoVITS --> Voz (JA / EN / ZH / YUE / KO)
                   \-> Tu idioma      --> WebUI (17 idiomas)
```

## Qué sigue

Cada versión se prueba tanto en GPUs locales de 6 GB como en modelos en la nube. El historial completo está en [docs/latest-features.md](../latest-features.md) y [docs/changelog.md](../changelog.md).

- **Vida interior entre charlas:** Diario privado y latido periódico para que siga viva incluso cuando cierras la pestaña.
- **Avatar más vivo:** Movimientos Live2D más ricos y dirección natural de animaciones.
- **Escritorio compartido y percepción de pantalla:** Mayor conciencia entre múltiples chats y un modo flotante de escritorio siempre visible.
- **Móvil y gafas AR:** App móvil compañera y soporte para gafas AR Rokid (prototipo en curso).
- **Mejores herramientas web y de agente:** Lectura web más capaz y flujos prácticos sin perder su personalidad.

## Documentación y Licencia

| Guía | Contenido |
|---|---|
| [docs/latest-features.md](../latest-features.md) | Desglose completo de funciones hasta v3.7.1 |
| [docs/using-amadeus.md](../using-amadeus.md) | Controles diarios, atuendos, menú táctil y escritorio |
| [docs/manual-installation.md](../manual-installation.md) | Instalación manual paso a paso y solución de problemas |
| [docs/remote-access.md](../remote-access.md) | Acceso privado desde el móvil mediante Tailscale |
| [docs/long-term-memory.md](../long-term-memory.md) | Cómo funcionan su memoria local y el sistema de recuerdo |
| [docs/architecture.md](../architecture.md) | Estructura del código, servicios y puertos |
| [docs/common-issues.md](../common-issues.md) | Soluciones frecuentes para GPU, voz y servidores locales |
| [docs/changelog.md](../changelog.md) | Notas de versión detalladas |
| [Guía de Amadeus de Steins;Gate 0](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | Qué es Amadeus en Steins;Gate 0, por qué es distinta de Makise Kurisu y cómo Amadeus-L la recrea |
| [Comparativa de Proyectos Amadeus e IA](https://cmh95209.github.io/Amadeus-L/compare/) | Comparación con otros proyectos Steins;Gate en GitHub, Open-LLM-VTuber, SillyTavern y Jan |
| [Memoria Local a Largo Plazo](https://cmh95209.github.io/Amadeus-L/memory/) | Por qué Amadeus-L recuerda meses de chats, documentos compartidos, videos de YouTube y confianza de forma privada en tu PC |
| [Guía de Hardware e Instalación](https://cmh95209.github.io/Amadeus-L/guide/) | Requisitos de GPU/RAM y configuración local frente a nube |

**Licencia:** Amadeus-L es software libre y de código abierto bajo [GNU AGPL-3.0-or-later](../../LICENSE) con excepción de la Sección 7 para el Live2D Cubism SDK (ver [NOTICE](../../NOTICE) y [docs/license.md](../license.md)). Construido como continuación independiente del proyecto original Amadeus de reflectors02. La propiedad intelectual de *Steins;Gate* y *Steins;Gate 0* pertenece a MAGES Inc. y respectivos titulares, y se utiliza estrictamente para fines personales y no comerciales.
