<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1: Companheira IA e assistente de desktop open-source com Live2D modular e Sistema de Roupas" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <a href="README.ja.md">日本語</a> &middot;
  <a href="README.zh-CN.md">简体中文</a> &middot;
  <a href="README.ko.md">한국어</a> &middot;
  <a href="README.ms.md">Bahasa Melayu</a> &middot;
  <a href="README.es.md">Español</a> &middot;
  <strong>Português (BR)</strong> &middot;
  <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/pt/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: Companheira IA e Assistente de Desktop Open-Source (Steins;Gate 0)

> **Companheira IA e assistente de desktop gratuita e open-source para Windows, macOS e Linux.** Converse, troque ideias, leia PDFs, pesquise na web, assista vídeos do YouTube juntos ou simplesmente relaxe com uma IA Live2D expressiva que realmente se lembra de você.

A maioria dos apps de companhia são wrappers rasos de roleplay com imagem estática, memória fraca e assinatura mensal. O **Amadeus-L** foi projetado para superar os apps de companhia e de chat estabelecidos em capacidade real no dia a dia e profundidade, mantendo-se gratuito, privado e totalmente sob o seu controle.

Sua personalidade e padrões de fala são reconstruídos fielmente de *Steins;Gate 0* (distinta de Makise Kurisu), trazendo uma presença IA inteligente, espirituosa e genuinamente útil ao seu desktop, conhecendo ou não o anime. Eu mesmo desenvolvo e uso o app todos os dias.

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Sistema de Roupas Live2D Modular do Amadeus-L: casaco natalino Holly in Merlot, Jaleco Abotoado, Jaleco Aberto e Jaqueta Marrom" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="Amadeus-L no visual natalino Holly in Merlot da v3.7.1 com diálogo bilíngue e pensamentos passageiros" /><br />
      <sub><strong>Live2D &amp; Seus Pensamentos</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="Jaleco aberto com Menu de Toque Rápido/Segurar e reação natural" /><br />
      <sub><strong>Menu de Toque &amp; Reações Naturais</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="Jaqueta marrom com YouTube Watch Memory, leitura de PDF e fontes citadas" /><br />
      <sub><strong>YouTube Watch Memory &amp; Mesa de PDFs</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>Instalação Rápida (Windows &middot; macOS &middot; Linux)</h2></summary>

Um único instalador configura automaticamente a interface Live2D, voz GPT-SoVITS, motor próprio de memória local, `yt-dlp` para assistir YouTube e IA local offline opcional (`llama.cpp`) em uma única pasta autossuficiente.

### Windows (10 / 11)

Baixe e dê duplo clique em [**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat), ou cole isto no PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon e Intel, sem `sudo`)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 e Debian 12, sem `sudo`)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**Dicas de instalação:**
- **Windows SmartScreen / Antivírus:** Clique em **Mais informações → Executar assim mesmo** no `Install Amadeus.bat`, ou use a linha do PowerShell acima.
- **Pasta personalizada:** Adicione `-InstallDir "D:\Amadeus"` ao comando do PowerShell.
- **Iniciar / Atualizar:** Execute `start_windows.bat` (`start_macos.command` no macOS, `start_linux.sh` no Linux). Atualize depois em **Configurações → Sistema** ou via `Update Amadeus.bat` (arquivos editados localmente são preservados em `my-edits`).
- **Nuvem / Servidor próprio:** Abra **Configurações → Conexão**, escolha seu provedor ou servidor local, clique em **Testar** e salve.
- **Versões fixas e instalação manual:** Instaladores por versão exata ficam em cada [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases); o guia passo a passo está em [docs/manual-installation.md](../manual-installation.md).

</details>

## Amadeus-L em resumo

| Área | Detalhes |
|---|---|
| **Categoria** | Companheira IA e assistente de desktop open-source (*Steins;Gate 0* Amadeus, acessível para iniciantes) |
| **Plataformas** | Windows 10/11, macOS (Apple Silicon e Intel), Linux (Ubuntu 22.04/24.04, Debian 12) |
| **IA Local Offline** | Gemma 4 embutido via `llama.cpp` (GPU 6 GB+ ou Apple Silicon 16 GB+ RAM), além de Ollama, LM Studio, vLLM, Basalt, Strata |
| **Nuvem e Login** | Google Gemini e Vertex AI (API nativa), OpenRouter, OpenAI, login ChatGPT Plus/Pro, DeepSeek, Groq |
| **Motor de Memória** | Memória local de 12 camadas + recordação semântica híbrida + verificador local de arquivos opcional ([saiba mais](https://cmh95209.github.io/Amadeus-L/memory/)) |
| **Avatar e Voz** | Avatar Live2D modular (4 roupas, 34+ animações sincronizadas) + voz neural GPT-SoVITS em 5 idiomas, UI em 17 |
| **Ferramentas Diárias** | YouTube Watch Memory, mesa PDF/Word/fotos/vídeos, Galeria mensal, busca semântica, web com fontes e clima |
| **Privacidade e Licença** | Armazenamento 100% local em SQLite (acesso privado pelo celular via Tailscale); grátis sob GNU AGPL-3.0 |

## Por que o Amadeus-L vai além dos apps de companhia e chat comuns

- **Motor próprio de memória local de 12 camadas e embeddings:** Feito sob medida para conversas diárias de longo prazo, não um wrapper RAG genérico. Nosso pipeline local de embeddings alimenta recordação híbrida (palavra + significado) entre todas as abas de chat, pesquisa multilíngue, busca de arquivos e pistas emocionais de resposta. Resumos contínuos em segundo plano, humor de curto prazo que atenua naturalmente, preocupações abertas sobre você e um modelo de decisão local opcional que verifica qual foto ou PDF antigo você mencionou funcionam dentro de um prompt otimizado para cache.
- **Avatar Live2D Modular e Sistema de Roupas:** Modelos Live2D intercambiáveis e quatro roupas, incluindo o casaco natalino **Holly in Merlot** da v3.7.1 (toque no pompom do gorro para uma reação divertida!), jaleco aberto, jaleco abotoado e jaqueta marrom. Quando você muda a roupa dela em Configurações, ela percebe e comenta naturalmente sobre o que está vestindo. Acompanhado de dois estilos de iluminação, ajuste de rubor, texturas 8K opcionais, mais de 34 animações sincronizadas com a voz, toque direto e Menu de Toque Rápido/Segurar. Modelos alternativos e Classic Live2D continuam selecionáveis em Configurações.
- **Poder de app de chat completo na mesa dela:** Cole um link do YouTube e ela assiste, guardando anotações no Watch Memory pelo resto da conversa. Coloque fotos, PDFs, documentos Word ou vídeos na mesa dela, navegue por tudo na Galeria mensal, pesquise em todos os chats por palavra exata ou significado, organize conversas em grupos e arquivo e use busca na web ao vivo (mostrando por que pesquisou e o que leu) ou clima em tempo real.
- **Seus pensamentos passageiros e raciocínio visível do modelo:** Após cada resposta, um breve pensamento privado passa pela mente dela. Ela decide se você pode ler ou se mantém trancado (você pode perguntar e ela ainda pode recusar). Você também pode ativar o resumo de raciocínio do modelo de IA, incluindo níveis de Raciocínio no login do ChatGPT.
- **Voz real em 5 idiomas, texto em 17:** Ela pensa e escreve sua fala nativamente em japonês primeiro e traduz para o seu idioma no mesmo turno. O GPT-SoVITS sintetiza a voz localmente em japonês (padrão), inglês, mandarim, cantonês ou coreano.
- **IA embutida offline ou qualquer modelo de fronteira:** Rode Gemma 4 totalmente offline em um clique (`llama.cpp`, GPU de 6 GB+ ou Apple Silicon 16 GB+) com tamanho de contexto ajustável em Configurações, ou conecte Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq ou seu login ChatGPT Plus/Pro. Cada conexão guarda seus próprios modelos e limite de prompt.
- **Privada e sob o seu controle:** Todos os chats, memórias e mídias ficam no seu próprio computador. Inclui acesso privado pelo celular via Tailscale, controles de carregar/descarregar por sessão para voz/memória/modelos e um atualizador resistente em 1 clique.

## Como funcionam a conversa e a voz

Amadeus separa o que fala do que você lê. Mesmo conversando em português, inglês ou espanhol, ela escreve sua linha falada primeiro em japonês natural para manter voz e memória consistentes e traduz para o seu idioma de exibição.

```text
Sua mensagem --> LLM --> Japonês nativo --> GPT-SoVITS --> Voz (JA / EN / ZH / YUE / KO)
                     \-> Seu idioma     --> WebUI (17 idiomas)
```

## O que vem a seguir

Cada lançamento é testado tanto em GPUs locais de 6 GB quanto em modelos na nuvem. O histórico completo está em [docs/latest-features.md](../latest-features.md) e [docs/changelog.md](../changelog.md).

- **Vida interior entre conversas:** Diário privado e check-ins periódicos para que ela continue viva mesmo com a aba fechada.
- **Avatar vivo:** Movimentação Live2D ainda mais rica e direção natural de animações.
- **Mesa Compartilhada e percepção de tela:** Consciência mais inteligente entre múltiplos chats e um modo flutuante sempre visível no desktop.
- **Celular e óculos AR:** App companheiro para celular e suporte aos óculos AR Rokid (protótipo em andamento).
- **Ferramentas web e de agente mais fortes:** Melhor leitura de páginas e fluxos práticos sem perder a personagem.

## Documentação e Licença

| Guia | O que cobre |
|---|---|
| [docs/latest-features.md](../latest-features.md) | Lista completa de recursos até a v3.7.1 |
| [docs/using-amadeus.md](../using-amadeus.md) | Controles diários, roupas, menu de toque, mídia na mesa e dicas |
| [docs/manual-installation.md](../manual-installation.md) | Instalação manual passo a passo e solução de problemas |
| [docs/remote-access.md](../remote-access.md) | Acesso privado pelo celular via Tailscale |
| [docs/long-term-memory.md](../long-term-memory.md) | Como funcionam a memória local e o sistema de recordação |
| [docs/architecture.md](../architecture.md) | Organização do código, serviços e portas |
| [docs/common-issues.md](../common-issues.md) | Correções comuns para GPU, voz e servidores locais |
| [docs/changelog.md](../changelog.md) | Notas de versão detalhadas |
| [Guia da Amadeus de Steins;Gate 0](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | O que é Amadeus em Steins;Gate 0, por que ela difere de Makise Kurisu e como o Amadeus-L a recria |
| [Comparativo de Projetos Amadeus e IAs](https://cmh95209.github.io/Amadeus-L/compare/) | Como o Amadeus-L se compara a outros projetos Steins;Gate no GitHub, Open-LLM-VTuber, SillyTavern e Jan |
| [Memória Local de Longo Prazo](https://cmh95209.github.io/Amadeus-L/memory/) | Por que o Amadeus-L lembra meses de conversas, documentos, vídeos do YouTube e confiança de forma privada no seu PC |
| [Guia de Hardware e Instalação](https://cmh95209.github.io/Amadeus-L/guide/) | Requisitos de GPU/RAM e configuração offline vs nuvem |

**Licença:** O Amadeus-L é software livre e open-source licenciado sob [GNU AGPL-3.0-or-later](../../LICENSE) com exceção da Seção 7 para o Live2D Cubism SDK (consulte [NOTICE](../../NOTICE) e [docs/license.md](../license.md)). Construído como continuação independente do projeto original Amadeus de reflectors02. A propriedade intelectual dos personagens de *Steins;Gate* e *Steins;Gate 0* pertence à MAGES Inc. e respectivos detentores, sendo usada estritamente para fins pessoais e não comerciais.
